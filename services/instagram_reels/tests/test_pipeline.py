"""Tests for end-to-end single-reel and creator ingestion pipelines."""

from pathlib import Path

from instagram_reels.pipeline import ReelIngestionService
from instagram_reels.storage import LocalDropboxStorage
from conftest import FakeScraper, FakeTranscriber, InMemoryReelRepository, make_reel


def test_ingest_reel_happy_path_and_idempotent_skip(tmp_path: Path) -> None:
    repo = InMemoryReelRepository()
    scraper = FakeScraper(single_reel=make_reel("REEL1", handle="alice", views=4200))
    transcriber = FakeTranscriber()
    storage = LocalDropboxStorage(local_root=tmp_path / "Instagram Reference")
    svc = ReelIngestionService(
        scraper=scraper,
        transcriber=transcriber,
        storage=storage,
        repo=repo,
        downloader=lambda _url: b"mp4-data",
    )

    first = svc.ingest_reel("https://www.instagram.com/reel/REEL1/")
    assert first.status == "ingested"
    assert first.reel is not None
    assert first.reel.script == "Hook script for REEL1"
    assert first.dropbox_path is not None
    assert "Reels/alice/" in first.dropbox_path
    assert "REEL1.mp4" in first.dropbox_path
    assert "alice" in repo.creators

    # Second run skips without calling Apify or Whisper again
    calls_before = list(scraper.calls)
    second = svc.ingest_reel("https://www.instagram.com/reel/REEL1/")
    assert second.status == "skipped"
    assert scraper.calls == calls_before
    assert len(transcriber.calls) == 1

    # force=True re-runs ingestion
    forced = svc.ingest_reel("https://www.instagram.com/reel/REEL1/", force=True)
    assert forced.status == "ingested"
    assert len(transcriber.calls) == 2


def test_ingest_creator_selects_top_outliers_and_isolates_failures(tmp_path: Path) -> None:
    repo = InMemoryReelRepository()
    reels = [
        make_reel("LOW1", handle="bob", views=1000, days_ago=20),
        make_reel("MED1", handle="bob", views=2000, days_ago=18),
        make_reel("MED2", handle="bob", views=3000, days_ago=15),
        make_reel("TOP2", handle="bob", views=9000, days_ago=12),
        make_reel("TOP1", handle="bob", views=15000, days_ago=10),
    ]
    scraper = FakeScraper(creator_reels=reels, followers=55000)
    transcriber = FakeTranscriber(fail_shortcodes={"TOP2"})
    storage = LocalDropboxStorage(local_root=tmp_path / "Instagram Reference")
    svc = ReelIngestionService(
        scraper=scraper,
        transcriber=transcriber,
        storage=storage,
        repo=repo,
        downloader=lambda _url: b"mp4-data",
    )

    summary = svc.ingest_creator("@Bob", top_n=2, scan_limit=10)
    assert summary.handle == "bob"
    assert summary.followers == 55000
    assert summary.median_views == 3000.0
    assert summary.scanned_count == 5
    assert summary.selected_count == 2
    assert [r.shortcode for r in summary.ingested] == ["TOP1"]
    assert [r.shortcode for r in summary.failed] == ["TOP2"]

    # Successful reel saved with outlier_ratio; failed reel recorded cleanly
    top1 = repo.get_reel("TOP1")
    top2 = repo.get_reel("TOP2")
    assert top1 is not None and top1.outlier_ratio == 5.0 and top1.status == "ingested"
    assert top2 is not None and top2.status == "failed" and "Simulated Whisper failure" in (top2.error_message or "")


def test_ingest_creator_upserts_collaborator_creator_handle(tmp_path: Path) -> None:
    repo = InMemoryReelRepository()
    reels = [
        make_reel("COLLAB1", handle="collab_partner", views=25000, days_ago=12),
        make_reel("OWN1", handle="main_creator", views=5000, days_ago=14),
    ]
    scraper = FakeScraper(creator_reels=reels)
    svc = ReelIngestionService(
        scraper=scraper,
        transcriber=FakeTranscriber(),
        storage=LocalDropboxStorage(local_root=tmp_path / "Instagram Reference"),
        repo=repo,
        downloader=lambda _url: b"mp4-data",
    )

    summary = svc.ingest_creator("main_creator", top_n=2, scan_limit=10)
    assert [r.shortcode for r in summary.ingested] == ["COLLAB1", "OWN1"]
    assert "main_creator" in repo.creators
    assert "collab_partner" in repo.creators


def test_ingest_creator_continues_when_failure_upsert_raises(tmp_path: Path) -> None:
    class FlakyErrorRepo(InMemoryReelRepository):
        def upsert_reel(self, reel):
            if reel.status == "failed":
                raise OSError(60, "Operation timed out")
            return super().upsert_reel(reel)

    class FlakyTranscriber(FakeTranscriber):
        def transcribe(self, shortcode: str, video_bytes: bytes, audio_url=None):
            if shortcode == "BAD1":
                raise RuntimeError("Whisper error")
            return super().transcribe(shortcode, video_bytes, audio_url)

    repo = FlakyErrorRepo()
    reels = [
        make_reel("BAD1", handle="alice", views=25000, days_ago=12),
        make_reel("GOOD1", handle="alice", views=20000, days_ago=14),
    ]
    svc = ReelIngestionService(
        scraper=FakeScraper(creator_reels=reels),
        transcriber=FlakyTranscriber(),
        storage=LocalDropboxStorage(local_root=tmp_path / "Instagram Reference"),
        repo=repo,
        downloader=lambda _url: b"mp4-data",
    )

    summary = svc.ingest_creator("alice", top_n=2, scan_limit=10)
    assert [r.shortcode for r in summary.failed] == ["BAD1"]
    assert [r.shortcode for r in summary.ingested] == ["GOOD1"]
    assert repo.get_reel("GOOD1") is not None


def test_whisper_transcriber_falls_back_to_ffmpeg_when_audio_url_fails() -> None:
    from instagram_reels.transcribe import WhisperTranscriber

    calls: list[str] = []

    class FakeTranscriptions:
        def create(self, model, file, response_format):
            filename, _payload = file
            calls.append(filename)
            if filename.endswith(".mp4"):
                raise RuntimeError("BadRequestError: could not be decoded")
            return {"text": "Fallback ok", "language": "en", "duration": 3.0, "segments": []}

    class FakeAudio:
        transcriptions = FakeTranscriptions()

    class FakeClient:
        audio = FakeAudio()

    extracted: list[bytes] = []

    def fake_extractor(video_bytes: bytes) -> bytes:
        extracted.append(video_bytes)
        return b"mp3-bytes"

    transcriber = WhisperTranscriber(
        client=FakeClient(),
        downloader=lambda _url: b"bad-audio-stream",
        audio_extractor=fake_extractor,
    )
    transcript = transcriber.transcribe(
        shortcode="REELX",
        video_bytes=b"mp4-video-bytes",
        audio_url="https://cdn.example.com/audio.mp4",
    )

    assert transcript.text == "Fallback ok"
    assert calls == ["REELX.mp4", "REELX.mp3"]
    assert extracted == [b"mp4-video-bytes"]
