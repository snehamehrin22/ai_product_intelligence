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
