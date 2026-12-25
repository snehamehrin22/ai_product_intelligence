from pathlib import Path

from fastapi.testclient import TestClient

from conftest import (
    FakeAnalyzer,
    FakeImageStorage,
    FakeTextEmbedder,
    FakeTranscriber,
    FakeVisualEmbedder,
    InMemoryTasteRepository,
)
from taste_studio.api import create_app
from taste_studio.config import Settings
from taste_studio.service import TasteStudioService
from taste_studio.storage import LocalDropboxMediaStorage


def _make_client(tmp_path: Path, sample_video_path: Path, api_key: str = "secret-key"):
    dropbox = LocalDropboxMediaStorage(local_root=tmp_path)
    stored = dropbox.save("Reels/bob/2026-12-02_XYZ999.mp4", sample_video_path.read_bytes())
    repo = InMemoryTasteRepository()
    repo.ig_reels["XYZ999"] = {
        "shortcode": "XYZ999",
        "creator_handle": "bob",
        "url": "https://instagram.com/reel/XYZ999/",
        "views": 50000,
        "duration_seconds": 3.0,
        "outlier_ratio": 2.8,
        "caption": "Bob reel",
        "dropbox_path": stored,
        "transcript_segments": [],
    }
    svc = TasteStudioService(
        repo=repo,
        dropbox=dropbox,
        image_storage=FakeImageStorage(),
        text_embedder=FakeTextEmbedder(),
        visual_embedder=FakeVisualEmbedder(),
        transcriber=FakeTranscriber("Great zoom cut"),
        analyzer=FakeAnalyzer(),
    )
    cfg = Settings(service_api_key=api_key, frontend_dist_dir=tmp_path / "nonexistent")
    app = create_app(service_factory=lambda: svc, settings=cfg)
    return TestClient(app)


def test_username_password_setup_login_stream_review_and_export(tmp_path: Path, sample_video_path: Path):
    client = _make_client(tmp_path, sample_video_path, api_key="test-pass")

    # Initial state: needs one-time owner account creation
    me = client.get("/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["authenticated"] is False
    assert me.json()["needs_setup"] is True

    # Protected routes reject unauthenticated requests
    assert client.get("/v1/library/reels").status_code == 401
    assert client.get("/health").status_code == 200

    # Bearer SERVICE_API_KEY still works for programmatic API / MCP calls
    assert (
        client.get("/v1/library/reels", headers={"Authorization": "Bearer test-pass"}).status_code == 200
    )

    # First-time setup validates password length and creates owner account
    assert (
        client.post("/v1/auth/setup", json={"username": "sneha", "password": "short"}).status_code == 400
    )
    setup = client.post("/v1/auth/setup", json={"username": "Sneha", "password": "strong-password-123"})
    assert setup.status_code == 200
    assert setup.json()["authenticated"] is True
    assert setup.json()["needs_setup"] is False
    assert setup.json()["username"] == "sneha"

    # Second setup attempt is locked out
    assert (
        client.post("/v1/auth/setup", json={"username": "other", "password": "another-password"}).status_code
        == 403
    )

    # Logout clears cookie -> protected route returns 401
    client.post("/v1/auth/logout")
    assert client.get("/v1/library/reels").status_code == 401

    # Wrong password rejected; valid username/password succeeds and sets session cookie
    assert (
        client.post("/v1/auth/login", json={"username": "sneha", "password": "wrong-password"}).status_code
        == 401
    )
    login = client.post("/v1/auth/login", json={"username": "sneha", "password": "strong-password-123"})
    assert login.status_code == 200
    assert login.json()["authenticated"] is True
    assert login.json()["username"] == "sneha"

    # Browse IG reels & open asset
    reels = client.get("/v1/library/reels").json()
    assert len(reels) == 1 and reels[0]["shortcode"] == "XYZ999"

    opened = client.post("/v1/assets/from-reel/XYZ999")
    assert opened.status_code == 200
    asset_id = opened.json()["id"]

    # Range video streaming works with session cookie (no Authorization header needed for <video>)
    stream = client.get(f"/v1/assets/{asset_id}/stream", headers={"Range": "bytes=0-1023"})
    assert stream.status_code == 206
    assert len(stream.content) == 1024

    # Voice note transcription
    vt = client.post("/v1/voice/transcribe", files={"file": ("note.webm", b"fake-audio", "audio/webm")})
    assert vt.status_code == 200
    assert vt.json()["text"] == "Great zoom cut"

    # Batch Save Review with sync indexing
    review = client.post(
        f"/v1/assets/{asset_id}/review?sync=true",
        json={
            "overall_note": "Solid opening hook",
            "moments": [
                {
                    "start_seconds": 0.4,
                    "end_seconds": 1.8,
                    "pause_seconds": 1.0,
                    "note_text": "Clean cut timing",
                    "aspects": ["edit"],
                }
            ],
            "delete_moment_ids": [],
        },
    )
    assert review.status_code == 200
    data = review.json()
    assert data["asset"]["review_status"] == "indexed"
    moment_id = data["moments"][0]["id"]

    # Export and download clip
    exp = client.post(f"/v1/moments/{moment_id}/export", json={"export_format": "mp3"})
    assert exp.status_code == 200
    dl = client.get(exp.json()["download_url"])
    assert dl.status_code == 200
    assert len(dl.content) > 500

    # Delete from library only hides reel & removes asset while keeping Dropbox file
    del_lib = client.delete(f"/v1/assets/{asset_id}?delete_dropbox=false")
    assert del_lib.status_code == 200
    assert del_lib.json()["deleted_from_library"] is True
    assert del_lib.json()["deleted_from_dropbox"] is False
    assert client.get(f"/v1/assets/{asset_id}").status_code == 404
    assert client.get("/v1/library/reels").json() == []

    # Delete from Dropbox & library removes the underlying reel + file
    del_dbx = client.delete("/v1/library/reels/XYZ999?delete_dropbox=true")
    assert del_dbx.status_code == 200
    assert del_dbx.json()["deleted_from_dropbox"] is True
