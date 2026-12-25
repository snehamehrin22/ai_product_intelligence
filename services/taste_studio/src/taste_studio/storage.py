"""Pluggable Dropbox media storage and Supabase Storage image backends."""

import hashlib
import mimetypes
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional, Protocol, Tuple

from .schemas import DropboxBrowseEntry, MediaType

VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

_DOWNLOAD_LOCKS: Dict[str, threading.Lock] = {}
_DOWNLOAD_LOCKS_GUARD = threading.Lock()


def _get_download_lock(key: str) -> threading.Lock:
    with _DOWNLOAD_LOCKS_GUARD:
        lock = _DOWNLOAD_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _DOWNLOAD_LOCKS[key] = lock
        return lock


def detect_media_type(path_or_name: str) -> Optional[MediaType]:
    ext = Path(path_or_name).suffix.lower()
    if ext in VIDEO_EXTENSIONS:
        return "video"
    if ext in IMAGE_EXTENSIONS:
        return "image"
    return None


def normalize_ig_ref_path(stored_path: str, logical_root: str = "Instagram Reference") -> str:
    """Normalize any Dropbox path variant into a clean relative path under Instagram Reference/.

    Handles:
      - "Reels/handle/file.mp4"
      - "Instagram Reference/Reels/handle/file.mp4"
      - "/Sneha Mehrin/Instagram Reference/Reels/handle/file.mp4"
    Rejects traversal segments ("..") and empty paths.
    """
    cleaned = (stored_path or "").strip().lstrip("/")
    if not cleaned:
        raise ValueError("Dropbox path cannot be empty")
    if cleaned.startswith("Sneha Mehrin/"):
        cleaned = cleaned[len("Sneha Mehrin/") :]
    prefix = logical_root.strip("/") + "/"
    if cleaned.startswith(prefix):
        cleaned = cleaned[len(prefix) :]
    elif cleaned == logical_root.strip("/"):
        return ""
    parts = [p for p in cleaned.split("/") if p and p != "."]
    if any(p == ".." for p in parts):
        raise ValueError(f"Path traversal is not allowed: {stored_path!r}")
    return "/".join(parts)


class DropboxMediaStorage(Protocol):
    """Protocol for reading/listing/uploading media under Dropbox Instagram Reference/."""

    def exists(self, stored_path: str) -> bool: ...
    def save(self, rel_path: str, data: bytes) -> str: ...
    def save_file(self, local_path: Path, rel_path: str) -> str: ...
    def read_bytes(self, stored_path: str) -> bytes: ...
    def delete(self, stored_path: str) -> bool: ...
    def download_to(self, stored_path: str, dest: Path) -> Path: ...
    def ensure_local_file(self, stored_path: str) -> Path: ...
    def resolve_local_path(self, stored_path: str) -> Optional[Path]: ...
    def get_temporary_link(self, stored_path: str) -> Optional[str]: ...
    def list_folder(self, rel_folder: str = "") -> List[DropboxBrowseEntry]: ...


class LocalDropboxMediaStorage:
    """Read/write directly inside the local Dropbox-synced Instagram Reference directory."""

    def __init__(self, local_root: Path, logical_root: str = "Instagram Reference") -> None:
        self.local_root = Path(local_root).resolve()
        self.logical_root = logical_root.strip("/")

    def _resolve(self, stored_path: str) -> Path:
        rel = normalize_ig_ref_path(stored_path, self.logical_root)
        target = (self.local_root / rel).resolve() if rel else self.local_root
        try:
            target.relative_to(self.local_root)
        except ValueError as exc:
            raise ValueError(f"Resolved path escapes Dropbox root: {stored_path!r}") from exc
        return target

    def resolve_local_path(self, stored_path: str) -> Optional[Path]:
        target = self._resolve(stored_path)
        return target if target.is_file() else None

    def ensure_local_file(self, stored_path: str) -> Path:
        target = self._resolve(stored_path)
        if not target.is_file():
            raise FileNotFoundError(f"Dropbox file not found: {stored_path}")
        return target

    def get_temporary_link(self, stored_path: str) -> Optional[str]:
        return None

    def exists(self, stored_path: str) -> bool:
        return self._resolve(stored_path).exists()

    def save(self, rel_path: str, data: bytes) -> str:
        rel = normalize_ig_ref_path(rel_path, self.logical_root)
        if not rel:
            raise ValueError("Target relative path cannot be empty")
        target = self._resolve(rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(target)
        return f"{self.logical_root}/{rel}"

    def save_file(self, local_path: Path, rel_path: str) -> str:
        return self.save(rel_path, Path(local_path).read_bytes())

    def read_bytes(self, stored_path: str) -> bytes:
        target = self._resolve(stored_path)
        if not target.is_file():
            raise FileNotFoundError(f"Dropbox file not found: {stored_path}")
        return target.read_bytes()

    def delete(self, stored_path: str) -> bool:
        target = self._resolve(stored_path)
        if not target.is_file():
            return False
        target.unlink()
        return True

    def download_to(self, stored_path: str, dest: Path) -> Path:
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.read_bytes(stored_path))
        return dest

    def list_folder(self, rel_folder: str = "") -> List[DropboxBrowseEntry]:
        folder = self._resolve(rel_folder) if rel_folder.strip() else self.local_root
        if not folder.exists() or not folder.is_dir():
            return []
        entries: List[DropboxBrowseEntry] = []
        rel_prefix = normalize_ig_ref_path(rel_folder, self.logical_root) if rel_folder.strip() else ""
        for item in sorted(folder.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if item.name.startswith("."):
                continue
            is_dir = item.is_dir()
            media_type = None if is_dir else detect_media_type(item.name)
            if not is_dir and media_type is None:
                continue
            stat = item.stat()
            item_rel = f"{rel_prefix}/{item.name}" if rel_prefix else item.name
            entries.append(
                DropboxBrowseEntry(
                    name=item.name,
                    path=item_rel,
                    is_dir=is_dir,
                    size_bytes=0 if is_dir else stat.st_size,
                    media_type=media_type,
                )
            )
        return entries


class DropboxAPIMediaStorage:
    """Dropbox OAuth refresh-token backend for cloud hosting (Railway / Cloud Run)."""

    CHUNK_SIZE = 32 * 1024 * 1024
    TEMP_LINK_TTL_SEC = 3 * 60 * 60  # cache 3 hours (Dropbox links live 4 hours)
    DEFAULT_MAX_CACHE_BYTES = 512 * 1024 * 1024  # 512 MB

    def __init__(
        self,
        app_key: str,
        app_secret: str,
        refresh_token: str,
        root_path: str = "/Sneha Mehrin/Instagram Reference",
        client: object = None,
        cache_dir: Optional[Path] = None,
        max_cache_bytes: int = DEFAULT_MAX_CACHE_BYTES,
    ) -> None:
        if client is None:
            import dropbox

            if not (app_key and app_secret and refresh_token):
                raise RuntimeError(
                    "DROPBOX_APP_KEY, DROPBOX_APP_SECRET, and DROPBOX_REFRESH_TOKEN are required in api mode"
                )
            client = dropbox.Dropbox(
                oauth2_refresh_token=refresh_token,
                app_key=app_key,
                app_secret=app_secret,
            )
        self._client = client
        self.root_path = "/" + root_path.strip("/")
        self.cache_dir = Path(cache_dir) if cache_dir is not None else Path(tempfile.gettempdir()) / "taste_studio_media_cache"
        self.max_cache_bytes = max(1, int(max_cache_bytes))
        self._link_cache: Dict[str, Tuple[str, float]] = {}
        self._lock = threading.Lock()

    def _cache_path(self, remote: str) -> Path:
        ext = Path(remote).suffix.lower() or ".bin"
        digest = hashlib.sha256(remote.encode("utf-8")).hexdigest()
        return self.cache_dir / f"{digest}{ext}"

    def _unlink_cache(self, remote: str) -> None:
        try:
            cp = self._cache_path(remote)
            if cp.is_file():
                cp.unlink()
        except OSError:
            pass

    def _evict_cache_if_needed(self, keep: Path) -> None:
        try:
            files = [p for p in self.cache_dir.iterdir() if p.is_file() and not p.name.endswith(".tmp")]
        except OSError:
            return
        total = 0
        stats: List[Tuple[float, int, Path]] = []
        for p in files:
            try:
                st = p.stat()
                total += st.st_size
                stats.append((st.st_mtime, st.st_size, p))
            except OSError:
                continue
        if total <= self.max_cache_bytes:
            return
        stats.sort(key=lambda item: item[0])
        for _, size, p in stats:
            if total <= self.max_cache_bytes:
                break
            if p == keep:
                continue
            try:
                p.unlink()
                total -= size
            except OSError:
                continue

    def _remote_path(self, stored_path: str) -> str:
        rel = normalize_ig_ref_path(stored_path)
        return f"{self.root_path}/{rel}" if rel else self.root_path

    def resolve_local_path(self, stored_path: str) -> Optional[Path]:
        return None

    def exists(self, stored_path: str) -> bool:
        try:
            self._client.files_get_metadata(self._remote_path(stored_path))  # type: ignore[attr-defined]
            return True
        except Exception:  # noqa: BLE001
            return False

    def save(self, rel_path: str, data: bytes) -> str:
        import dropbox

        remote = self._remote_path(rel_path)
        write_mode = dropbox.files.WriteMode.overwrite
        if len(data) <= 100 * 1024 * 1024:
            self._client.files_upload(data, remote, mode=write_mode)  # type: ignore[attr-defined]
        else:
            session = self._client.files_upload_session_start(data[: self.CHUNK_SIZE])  # type: ignore[attr-defined]
            cursor = dropbox.files.UploadSessionCursor(
                session_id=session.session_id, offset=self.CHUNK_SIZE
            )
            while cursor.offset + self.CHUNK_SIZE < len(data):
                chunk = data[cursor.offset : cursor.offset + self.CHUNK_SIZE]
                self._client.files_upload_session_append_v2(chunk, cursor)  # type: ignore[attr-defined]
                cursor.offset += len(chunk)
            commit = dropbox.files.CommitInfo(path=remote, mode=write_mode)
            self._client.files_upload_session_finish(data[cursor.offset :], cursor, commit)  # type: ignore[attr-defined]
        with self._lock:
            self._link_cache.pop(remote, None)
        self._unlink_cache(remote)
        return remote.lstrip("/")

    def save_file(self, local_path: Path, rel_path: str) -> str:
        return self.save(rel_path, Path(local_path).read_bytes())

    def read_bytes(self, stored_path: str) -> bytes:
        _, resp = self._client.files_download(self._remote_path(stored_path))  # type: ignore[attr-defined]
        return resp.content

    def delete(self, stored_path: str) -> bool:
        remote = self._remote_path(stored_path)
        try:
            self._client.files_delete_v2(remote)  # type: ignore[attr-defined]
            with self._lock:
                self._link_cache.pop(remote, None)
            self._unlink_cache(remote)
            return True
        except Exception as exc:  # noqa: BLE001
            if "not_found" in str(exc).lower():
                with self._lock:
                    self._link_cache.pop(remote, None)
                self._unlink_cache(remote)
                return False
            raise

    def ensure_local_file(self, stored_path: str) -> Path:
        remote = self._remote_path(stored_path)
        target = self._cache_path(remote)
        lock = _get_download_lock(remote)
        with lock:
            if target.is_file() and target.stat().st_size > 0:
                try:
                    os.utime(target, None)
                except OSError:
                    pass
                return target
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(f"{target.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            try:
                if hasattr(self._client, "files_download_to_file"):
                    self._client.files_download_to_file(str(tmp), remote)  # type: ignore[attr-defined]
                else:
                    _, resp = self._client.files_download(remote)  # type: ignore[attr-defined]
                    tmp.write_bytes(resp.content)
                tmp.replace(target)
            except Exception as exc:
                if tmp.exists():
                    try:
                        tmp.unlink()
                    except OSError:
                        pass
                if "not_found" in str(exc).lower():
                    raise FileNotFoundError(f"Dropbox file not found: {stored_path}") from exc
                raise
            self._evict_cache_if_needed(keep=target)
            return target

    def download_to(self, stored_path: str, dest: Path) -> Path:
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        self._client.files_download_to_file(str(dest), self._remote_path(stored_path))  # type: ignore[attr-defined]
        return dest

    def get_temporary_link(self, stored_path: str) -> Optional[str]:
        remote = self._remote_path(stored_path)
        now = time.time()
        with self._lock:
            cached = self._link_cache.get(remote)
            if cached and cached[1] > now:
                return cached[0]
        try:
            res = self._client.files_get_temporary_link(remote)  # type: ignore[attr-defined]
        except Exception as exc:  # noqa: BLE001
            if "not_allowed" in str(exc).lower():
                return None
            raise
        url = str(res.link)
        with self._lock:
            self._link_cache[remote] = (url, now + self.TEMP_LINK_TTL_SEC)
        return url

    def list_folder(self, rel_folder: str = "") -> List[DropboxBrowseEntry]:
        import dropbox

        remote = self._remote_path(rel_folder)
        try:
            res = self._client.files_list_folder(remote)  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            return []
        all_items = list(res.entries)
        while res.has_more:
            res = self._client.files_list_folder_continue(res.cursor)  # type: ignore[attr-defined]
            all_items.extend(res.entries)

        root_prefix = self.root_path.rstrip("/") + "/"
        entries: List[DropboxBrowseEntry] = []
        for item in all_items:
            if item.name.startswith("."):
                continue
            is_dir = isinstance(item, dropbox.files.FolderMetadata)
            media_type = None if is_dir else detect_media_type(item.name)
            if not is_dir and media_type is None:
                continue
            display = getattr(item, "path_display", "") or ""
            rel = display[len(root_prefix) :] if display.startswith(root_prefix) else item.name
            mod = getattr(item, "server_modified", None)
            entries.append(
                DropboxBrowseEntry(
                    name=item.name,
                    path=rel,
                    is_dir=is_dir,
                    size_bytes=0 if is_dir else int(getattr(item, "size", 0) or 0),
                    media_type=media_type,
                    modified_at=mod.isoformat() if mod else None,
                )
            )
        entries.sort(key=lambda e: (not e.is_dir, e.name.lower()))
        return entries


class SupabaseImageStorage(Protocol):
    """Protocol for uploading thumbnails/keyframes/strips to private Supabase Storage."""

    def upload_image(self, storage_path: str, data: bytes, content_type: str = "image/webp") -> str: ...
    def create_signed_url(self, storage_path: Optional[str]) -> Optional[str]: ...
    def create_signed_urls(self, storage_paths: List[str]) -> Dict[str, str]: ...
    def delete_images(self, storage_paths: List[str]) -> None: ...


class LiveSupabaseImageStorage:
    """Supabase Storage wrapper with in-memory signed URL TTL cache."""

    def __init__(self, client: object, bucket: str = "taste-studio-media", ttl_seconds: int = 3600) -> None:
        self._client = client
        self.bucket = bucket
        self.ttl_seconds = ttl_seconds
        self._cache: Dict[str, Tuple[str, float]] = {}
        self._lock = threading.Lock()

    def upload_image(self, storage_path: str, data: bytes, content_type: str = "") -> str:
        clean = storage_path.strip().lstrip("/")
        if not content_type:
            guessed, _ = mimetypes.guess_type(clean)
            content_type = guessed or "image/webp"
        bucket_api = self._client.storage.from_(self.bucket)  # type: ignore[attr-defined]
        bucket_api.upload(
            path=clean,
            file=data,
            file_options={"content-type": content_type, "upsert": "true"},
        )
        with self._lock:
            self._cache.pop(clean, None)
        return clean

    def create_signed_url(self, storage_path: Optional[str]) -> Optional[str]:
        if not storage_path:
            return None
        clean = storage_path.strip().lstrip("/")
        res = self.create_signed_urls([clean])
        return res.get(clean)

    def create_signed_urls(self, storage_paths: List[str]) -> Dict[str, str]:
        unique = list(dict.fromkeys(p.strip().lstrip("/") for p in storage_paths if p))
        if not unique:
            return {}
        now = time.time()
        out: Dict[str, str] = {}
        missing: List[str] = []
        with self._lock:
            for p in unique:
                cached = self._cache.get(p)
                if cached and cached[1] > now:
                    out[p] = cached[0]
                else:
                    missing.append(p)
        if not missing:
            return out
        bucket_api = self._client.storage.from_(self.bucket)  # type: ignore[attr-defined]
        try:
            items = bucket_api.create_signed_urls(missing, self.ttl_seconds)
        except Exception:  # noqa: BLE001
            # Fallback to single signed URLs if batch call fails on older client versions
            for p in missing:
                try:
                    single = bucket_api.create_signed_url(p, self.ttl_seconds)
                    signed = single.get("signedURL") or single.get("signedUrl") or single.get("signed_url")
                    if signed:
                        out[p] = str(signed)
                        with self._lock:
                            self._cache[p] = (str(signed), now + max(60, self.ttl_seconds - 120))
                except Exception:  # noqa: BLE001
                    continue
            return out

        for item in items or []:
            path = item.get("path")
            signed = item.get("signedURL") or item.get("signedUrl") or item.get("signed_url")
            if path and signed:
                out[str(path)] = str(signed)
                with self._lock:
                    self._cache[str(path)] = (str(signed), now + max(60, self.ttl_seconds - 120))
        return out

    def delete_images(self, storage_paths: List[str]) -> None:
        clean = list(dict.fromkeys(p.strip().lstrip("/") for p in storage_paths if p))
        if not clean:
            return
        try:
            bucket_api = self._client.storage.from_(self.bucket)  # type: ignore[attr-defined]
            bucket_api.remove(clean)
        except Exception:  # noqa: BLE001
            pass
        finally:
            with self._lock:
                for p in clean:
                    self._cache.pop(p, None)
