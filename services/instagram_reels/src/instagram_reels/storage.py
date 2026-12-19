"""Pluggable Dropbox storage backends (local synced folder or Dropbox API)."""

import time
from pathlib import Path
from typing import Protocol

from .schemas import normalize_handle


class DropboxStorage(Protocol):
    """Protocol for saving downloaded reel videos to Dropbox."""

    def relative_path(self, handle: str, posted_at: str, shortcode: str) -> str: ...
    def exists(self, rel_path: str) -> bool: ...
    def save(self, rel_path: str, data: bytes) -> str: ...
    def read_bytes(self, stored_path: str) -> bytes: ...


def build_relative_path(handle: str, posted_at: str, shortcode: str) -> str:
    """Build ``Reels/<handle>/<YYYY-MM-DD>_<shortcode>.mp4``."""
    clean = normalize_handle(handle)
    date_part = posted_at[:10] if len(posted_at) >= 10 and posted_at[4:5] == "-" else "unknown-date"
    return f"Reels/{clean}/{date_part}_{shortcode}.mp4"


class LocalDropboxStorage:
    """Write directly into the local Dropbox-synced Instagram Reference directory."""

    def __init__(self, local_root: Path, logical_root: str = "Instagram Reference") -> None:
        self.local_root = Path(local_root)
        self.logical_root = logical_root.strip("/")

    def relative_path(self, handle: str, posted_at: str, shortcode: str) -> str:
        return build_relative_path(handle, posted_at, shortcode)

    def _full_path(self, rel_path: str) -> Path:
        return self.local_root / rel_path

    def exists(self, rel_path: str) -> bool:
        return self._full_path(rel_path).exists()

    def save(self, rel_path: str, data: bytes) -> str:
        target = self._full_path(rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".mp4.tmp")
        tmp.write_bytes(data)
        tmp.replace(target)
        return f"{self.logical_root}/{rel_path}"

    def _resolve_stored_path(self, stored_path: str) -> Path:
        cleaned = stored_path.strip().lstrip("/")
        if cleaned.startswith("Sneha Mehrin/"):
            cleaned = cleaned[len("Sneha Mehrin/") :]
        logical_prefix = f"{self.logical_root}/"
        if cleaned.startswith(logical_prefix):
            cleaned = cleaned[len(logical_prefix) :]
        parts = [p for p in cleaned.split("/") if p and p != "."]
        if not parts or any(p == ".." for p in parts):
            raise ValueError(f"Invalid Dropbox path: {stored_path!r}")
        root_resolved = self.local_root.resolve()
        target = (root_resolved / "/".join(parts)).resolve()
        try:
            target.relative_to(root_resolved)
        except ValueError as exc:
            raise ValueError(f"Resolved path escapes Dropbox root: {stored_path!r}") from exc
        return target

    def read_bytes(self, stored_path: str) -> bytes:
        target = self._resolve_stored_path(stored_path)
        if not target.is_file():
            raise FileNotFoundError(f"Dropbox file not found: {stored_path}")
        return target.read_bytes()


class DropboxAPIStorage:
    """Upload directly to Dropbox via OAuth refresh token (for cloud hosting)."""

    CHUNK_SIZE = 32 * 1024 * 1024

    def __init__(
        self,
        app_key: str,
        app_secret: str,
        refresh_token: str,
        root_path: str = "/Sneha Mehrin/Instagram Reference",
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

    def relative_path(self, handle: str, posted_at: str, shortcode: str) -> str:
        return build_relative_path(handle, posted_at, shortcode)

    def _remote_path(self, rel_path: str) -> str:
        return f"{self.root_path}/{rel_path}"

    def exists(self, rel_path: str) -> bool:
        try:
            self._client.files_get_metadata(self._remote_path(rel_path))  # type: ignore[attr-defined]
            return True
        except Exception:  # noqa: BLE001
            return False

    def save(self, rel_path: str, data: bytes, retries: int = 3) -> str:
        import dropbox
        import requests

        remote = self._remote_path(rel_path)
        write_mode = dropbox.files.WriteMode.overwrite
        attempts = max(1, retries)
        for attempt in range(1, attempts + 1):
            try:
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
            except (OSError, requests.exceptions.RequestException):
                if attempt >= attempts:
                    raise
                time.sleep(2.0 * attempt)
        raise RuntimeError("Unreachable Dropbox upload retry exit")

    def _candidate_remote_paths(self, stored_path: str) -> list[str]:
        cleaned = stored_path.strip().lstrip("/")
        if not cleaned or any(p == ".." for p in cleaned.split("/")):
            raise ValueError(f"Invalid Dropbox path: {stored_path!r}")

        root_clean = self.root_path.strip("/")
        candidates: list[str] = []

        def _add(p: str) -> None:
            norm = "/" + p.strip("/")
            if norm not in candidates:
                candidates.append(norm)

        if cleaned.startswith(f"{root_clean}/"):
            _add(cleaned)
        else:
            rel = cleaned
            if rel.startswith("Instagram Reference/"):
                rel = rel[len("Instagram Reference/") :]
            _add(f"{root_clean}/{rel}")
            _add(cleaned)
        return candidates

    def read_bytes(self, stored_path: str, retries: int = 3) -> bytes:
        import requests

        candidates = self._candidate_remote_paths(stored_path)
        attempts = max(1, retries)
        last_exc: Exception | None = None
        for idx, remote in enumerate(candidates):
            for attempt in range(1, attempts + 1):
                try:
                    _, resp = self._client.files_download(remote)  # type: ignore[attr-defined]
                    return resp.content
                except (OSError, requests.exceptions.RequestException) as exc:
                    last_exc = exc
                    if attempt >= attempts:
                        raise
                    time.sleep(2.0 * attempt)
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    # Only try fallback candidate on path/not_found style errors
                    if idx < len(candidates) - 1 and (
                        "not_found" in str(exc).lower() or "ApiError" in type(exc).__name__
                    ):
                        break
                    raise
        assert last_exc is not None
        raise last_exc
