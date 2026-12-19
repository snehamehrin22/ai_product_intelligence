"""Supabase persistence for creators, reels/scripts, and ingest jobs."""

import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Literal, Optional, Protocol, TypeVar

import httpx
from supabase import Client, create_client

from .schemas import (
    CreatorRecord,
    JobRecord,
    ReelRecord,
    ReelVisualTagsRecord,
    ReferenceReelRecord,
    normalize_handle,
)

T = TypeVar("T")
_TIER_PRIORITY: Dict[Optional[str], int] = {"gold": 0, "silver": 1, None: 2, "archive": 3}


def _round_robin_by_creator(rows: List[Dict[str, Any]], limit: int) -> List[Dict[str, Any]]:
    """Select up to ``limit`` rows spread round-robin across creators."""
    buckets: Dict[str, List[Dict[str, Any]]] = {}
    order: List[str] = []
    for row in rows:
        creator = str(row.get("creator_handle") or "")
        if creator not in buckets:
            buckets[creator] = []
            order.append(creator)
        buckets[creator].append(row)

    selected: List[Dict[str, Any]] = []
    depth = 0
    while len(selected) < limit:
        added = False
        for creator in order:
            bucket = buckets[creator]
            if depth < len(bucket):
                selected.append(bucket[depth])
                added = True
                if len(selected) >= limit:
                    break
        if not added:
            break
        depth += 1
    return selected


class ReelRepository(Protocol):
    """Protocol for persistence so tests can use an in-memory repository."""

    def get_reel(self, shortcode: str) -> Optional[ReelRecord]: ...
    def upsert_creator(self, creator: CreatorRecord) -> CreatorRecord: ...
    def upsert_reel(self, reel: ReelRecord) -> ReelRecord: ...
    def search_reels(
        self,
        query: Optional[str] = None,
        handle: Optional[str] = None,
        min_outlier_ratio: Optional[float] = None,
        limit: int = 20,
    ) -> List[ReelRecord]: ...
    def create_job(self, job_type: Literal["reel", "creator", "notion"], target: str) -> JobRecord: ...
    def update_job(
        self,
        job_id: str,
        status: Literal["queued", "running", "completed", "failed"],
        result: Optional[Any] = None,
        error: Optional[str] = None,
    ) -> JobRecord: ...
    def get_job(self, job_id: str) -> Optional[JobRecord]: ...
    def get_visual_tags(self, shortcode: str) -> Optional[ReelVisualTagsRecord]: ...
    def upsert_visual_tags(
        self, tags: ReelVisualTagsRecord, preserve_manual: bool = True
    ) -> ReelVisualTagsRecord: ...
    def get_dissection_pillar(self, shortcode: str) -> Optional[str]: ...
    def list_unclassified_reels(
        self,
        limit: int = 25,
        diverse_creators: bool = True,
        handle: Optional[str] = None,
    ) -> List[ReelRecord]: ...
    def list_classified_reels(
        self,
        limit: int = 25,
        handle: Optional[str] = None,
    ) -> List[ReelRecord]: ...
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
    ) -> List[ReferenceReelRecord]: ...
    def tag_reel(self, shortcode: str, **updates: Any) -> ReelVisualTagsRecord: ...


def normalize_supabase_url(url: str) -> str:
    """Normalize a Supabase project, REST, or dashboard URL to the base project URL."""
    cleaned = url.strip().rstrip("/")
    if "dashboard/project/" in cleaned:
        project_id = cleaned.split("dashboard/project/")[-1].split("/")[0]
        return f"https://{project_id}.supabase.co"
    if cleaned.lower().endswith("/rest/v1"):
        cleaned = cleaned[:-8].rstrip("/")
    return cleaned


class SupabaseReelRepository:
    """Supabase PostgREST repository targeting `ig_creators`, `ig_reels`, `ig_ingest_jobs`."""

    def __init__(self, url: str, service_role_key: str, client: Optional[Client] = None) -> None:
        if client is None:
            if not (url and service_role_key):
                raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required")
            client = create_client(normalize_supabase_url(url), service_role_key)
        self._client = client

    def _with_retry(self, fn: Callable[[], T], retries: int = 3) -> T:
        attempts = max(1, retries)
        for attempt in range(1, attempts + 1):
            try:
                return fn()
            except (OSError, httpx.TransportError):
                if attempt >= attempts:
                    raise
                time.sleep(1.0 * attempt)
        raise RuntimeError("Unreachable Supabase retry exit")

    def get_reel(self, shortcode: str) -> Optional[ReelRecord]:
        resp = self._with_retry(
            lambda: (
                self._client.table("ig_reels")
                .select("*")
                .eq("shortcode", shortcode)
                .limit(1)
                .execute()
            )
        )
        rows = resp.data or []
        return ReelRecord.model_validate(rows[0]) if rows else None

    def upsert_creator(self, creator: CreatorRecord) -> CreatorRecord:
        payload: Dict[str, Any] = {"handle": creator.handle}
        if creator.followers is not None:
            payload["followers"] = creator.followers
        if creator.median_views is not None:
            payload["median_views"] = creator.median_views
        if creator.last_scraped_at is not None:
            payload["last_scraped_at"] = creator.last_scraped_at.isoformat()

        resp = self._with_retry(
            lambda: (
                self._client.table("ig_creators")
                .upsert(payload, on_conflict="handle")
                .execute()
            )
        )
        rows = resp.data or []
        return CreatorRecord.model_validate(rows[0]) if rows else creator

    def upsert_reel(self, reel: ReelRecord) -> ReelRecord:
        payload = {
            "shortcode": reel.shortcode,
            "creator_handle": reel.creator_handle,
            "url": reel.url,
            "posted_at": reel.posted_at or None,
            "views": reel.views,
            "likes": reel.likes,
            "comments": reel.comments,
            "duration_seconds": reel.duration_seconds,
            "outlier_ratio": reel.outlier_ratio,
            "caption": reel.caption,
            "script": reel.script,
            "transcript_segments": [s.model_dump() for s in reel.transcript_segments],
            "transcript_language": reel.transcript_language,
            "dropbox_path": reel.dropbox_path,
            "status": reel.status,
            "error_message": reel.error_message,
            "ingested_at": (reel.ingested_at or datetime.now(timezone.utc)).isoformat(),
        }
        resp = self._with_retry(
            lambda: (
                self._client.table("ig_reels")
                .upsert(payload, on_conflict="shortcode")
                .execute()
            )
        )
        rows = resp.data or []
        return ReelRecord.model_validate(rows[0]) if rows else reel

    def search_reels(
        self,
        query: Optional[str] = None,
        handle: Optional[str] = None,
        min_outlier_ratio: Optional[float] = None,
        limit: int = 20,
    ) -> List[ReelRecord]:
        q = self._client.table("ig_reels").select("*").eq("status", "ingested")
        if handle:
            q = q.eq("creator_handle", handle.lstrip("@").lower())
        if min_outlier_ratio is not None:
            q = q.gte("outlier_ratio", min_outlier_ratio)
        if query:
            safe = query.replace(",", " ").strip()
            if safe:
                q = q.or_(f"script.ilike.%{safe}%,caption.ilike.%{safe}%")
        resp = (
            q.order("outlier_ratio", desc=True, nullsfirst=False)
            .order("ingested_at", desc=True)
            .limit(limit)
            .execute()
        )
        return [ReelRecord.model_validate(row) for row in (resp.data or [])]

    def create_job(self, job_type: Literal["reel", "creator", "notion"], target: str) -> JobRecord:
        resp = (
            self._client.table("ig_ingest_jobs")
            .insert({"job_type": job_type, "target": target, "status": "queued"})
            .execute()
        )
        return JobRecord.model_validate(resp.data[0])

    def update_job(
        self,
        job_id: str,
        status: Literal["queued", "running", "completed", "failed"],
        result: Optional[Any] = None,
        error: Optional[str] = None,
    ) -> JobRecord:
        payload: Dict[str, Any] = {"status": status}
        if result is not None:
            payload["result"] = result
        if error is not None:
            payload["error"] = error
        if status in {"completed", "failed"}:
            payload["completed_at"] = datetime.now(timezone.utc).isoformat()
        resp = (
            self._client.table("ig_ingest_jobs")
            .update(payload)
            .eq("id", job_id)
            .execute()
        )
        return JobRecord.model_validate(resp.data[0])

    def get_job(self, job_id: str) -> Optional[JobRecord]:
        resp = (
            self._client.table("ig_ingest_jobs")
            .select("*")
            .eq("id", job_id)
            .limit(1)
            .execute()
        )
        rows = resp.data or []
        return JobRecord.model_validate(rows[0]) if rows else None

    def get_visual_tags(self, shortcode: str) -> Optional[ReelVisualTagsRecord]:
        resp = self._with_retry(
            lambda: (
                self._client.table("ig_reel_visual_tags")
                .select("*")
                .eq("shortcode", shortcode)
                .limit(1)
                .execute()
            )
        )
        rows = resp.data or []
        return ReelVisualTagsRecord.model_validate(rows[0]) if rows else None

    def upsert_visual_tags(
        self, tags: ReelVisualTagsRecord, preserve_manual: bool = True
    ) -> ReelVisualTagsRecord:
        existing = self.get_visual_tags(tags.shortcode)
        if preserve_manual and existing is not None and existing.classification_source == "manual":
            return existing

        reference_tier = tags.reference_tier
        user_notes = tags.user_notes
        if preserve_manual and existing is not None:
            if reference_tier is None and existing.reference_tier is not None:
                reference_tier = existing.reference_tier
            if not user_notes and existing.user_notes:
                user_notes = existing.user_notes

        now_iso = datetime.now(timezone.utc).isoformat()
        payload: Dict[str, Any] = {
            "shortcode": tags.shortcode,
            "visual_format": tags.visual_format,
            "audio_format": tags.audio_format,
            "editing_patterns": tags.editing_patterns,
            "caption_style": tags.caption_style,
            "setting": tags.setting,
            "avg_shot_seconds": tags.avg_shot_seconds,
            "cuts_per_minute": tags.cuts_per_minute,
            "shot_count": tags.shot_count,
            "editing_notes": tags.editing_notes,
            "primary_pillar": tags.primary_pillar,
            "topic_tags": tags.topic_tags,
            "topic_summary": tags.topic_summary,
            "reference_tier": reference_tier,
            "user_notes": user_notes,
            "classification_source": tags.classification_source,
            "model_used": tags.model_used,
            "classified_at": (tags.classified_at or datetime.now(timezone.utc)).isoformat(),
            "updated_at": now_iso,
        }
        resp = self._with_retry(
            lambda: (
                self._client.table("ig_reel_visual_tags")
                .upsert(payload, on_conflict="shortcode")
                .execute()
            )
        )
        rows = resp.data or []
        return ReelVisualTagsRecord.model_validate(rows[0]) if rows else tags

    def get_dissection_pillar(self, shortcode: str) -> Optional[str]:
        try:
            resp = self._with_retry(
                lambda: (
                    self._client.table("si_reel_dissections")
                    .select("primary_pillar")
                    .eq("shortcode", shortcode)
                    .limit(1)
                    .execute()
                )
            )
            rows = resp.data or []
            if rows and rows[0].get("primary_pillar"):
                return str(rows[0]["primary_pillar"])
        except Exception:  # noqa: BLE001 - optional enrichment table
            return None
        return None

    def list_unclassified_reels(
        self,
        limit: int = 25,
        diverse_creators: bool = True,
        handle: Optional[str] = None,
    ) -> List[ReelRecord]:
        fetch_limit = max(limit * 10, 200) if (diverse_creators and not handle) else limit
        q = (
            self._client.table("ig_reference_library")
            .select("shortcode,creator_handle,url,posted_at,views,likes,comments,duration_seconds,outlier_ratio,caption,script,dropbox_path,ingested_at")
            .is_("visual_format", "null")
            .not_.is_("dropbox_path", "null")
        )
        if handle:
            q = q.eq("creator_handle", normalize_handle(handle))
        resp = self._with_retry(
            lambda: (
                q.order("outlier_ratio", desc=True, nullsfirst=False)
                .order("ingested_at", desc=True)
                .limit(fetch_limit)
                .execute()
            )
        )
        rows = list(resp.data or [])
        if diverse_creators and not handle:
            rows = _round_robin_by_creator(rows, limit)
        else:
            rows = rows[:limit]
        return [ReelRecord.model_validate({**r, "status": "ingested"}) for r in rows]

    def list_classified_reels(
        self,
        limit: int = 25,
        handle: Optional[str] = None,
    ) -> List[ReelRecord]:
        q = (
            self._client.table("ig_reference_library")
            .select(
                "shortcode,creator_handle,url,posted_at,views,likes,comments,duration_seconds,"
                "outlier_ratio,caption,script,dropbox_path,ingested_at"
            )
            .not_.is_("visual_format", "null")
            .not_.is_("dropbox_path", "null")
        )
        if handle:
            q = q.eq("creator_handle", normalize_handle(handle))
        resp = self._with_retry(
            lambda: (
                q.order("outlier_ratio", desc=True, nullsfirst=False)
                .order("ingested_at", desc=True)
                .limit(limit)
                .execute()
            )
        )
        rows = list(resp.data or [])
        return [ReelRecord.model_validate({**r, "status": "ingested"}) for r in rows]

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
        q = self._client.table("ig_reference_library").select("*")
        if visual_format:
            q = q.eq("visual_format", visual_format)
        if audio_format:
            q = q.eq("audio_format", audio_format)
        if caption_style:
            q = q.eq("caption_style", caption_style)
        if primary_pillar:
            q = q.eq("primary_pillar", primary_pillar)
        if reference_tier:
            q = q.eq("reference_tier", reference_tier)
        if handle:
            q = q.eq("creator_handle", normalize_handle(handle))
        if editing_patterns:
            cleaned = [p.strip() for p in editing_patterns if p and p.strip()]
            if cleaned:
                q = q.contains("editing_patterns", cleaned)
        if min_outlier_ratio is not None:
            q = q.gte("outlier_ratio", min_outlier_ratio)
        if max_avg_shot_seconds is not None:
            q = q.lte("avg_shot_seconds", max_avg_shot_seconds)
        if topic:
            safe = topic.replace(",", " ").strip()
            if safe:
                q = q.or_(
                    f"topic_summary.ilike.%{safe}%,"
                    f"editing_notes.ilike.%{safe}%,"
                    f"script.ilike.%{safe}%,"
                    f"caption.ilike.%{safe}%"
                )

        fetch_n = limit if reference_tier is not None else max(limit * 3, 60)
        resp = self._with_retry(
            lambda: (
                q.order("outlier_ratio", desc=True, nullsfirst=False)
                .order("ingested_at", desc=True)
                .limit(fetch_n)
                .execute()
            )
        )
        records = [ReferenceReelRecord.model_validate(row) for row in (resp.data or [])]
        if reference_tier is None:
            records.sort(
                key=lambda r: (
                    _TIER_PRIORITY.get(r.reference_tier, 2),
                    r.outlier_ratio is None,
                    -(r.outlier_ratio or 0.0),
                )
            )
        return records[:limit]

    def tag_reel(self, shortcode: str, **updates: Any) -> ReelVisualTagsRecord:
        existing = self.get_visual_tags(shortcode)
        if existing is None:
            if self.get_reel(shortcode) is None:
                raise ValueError(f"Reel {shortcode!r} not found in ig_reels")
            base: Dict[str, Any] = {
                "shortcode": shortcode,
                "visual_format": "talking_head",
                "audio_format": "direct_to_camera",
                "editing_patterns": [],
                "caption_style": "none",
                "setting": "other",
                "editing_notes": "",
                "primary_pillar": self.get_dissection_pillar(shortcode) or "other",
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
        record = ReelVisualTagsRecord.model_validate(base)
        return self.upsert_visual_tags(record, preserve_manual=False)
