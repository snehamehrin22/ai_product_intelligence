"""Pluggable Dropbox read/write storage backends (local synced folder or Dropbox API)."""

import hashlib
from pathlib import Path
from typing import List, Protocol

from .schemas import DropboxFileEntry


class DropboxClient(Protocol):
    """Protocol for reading raw/reference media and uploading rendered exports."""

    def exists(self, rel_path: str) -> bool: ...
    def read_bytes(self, rel_path: str) -> bytes: ...
    def download_to(self, rel_path: str, local_path: Path) -> Path: ...
    def upload_bytes(self, rel_path: str, data: bytes) -> str: ...
    def upload_file(self, local_path: Path, rel_path: str) -> str: ...
    def list_files(self, folder_rel_path: str) -> List[DropboxFileEntry]: ...
    def file_hash(self, rel_path: str) -> str: ...


def normalize_rel_path(rel_path: str, root_label: str = "Sneha Mehrin") -> str:
    """Normalize a Dropbox relative path and block directory traversal."""
    cleaned = rel_path.strip().lstrip("/")
    prefix = root_label.strip("/") + "/"
    if cleaned.startswith(prefix):
        cleaned = cleaned[len(prefix) :]
    parts = [p for p in cleaned.split("/") if p and p != "."]
    if any(p == ".." for p in parts):
        raise ValueError(f"Path traversal is not allowed: {rel_path!r}")
    if not parts:
        raise ValueError("Dropbox path cannot be empty")
    return "/".join(parts)


class LocalDropboxClient:
    """Read/write directly inside the local Dropbox-synced root directory."""

    def __init__(self, local_root: Path, logical_root: str = "Sneha Mehrin") -> None:
        self.local_root = Path(local_root).resolve()
        self.logical_root = logical_root.strip("/")

    def _resolve(self, rel_path: str) -> Path:
        norm = normalize_rel_path(rel_path, self.logical_root)
        target = (self.local_root / norm).resolve()
        try:
            target.relative_to(self.local_root)
        except ValueError as exc:
            raise ValueError(f"Resolved path escapes Dropbox root: {rel_path!r}") from exc
        return target

    def exists(self, rel_path: str) -> bool:
        return self._resolve(rel_path).exists()

    def read_bytes(self, rel_path: str) -> bytes:
        target = self._resolve(rel_path)
        if not target.is_file():
            raise FileNotFoundError(f"Dropbox file not found: {rel_path}")
        return target.read_bytes()

    def download_to(self, rel_path: str, local_path: Path) -> Path:
        data = self.read_bytes(rel_path)
        local_path = Path(local_path)
        local_path.parent.mkdir(parents=True, exist_ok=True)
        local_path.write_bytes(data)
        return local_path

    def upload_bytes(self, rel_path: str, data: bytes) -> str:
        norm = normalize_rel_path(rel_path, self.logical_root)
        target = self._resolve(norm)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(target)
        return f"{self.logical_root}/{norm}"

    def upload_file(self, local_path: Path, rel_path: str) -> str:
        return self.upload_bytes(rel_path, Path(local_path).read_bytes())

    def list_files(self, folder_rel_path: str) -> List[DropboxFileEntry]:
        norm = normalize_rel_path(folder_rel_path, self.logical_root)
        folder = self._resolve(norm)
        if not folder.exists() or not folder.is_dir():
            return []
        entries: List[DropboxFileEntry] = []
        for item in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
            if item.name.startswith("."):
                continue
            stat = item.stat()
            entries.append(
                DropboxFileEntry(
                    name=item.name,
                    path=f"{norm}/{item.name}",
                    size_bytes=0 if item.is_dir() else stat.st_size,
                    is_dir=item.is_dir(),
                )
            )
        return entries

    def file_hash(self, rel_path: str) -> str:
        h = hashlib.sha256()
        target = self._resolve(rel_path)
        if not target.is_file():
            raise FileNotFoundError(f"Dropbox file not found: {rel_path}")
        with target.open("rb") as f:
            while chunk := f.read(1024 * 1024):
                h.update(chunk)
        return h.hexdigest()


class DropboxAPIClient:
    """Dropbox OAuth refresh-token client for cloud hosting (Railway / Cloud Run)."""

    CHUNK_SIZE = 32 * 1024 * 1024

    def __init__(
        self,
        app_key: str,
        app_secret: str,
        refresh_token: str,
        root_path: str = "/Sneha Mehrin",
        client: object = None,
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
        self.logical_root = root_path.strip("/")

    def _remote_path(self, rel_path: str) -> str:
        norm = normalize_rel_path(rel_path, self.logical_root)
        return f"{self.root_path}/{norm}"

    def exists(self, rel_path: str) -> bool:
        try:
            self._client.files_get_metadata(self._remote_path(rel_path))  # type: ignore[attr-defined]
            return True
        except Exception:  # noqa: BLE001
            return False

    def read_bytes(self, rel_path: str) -> bytes:
        _, resp = self._client.files_download(self._remote_path(rel_path))  # type: ignore[attr-defined]
        return resp.content

    def download_to(self, rel_path: str, local_path: Path) -> Path:
        local_path = Path(local_path)
        local_path.parent.mkdir(parents=True, exist_ok=True)
        self._client.files_download_to_file(str(local_path), self._remote_path(rel_path))  # type: ignore[attr-defined]
        return local_path

    def upload_bytes(self, rel_path: str, data: bytes) -> str:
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
        return remote.lstrip("/")

    def upload_file(self, local_path: Path, rel_path: str) -> str:
        return self.upload_bytes(rel_path, Path(local_path).read_bytes())

    def list_files(self, folder_rel_path: str) -> List[DropboxFileEntry]:
        import dropbox

        remote = self._remote_path(folder_rel_path)
        try:
            res = self._client.files_list_folder(remote)  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            return []

        entries: List[DropboxFileEntry] = []
        all_items = list(res.entries)
        while res.has_more:
            res = self._client.files_list_folder_continue(res.cursor)  # type: ignore[attr-defined]
            all_items.extend(res.entries)

        root_prefix = self.root_path.rstrip("/") + "/"
        for item in all_items:
            display = getattr(item, "path_display", "") or ""
            rel = display[len(root_prefix) :] if display.startswith(root_prefix) else display.lstrip("/")
            is_dir = isinstance(item, dropbox.files.FolderMetadata)
            size = 0 if is_dir else int(getattr(item, "size", 0) or 0)
            mod = getattr(item, "server_modified", None)
            entries.append(
                DropboxFileEntry(
                    name=item.name,
                    path=rel,
                    size_bytes=size,
                    is_dir=is_dir,
                    modified_at=mod.isoformat() if mod else None,
                )
            )
        return entries

    def file_hash(self, rel_path: str) -> str:
        meta = self._client.files_get_metadata(self._remote_path(rel_path))  # type: ignore[attr-defined]
        content_hash = getattr(meta, "content_hash", None)
        if content_hash:
            return str(content_hash)
        return hashlib.sha256(self.read_bytes(rel_path)).hexdigest()
