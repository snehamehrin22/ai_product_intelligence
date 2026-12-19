"""Tests for local and API Dropbox storage backends."""

from pathlib import Path
from types import SimpleNamespace

from instagram_reels.storage import DropboxAPIStorage, LocalDropboxStorage


def test_local_dropbox_storage_writes_atomic(tmp_path: Path) -> None:
    storage = LocalDropboxStorage(local_root=tmp_path / "Instagram Reference")
    rel = storage.relative_path("@Cafe.Creator", "2026-12-10T12:00:00Z", "XYZ123")
    assert rel == "Reels/cafe.creator/2026-12-10_XYZ123.mp4"

    saved_path = storage.save(rel, b"video-payload")
    assert saved_path == "Instagram Reference/Reels/cafe.creator/2026-12-10_XYZ123.mp4"
    assert storage.exists(rel) is True
    assert (tmp_path / "Instagram Reference" / rel).read_bytes() == b"video-payload"


def test_dropbox_api_storage_uploads_to_expected_remote_path() -> None:
    uploads = []

    class FakeDropboxClient:
        def files_upload(self, data: bytes, path: str, mode=None):
            uploads.append((path, data, mode))

    storage = DropboxAPIStorage(
        app_key="k",
        app_secret="s",
        refresh_token="r",
        root_path="/Sneha Mehrin/Instagram Reference",
        client=FakeDropboxClient(),
    )
    rel = storage.relative_path("creator_a", "2026-12-01T00:00:00Z", "CODE99")
    saved = storage.save(rel, b"mp4-bytes")

    assert saved == "Sneha Mehrin/Instagram Reference/Reels/creator_a/2026-12-01_CODE99.mp4"
    assert len(uploads) == 1
    assert uploads[0][0] == "/Sneha Mehrin/Instagram Reference/Reels/creator_a/2026-12-01_CODE99.mp4"
    assert uploads[0][1] == b"mp4-bytes"


def test_whisper_transcriber_falls_back_to_ffmpeg_when_audio_url_missing() -> None:
    from instagram_reels.transcribe import WhisperTranscriber

    seen_files = []

    class FakeTranscriptions:
        def create(self, model, file, response_format):
            seen_files.append((model, file[0], file[1], response_format))
            return SimpleNamespace(
                language="en",
                duration=10.0,
                text="Extracted audio text",
                segments=[{"start": 0.0, "end": 2.0, "text": "Extracted audio text"}],
            )

    fake_openai = SimpleNamespace(audio=SimpleNamespace(transcriptions=FakeTranscriptions()))
    transcriber = WhisperTranscriber(
        client=fake_openai,
        audio_extractor=lambda raw: b"mp3-" + raw,
    )
    transcript = transcriber.transcribe("SC123", b"raw-mp4", audio_url=None)

    assert transcript.text == "Extracted audio text"
    assert seen_files[0][1] == "SC123.mp3"
    assert seen_files[0][2] == b"mp3-raw-mp4"


def test_download_bytes_retries_on_transport_error(monkeypatch) -> None:
    import httpx
    from instagram_reels import media

    attempts = {"count": 0}
    sleeps = []

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url: str):
            attempts["count"] += 1
            if attempts["count"] < 3:
                raise httpx.ConnectError("transient dns error")
            return SimpleNamespace(content=b"ok-bytes", raise_for_status=lambda: None)

    monkeypatch.setattr(media.httpx, "Client", FakeClient)
    monkeypatch.setattr(media.time, "sleep", lambda s: sleeps.append(s))

    result = media.download_bytes("https://cdn.example.com/video.mp4")

    assert result == b"ok-bytes"
    assert attempts["count"] == 3
    assert sleeps == [1.5, 3.0]


def test_dropbox_api_storage_retries_on_oserror(monkeypatch) -> None:
    from instagram_reels import storage as storage_mod

    attempts = {"count": 0}
    sleeps = []

    class FakeDropboxClient:
        def files_upload(self, data: bytes, path: str, mode=None):
            attempts["count"] += 1
            if attempts["count"] < 3:
                raise OSError(32, "Broken pipe")

    monkeypatch.setattr(storage_mod.time, "sleep", lambda s: sleeps.append(s))

    storage = DropboxAPIStorage(
        app_key="k",
        app_secret="s",
        refresh_token="r",
        root_path="/Sneha Mehrin/Instagram Reference",
        client=FakeDropboxClient(),
    )
    saved = storage.save("Reels/creator_a/2026-12-01_RETRY1.mp4", b"mp4-bytes")

    assert saved == "Sneha Mehrin/Instagram Reference/Reels/creator_a/2026-12-01_RETRY1.mp4"
    assert attempts["count"] == 3
    assert sleeps == [2.0, 4.0]
