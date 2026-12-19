"""Shared offline fakes and fixtures for Instagram Reels service tests."""

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

import pytest

from instagram_reels.notion_client import NotionSource
from instagram_reels.pipeline import ReelIngestionService
from instagram_reels.repository import _TIER_PRIORITY, _round_robin_by_creator
from instagram_reels.schemas import (
    CreatorRecord,
    JobRecord,
    NotionReferenceRow,
    ReelMetadata,
    ReelRecord,
    ReelVisualTagsRecord,
    ReferenceReelRecord,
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
        self.visual_tags: Dict[str, ReelVisualTagsRecord] = {}
        self.dissection_pillars: Dict[str, str] = {}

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

    def get_visual_tags(self, shortcode: str) -> Optional[ReelVisualTagsRecord]:
        return self.visual_tags.get(shortcode)

    def upsert_visual_tags(
        self, tags: ReelVisualTagsRecord, preserve_manual: bool = True
    ) -> ReelVisualTagsRecord:
        existing = self.visual_tags.get(tags.shortcode)
        if preserve_manual and existing is not None and existing.classification_source == "manual":
            return existing
        if preserve_manual and existing is not None:
            updates: Dict[str, Any] = {}
            if tags.reference_tier is None and existing.reference_tier is not None:
                updates["reference_tier"] = existing.reference_tier
            if not tags.user_notes and existing.user_notes:
                updates["user_notes"] = existing.user_notes
            if updates:
                tags = tags.model_copy(update=updates)
        self.visual_tags[tags.shortcode] = tags
        return tags

    def get_dissection_pillar(self, shortcode: str) -> Optional[str]:
        return self.dissection_pillars.get(shortcode)

    def list_unclassified_reels(
        self,
        limit: int = 25,
        diverse_creators: bool = True,
        handle: Optional[str] = None,
    ) -> List[ReelRecord]:
        candidates = [
            r
            for r in self.reels.values()
            if r.status == "ingested" and r.dropbox_path and r.shortcode not in self.visual_tags
        ]
        if handle:
            clean = normalize_handle(handle)
            candidates = [r for r in candidates if r.creator_handle == clean]
        candidates.sort(key=lambda r: (r.outlier_ratio is None, -(r.outlier_ratio or 0.0)))
        if diverse_creators and not handle:
            picked = _round_robin_by_creator([r.model_dump() for r in candidates], limit)
            return [ReelRecord.model_validate(d) for d in picked]
        return candidates[:limit]

    def list_classified_reels(
        self,
        limit: int = 25,
        handle: Optional[str] = None,
    ) -> List[ReelRecord]:
        candidates = [
            r
            for r in self.reels.values()
            if r.status == "ingested" and r.dropbox_path and r.shortcode in self.visual_tags
        ]
        if handle:
            clean = normalize_handle(handle)
            candidates = [r for r in candidates if r.creator_handle == clean]
        candidates.sort(key=lambda r: (r.outlier_ratio is None, -(r.outlier_ratio or 0.0)))
        return candidates[:limit]

    def find_references(
        self,
        *,
        visual_format: Optional[str] = None,
        audio_format: Optional[str] = None,
        editing_patterns: Optional[List[str]] = None,
        caption_style: Optional[str] = None,
        primary_pillar: Optional[str] = None,
        topic: Optional[str] = None,
        handle: Optional[str] = None,
        min_outlier_ratio: Optional[float] = None,
        max_avg_shot_seconds: Optional[float] = None,
        reference_tier: Optional[str] = None,
        limit: int = 20,
    ) -> List[ReferenceReelRecord]:
        results: List[ReferenceReelRecord] = []
        for r in self.reels.values():
            if r.status != "ingested":
                continue
            v = self.visual_tags.get(r.shortcode)
            pillar = (v.primary_pillar if v else None) or self.dissection_pillars.get(r.shortcode)
            row = ReferenceReelRecord(
                shortcode=r.shortcode,
                creator_handle=r.creator_handle,
                url=r.url,
                posted_at=r.posted_at,
                views=r.views,
                likes=r.likes,
                comments=r.comments,
                duration_seconds=r.duration_seconds,
                outlier_ratio=r.outlier_ratio,
                caption=r.caption,
                script=r.script,
                dropbox_path=r.dropbox_path,
                ingested_at=r.ingested_at,
                visual_format=v.visual_format if v else None,
                audio_format=v.audio_format if v else None,
                editing_patterns=v.editing_patterns if v else [],
                caption_style=v.caption_style if v else None,
                setting=v.setting if v else None,
                avg_shot_seconds=v.avg_shot_seconds if v else None,
                cuts_per_minute=v.cuts_per_minute if v else None,
                shot_count=v.shot_count if v else None,
                editing_notes=v.editing_notes if v else "",
                primary_pillar=pillar,
                topic_tags=v.topic_tags if v else [],
                topic_summary=v.topic_summary if v else "",
                reference_tier=v.reference_tier if v else None,
                user_notes=v.user_notes if v else "",
                classification_source=v.classification_source if v else None,
                classified_at=v.classified_at if v else None,
            )
            if visual_format and row.visual_format != visual_format:
                continue
            if audio_format and row.audio_format != audio_format:
                continue
            if caption_style and row.caption_style != caption_style:
                continue
            if primary_pillar and row.primary_pillar != primary_pillar:
                continue
            if reference_tier and row.reference_tier != reference_tier:
                continue
            if handle and row.creator_handle != normalize_handle(handle):
                continue
            if editing_patterns and not all(p in row.editing_patterns for p in editing_patterns):
                continue
            if min_outlier_ratio is not None and (
                row.outlier_ratio is None or row.outlier_ratio < min_outlier_ratio
            ):
                continue
            if max_avg_shot_seconds is not None and (
                row.avg_shot_seconds is None or row.avg_shot_seconds > max_avg_shot_seconds
            ):
                continue
            if topic:
                needle = topic.lower()
                haystack = " ".join(
                    [row.topic_summary, row.editing_notes, row.script or "", row.caption]
                ).lower()
                if needle not in haystack:
                    continue
            results.append(row)
        results.sort(
            key=lambda r: (
                _TIER_PRIORITY.get(r.reference_tier, 2),
                r.outlier_ratio is None,
                -(r.outlier_ratio or 0.0),
            )
        )
        return results[:limit]

    def tag_reel(self, shortcode: str, **updates: Any) -> ReelVisualTagsRecord:
        existing = self.visual_tags.get(shortcode)
        if existing is None:
            if shortcode not in self.reels:
                raise ValueError(f"Reel {shortcode!r} not found in ig_reels")
            base: Dict[str, Any] = {
                "shortcode": shortcode,
                "visual_format": "talking_head",
                "audio_format": "direct_to_camera",
                "editing_patterns": [],
                "caption_style": "none",
                "setting": "other",
                "editing_notes": "",
                "primary_pillar": self.dissection_pillars.get(shortcode) or "other",
                "topic_tags": [],
                "topic_summary": "",
                "reference_tier": None,
                "user_notes": "",
            }
        else:
            base = existing.model_dump()
        for key, value in updates.items():
            if value is not None and key in base:
                base[key] = value
        base["classification_source"] = "manual"
        base["updated_at"] = datetime.now(timezone.utc)
        rec = ReelVisualTagsRecord.model_validate(base)
        self.visual_tags[shortcode] = rec
        return rec


class FakeVisualClassifier:
    """In-memory classifier fake for offline pipeline tests."""

    def __init__(self, fail_shortcodes: Optional[set[str]] = None) -> None:
        self.fail_shortcodes = fail_shortcodes or set()
        self.calls: List[tuple[str, Optional[str]]] = []

    def classify(
        self,
        reel: ReelRecord,
        video_bytes: bytes,
        existing_pillar: Optional[str] = None,
    ) -> ReelVisualTagsRecord:
        self.calls.append((reel.shortcode, existing_pillar))
        if reel.shortcode in self.fail_shortcodes:
            raise RuntimeError(f"Simulated vision failure for {reel.shortcode}")
        return ReelVisualTagsRecord(
            shortcode=reel.shortcode,
            visual_format="talking_head",
            audio_format="direct_to_camera",
            editing_patterns=["cutaway_cards", "jump_cuts"],
            caption_style="word_by_word_pop",
            setting="desk_studio",
            avg_shot_seconds=2.4,
            cuts_per_minute=20.0,
            shot_count=8,
            editing_notes="Opens on tight talking head with portrait cutaway cards.",
            primary_pillar=existing_pillar or "ai",
            topic_tags=["ai_agents", "growth"],
            topic_summary=f"Summary for {reel.shortcode}",
            classification_source="vision_auto",
            model_used="fake-vision",
        )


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
        classifier: Optional[FakeVisualClassifier] = None,
        auto_classify_on_ingest: bool = True,
    ) -> ReelIngestionService:
        return ReelIngestionService(
            scraper=scraper or FakeScraper(single_reel=make_reel("ABC12345")),
            transcriber=transcriber or FakeTranscriber(),
            storage=LocalDropboxStorage(local_root=tmp_path / "Instagram Reference"),
            repo=repo or InMemoryReelRepository(),
            downloader=lambda _url: b"fake-mp4-bytes",
            notion=notion,
            default_notion_database_id=default_notion_database_id,
            classifier=classifier,
            auto_classify_on_ingest=auto_classify_on_ingest,
        )

    return _factory
