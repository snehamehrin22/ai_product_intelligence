"""Supabase persistence for creators, reels/scripts, and ingest jobs."""

import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Literal, Optional, Protocol, TypeVar

import httpx
from supabase import Client, create_client

from .schemas import CreatorRecord, JobRecord, ReelRecord

T = TypeVar("T")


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
