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
