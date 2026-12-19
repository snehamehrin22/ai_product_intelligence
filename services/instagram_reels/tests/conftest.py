"""Shared offline fakes and fixtures for Instagram Reels service tests."""

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

import pytest

from instagram_reels.notion_client import NotionSource
from instagram_reels.pipeline import ReelIngestionService
from instagram_reels.schemas import (
    CreatorRecord,
    JobRecord,
    NotionReferenceRow,
    ReelMetadata,
    ReelRecord,
    Transcript,
    TranscriptSegment,
    canonical_reel_url,
    normalize_handle,
)
from instagram_reels.storage import LocalDropboxStorage


class FakeScraper:
    """In-memory scraper fake with call tracking."""

    def __init__(
        self,
        remaining_budget: float = 5.0,
        single_reel: Optional[ReelMetadata] = None,
        creator_reels: Optional[List[ReelMetadata]] = None,
        followers: Optional[int] = 12000,
    ) -> None:
        self.remaining_budget = remaining_budget
        self.single_reel = single_reel
        self.creator_reels = creator_reels or []
        self.followers = followers
        self.calls: List[str] = []

    def check_budget(self, min_usd: float) -> float:
        self.calls.append("check_budget")
        if self.remaining_budget < min_usd:
            raise RuntimeError(f"Budget ${self.remaining_budget} < ${min_usd}")
        return self.remaining_budget

    def fetch_single_reel(self, url: str) -> ReelMetadata:
        self.calls.append(f"fetch_single_reel:{url}")
        if self.single_reel is None:
            raise RuntimeError("No fake single reel configured")
        return self.single_reel

    def fetch_creator_reels(self, handle: str, limit: int) -> List[ReelMetadata]:
        self.calls.append(f"fetch_creator_reels:{handle}:{limit}")
        return self.creator_reels[:limit]

    def fetch_creator_profile(self, handle: str) -> Dict[str, Any]:
        self.calls.append(f"fetch_creator_profile:{handle}")
        return {"followersCount": self.followers}


class FakeTranscriber:
    """In-memory Whisper fake."""

    def __init__(self, fail_shortcodes: Optional[set[str]] = None) -> None:
        self.fail_shortcodes = fail_shortcodes or set()
        self.calls: List[str] = []

    def transcribe(
        self, shortcode: str, video_bytes: bytes, audio_url: Optional[str] = None
    ) -> Transcript:
        self.calls.append(shortcode)
        if shortcode in self.fail_shortcodes:
            raise RuntimeError(f"Simulated Whisper failure for {shortcode}")
        return Transcript(
            model="whisper-1",
            language="en",
            audio_duration_seconds=12.5,
            text=f"Hook script for {shortcode}",
            segments=[
                TranscriptSegment(start=0.0, end=3.2, text="Hook line"),
                TranscriptSegment(start=3.2, end=12.5, text=f"Body for {shortcode}"),
            ],
        )


class FakeNotionSource:
    """In-memory Notion database fake."""

    def __init__(self, rows: Optional[List[NotionReferenceRow]] = None) -> None:
        self.rows = rows or []
        self.calls: List[tuple[str, Optional[str], Optional[int]]] = []

    def fetch_reference_rows(
        self,
        database_id: str,
        category: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[NotionReferenceRow]:
        self.calls.append((database_id, category, limit))
        filtered = [r for r in self.rows if category is None or r.category == category]
        return filtered[:limit] if limit is not None else filtered


class InMemoryReelRepository:
    """In-memory implementation of ReelRepository."""

    def __init__(self) -> None:
        self.creators: Dict[str, CreatorRecord] = {}
        self.reels: Dict[str, ReelRecord] = {}
        self.jobs: Dict[str, JobRecord] = {}

    def get_reel(self, shortcode: str) -> Optional[ReelRecord]:
        return self.reels.get(shortcode)

    def upsert_creator(self, creator: CreatorRecord) -> CreatorRecord:
        existing = self.creators.get(creator.handle)
        if existing is None:
            self.creators[creator.handle] = creator
        else:
            merged = CreatorRecord(
                handle=creator.handle,
                followers=creator.followers if creator.followers is not None else existing.followers,
                median_views=(
                    creator.median_views if creator.median_views is not None else existing.median_views
                ),
                last_scraped_at=creator.last_scraped_at or existing.last_scraped_at,
            )
            self.creators[creator.handle] = merged
        return self.creators[creator.handle]

    def upsert_reel(self, reel: ReelRecord) -> ReelRecord:
        self.reels[reel.shortcode] = reel
        return reel

    def search_reels(
        self,
        query: Optional[str] = None,
        handle: Optional[str] = None,
        min_outlier_ratio: Optional[float] = None,
        limit: int = 20,
    ) -> List[ReelRecord]:
        rows = [r for r in self.reels.values() if r.status == "ingested"]
        if handle:
            clean = normalize_handle(handle)
            rows = [r for r in rows if r.creator_handle == clean]
        if min_outlier_ratio is not None:
            rows = [
                r for r in rows if r.outlier_ratio is not None and r.outlier_ratio >= min_outlier_ratio
            ]
        if query:
            needle = query.lower()
            rows = [
                r
                for r in rows
                if needle in (r.script or "").lower() or needle in r.caption.lower()
            ]
        rows.sort(key=lambda r: (r.outlier_ratio is None, -(r.outlier_ratio or 0.0)))
        return rows[:limit]

    def create_job(self, job_type: Literal["reel", "creator", "notion"], target: str) -> JobRecord:
        job = JobRecord(
            id=str(uuid.uuid4()),
            job_type=job_type,
            target=target,
            status="queued",
            created_at=datetime.now(timezone.utc),
        )
        self.jobs[job.id] = job
        return job

    def update_job(
        self,
        job_id: str,
        status: Literal["queued", "running", "completed", "failed"],
        result: Optional[Any] = None,
        error: Optional[str] = None,
    ) -> JobRecord:
        job = self.jobs[job_id]
        updated = job.model_copy(
            update={
                "status": status,
                "result": result if result is not None else job.result,
                "error": error if error is not None else job.error,
                "completed_at": (
                    datetime.now(timezone.utc)
                    if status in {"completed", "failed"}
                    else job.completed_at
                ),
            }
        )
        self.jobs[job_id] = updated
        return updated

    def get_job(self, job_id: str) -> Optional[JobRecord]:
        return self.jobs.get(job_id)


def make_reel(
    shortcode: str,
    handle: str = "creator_one",
    views: int = 10000,
    days_ago: int = 14,
    video_url: Optional[str] = "https://cdn.example.com/video.mp4",
) -> ReelMetadata:
    posted = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()
    return ReelMetadata(
        shortcode=shortcode,
        url=canonical_reel_url(shortcode),
        handle=handle,
        views=views,
        likes=500,
        comments=25,
        duration_seconds=18.0,
        posted_at=posted,
        caption=f"Caption for {shortcode}",
        video_url=video_url,
        audio_url=None,
    )


@pytest.fixture
def make_service(tmp_path: Path):
    def _factory(
        scraper: Optional[FakeScraper] = None,
        transcriber: Optional[FakeTranscriber] = None,
        repo: Optional[InMemoryReelRepository] = None,
        notion: Optional[NotionSource] = None,
        default_notion_database_id: str = "ce3543c8-bf3e-4c49-9c13-ec3d336edb41",
    ) -> ReelIngestionService:
        return ReelIngestionService(
            scraper=scraper or FakeScraper(single_reel=make_reel("ABC12345")),
            transcriber=transcriber or FakeTranscriber(),
            storage=LocalDropboxStorage(local_root=tmp_path / "Instagram Reference"),
            repo=repo or InMemoryReelRepository(),
            downloader=lambda _url: b"fake-mp4-bytes",
            notion=notion,
            default_notion_database_id=default_notion_database_id,
        )

    return _factory
