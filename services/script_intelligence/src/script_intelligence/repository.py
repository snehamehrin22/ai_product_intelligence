"""Supabase persistence for script intelligence (paginated reads >1,000 rows)."""

from concurrent.futures import ThreadPoolExecutor
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Protocol, Sequence, Tuple, TypeVar

import httpx
from postgrest.exceptions import APIError
from supabase import Client, create_client

from .pacing import count_words
from .schemas import (
    CreatorProfile,
    DiscoveredPattern,
    MatchedPattern,
    MatchedReferenceReel,
    MatchedVoiceSample,
    PatternRun,
    ReelDissection,
    SourceReel,
    VoiceProfile,
    VoiceSample,
)

T = TypeVar("T")

_PAGE_SIZE = 1000


class ScriptIntelRepository(Protocol):
    """Protocol for persistence so tests can inject an in-memory fake."""

    def list_transcribed_reels(self, min_words: int = 25) -> List[SourceReel]: ...
    def list_dissections(self, analysis_version: str = "v1") -> List[ReelDissection]: ...
    def upsert_dissection(self, dissection: ReelDissection) -> ReelDissection: ...
    def upsert_creator_profiles(self, profiles: Sequence[CreatorProfile]) -> int: ...
    def list_creator_profiles(self) -> List[CreatorProfile]: ...
    def upsert_voice_profile(self, profile: VoiceProfile) -> VoiceProfile: ...
    def get_voice_profile(self, slug: str = "sneha") -> Optional[VoiceProfile]: ...
    def upsert_voice_samples(self, samples: Sequence[VoiceSample]) -> int: ...
    def list_voice_samples(
        self, profile_slug: str = "sneha", pillar: Optional[str] = None
    ) -> List[VoiceSample]: ...
    def update_dissection_rag_fields(self, updates: Sequence[Tuple[str, Dict[str, Any]]]) -> int: ...
    def update_pattern_rag_fields(self, pattern_id: str, fields: Dict[str, Any]) -> None: ...
    def update_voice_sample_embedding(self, sample_key: str, embedding: Sequence[float]) -> None: ...
    def list_patterns_for_run(
        self,
        run_id: str,
        dimension: Optional[str] = None,
        pillar: Optional[str] = None,
        tone_mode: Optional[str] = None,
    ) -> List[DiscoveredPattern]: ...
    def match_script_patterns(
        self,
        query_embedding: Sequence[float],
        run_id: str,
        dimension: Optional[str] = None,
        pillar: Optional[str] = None,
        tone_mode: Optional[str] = None,
        match_count: int = 5,
    ) -> List[MatchedPattern]: ...
    def match_reference_reels(
        self,
        query_embedding: Sequence[float],
        pillar: Optional[str] = None,
        tone_mode: Optional[str] = None,
        delivery_style: Optional[str] = None,
        min_outlier: Optional[float] = 1.5,
        match_count: int = 5,
    ) -> List[MatchedReferenceReel]: ...
    def match_voice_samples(
        self,
        query_embedding: Sequence[float],
        profile_slug: str = "sneha",
        pillar: Optional[str] = None,
        tone_mode: Optional[str] = None,
        match_count: int = 3,
    ) -> List[MatchedVoiceSample]: ...
    def get_reels_by_shortcodes(self, shortcodes: Sequence[str]) -> List[SourceReel]: ...
    def save_pattern_run(
        self, run: PatternRun, patterns: Sequence[DiscoveredPattern]
    ) -> Tuple[PatternRun, List[DiscoveredPattern]]: ...
    def get_latest_pattern_run(self) -> Optional[Tuple[PatternRun, List[DiscoveredPattern]]]: ...


def normalize_supabase_url(url: str) -> str:
    cleaned = url.strip().rstrip("/")
    if "dashboard/project/" in cleaned:
        project_id = cleaned.split("dashboard/project/")[-1].split("/")[0]
        return f"https://{project_id}.supabase.co"
    if cleaned.lower().endswith("/rest/v1"):
        cleaned = cleaned[:-8].rstrip("/")
    return cleaned


class SupabaseScriptIntelRepository:
    """Supabase PostgREST repository with pagination over PostgREST's 1,000-row cap."""

    def __init__(self, url: str, service_role_key: str, client: Optional[Client] = None) -> None:
        if client is None:
            if not (url and service_role_key):
                raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required")
            client = create_client(normalize_supabase_url(url), service_role_key)
        self._client = client
        self._lock = threading.Lock()

    def _with_retry(self, fn: Callable[[], T], retries: int = 4) -> T:
        attempts = max(1, retries)
        for attempt in range(1, attempts + 1):
            try:
                with self._lock:
                    return fn()
            except (OSError, httpx.TransportError):
                if attempt >= attempts:
                    raise
                time.sleep(1.0 * attempt)
            except APIError as exc:
                msg = str(exc).lower()
                is_edge_blip = (
                    "cloudflare" in msg
                    or "bad gateway" in msg
                    or "502" in msg
                    or "503" in msg
                    or "504" in msg
                    or "400 bad request" in msg
                )
                if not is_edge_blip or attempt >= attempts:
                    raise
                time.sleep(min(8.0, 1.0 * (2 ** (attempt - 1))))
        raise RuntimeError("Unreachable Supabase retry exit")

    def _fetch_all_pages(self, build_query: Callable[[], Any]) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        offset = 0
        while True:
            page_start = offset
            page_end = offset + _PAGE_SIZE - 1
            resp = self._with_retry(lambda: build_query().range(page_start, page_end).execute())
            batch = resp.data or []
            rows.extend(batch)
            if len(batch) < _PAGE_SIZE:
                break
            offset += _PAGE_SIZE
        return rows

    def list_transcribed_reels(self, min_words: int = 25) -> List[SourceReel]:
        rows = self._fetch_all_pages(
            lambda: (
                self._client.table("ig_reels")
                .select(
                    "shortcode,creator_handle,url,views,likes,comments,duration_seconds,"
                    "outlier_ratio,caption,script,transcript_segments,transcript_language,dropbox_path"
                )
                .eq("status", "ingested")
                .not_.is_("script", "null")
                .order("shortcode")
            )
        )
        reels: List[SourceReel] = []
        for row in rows:
            script = (row.get("script") or "").strip()
            if count_words(script) < min_words:
                continue
            row["script"] = script
            row["caption"] = row.get("caption") or ""
            row["transcript_segments"] = row.get("transcript_segments") or []
            reels.append(SourceReel.model_validate(row))
        return reels

    def list_dissections(self, analysis_version: str = "v1") -> List[ReelDissection]:
        rows = self._fetch_all_pages(
            lambda: (
                self._client.table("si_reel_dissections")
                .select("*")
                .eq("analysis_version", analysis_version)
                .order("shortcode")
            )
        )
        return [ReelDissection.model_validate(row) for row in rows]

    def upsert_dissection(self, dissection: ReelDissection) -> ReelDissection:
        payload = dissection.model_dump(mode="json")
        resp = self._with_retry(
            lambda: (
                self._client.table("si_reel_dissections")
                .upsert(payload, on_conflict="shortcode")
                .execute()
            )
        )
        rows = resp.data or []
        return ReelDissection.model_validate(rows[0]) if rows else dissection

    def upsert_creator_profiles(self, profiles: Sequence[CreatorProfile]) -> int:
        if not profiles:
            return 0
        payloads = [p.model_dump(mode="json") for p in profiles]
        batch_size = 100
        for i in range(0, len(payloads), batch_size):
            chunk = payloads[i : i + batch_size]
            self._with_retry(
                lambda: (
                    self._client.table("si_creator_profiles")
                    .upsert(chunk, on_conflict="creator_handle")
                    .execute()
                )
            )
        return len(payloads)

    def list_creator_profiles(self) -> List[CreatorProfile]:
        rows = self._fetch_all_pages(
            lambda: self._client.table("si_creator_profiles").select("*").order("creator_handle")
        )
        return [CreatorProfile.model_validate(row) for row in rows]

    def upsert_voice_profile(self, profile: VoiceProfile) -> VoiceProfile:
        payload = profile.model_dump(mode="json")
        resp = self._with_retry(
            lambda: (
                self._client.table("si_voice_profiles")
                .upsert(payload, on_conflict="slug")
                .execute()
            )
        )
        rows = resp.data or []
        return VoiceProfile.model_validate(rows[0]) if rows else profile

    def get_voice_profile(self, slug: str = "sneha") -> Optional[VoiceProfile]:
        resp = self._with_retry(
            lambda: (
                self._client.table("si_voice_profiles")
                .select("*")
                .eq("slug", slug)
                .limit(1)
                .execute()
            )
        )
        rows = resp.data or []
        return VoiceProfile.model_validate(rows[0]) if rows else None

    def upsert_voice_samples(self, samples: Sequence[VoiceSample]) -> int:
        if not samples:
            return 0
        payloads = [s.model_dump(mode="json", exclude={"id", "created_at"}) for s in samples]
        self._with_retry(
            lambda: (
                self._client.table("si_voice_samples")
                .upsert(payloads, on_conflict="sample_key")
                .execute()
            )
        )
        return len(payloads)

    def list_voice_samples(
        self, profile_slug: str = "sneha", pillar: Optional[str] = None
    ) -> List[VoiceSample]:
        def _query():
            q = (
                self._client.table("si_voice_samples")
                .select("*")
                .eq("profile_slug", profile_slug)
                .order("sample_key")
            )
            if pillar:
                q = q.eq("pillar", pillar)
            return q

        rows = self._fetch_all_pages(_query)
        return [VoiceSample.model_validate(row) for row in rows]

    def update_dissection_rag_fields(
        self, updates: Sequence[Tuple[str, Dict[str, Any]]], max_workers: int = 1
    ) -> int:
        if not updates:
            return 0
        for sc, fields in updates:
            self._with_retry(
                lambda sc=sc, fields=fields: (
                    self._client.table("si_reel_dissections")
                    .update(fields)
                    .eq("shortcode", sc)
                    .execute()
                )
            )
        return len(updates)

    def update_pattern_rag_fields(self, pattern_id: str, fields: Dict[str, Any]) -> None:
        self._with_retry(
            lambda: (
                self._client.table("si_patterns")
                .update(fields)
                .eq("id", pattern_id)
                .execute()
            )
        )

    def update_voice_sample_embedding(self, sample_key: str, embedding: Sequence[float]) -> None:
        self._with_retry(
            lambda: (
                self._client.table("si_voice_samples")
                .update({"embedding": list(embedding)})
                .eq("sample_key", sample_key)
                .execute()
            )
        )

    def list_patterns_for_run(
        self,
        run_id: str,
        dimension: Optional[str] = None,
        pillar: Optional[str] = None,
        tone_mode: Optional[str] = None,
    ) -> List[DiscoveredPattern]:
        def _query():
            q = self._client.table("si_patterns").select("*").eq("run_id", run_id)
            if dimension:
                q = q.eq("dimension", dimension)
            if pillar:
                q = q.contains("pillars", [pillar])
            if tone_mode:
                q = q.contains("tone_modes", [tone_mode])
            return q.order("median_outlier_ratio", desc=True, nullsfirst=False)

        rows = self._fetch_all_pages(_query)
        return [DiscoveredPattern.model_validate(r) for r in rows]

    def match_script_patterns(
        self,
        query_embedding: Sequence[float],
        run_id: str,
        dimension: Optional[str] = None,
        pillar: Optional[str] = None,
        tone_mode: Optional[str] = None,
        match_count: int = 5,
    ) -> List[MatchedPattern]:
        params = {
            "query_embedding": list(query_embedding),
            "p_run_id": run_id,
            "p_dimension": dimension,
            "p_pillar": pillar,
            "p_tone_mode": tone_mode,
            "match_count": match_count,
        }
        resp = self._with_retry(lambda: self._client.rpc("match_script_patterns", params).execute())
        return [MatchedPattern.model_validate(r) for r in (resp.data or [])]

    def match_reference_reels(
        self,
        query_embedding: Sequence[float],
        pillar: Optional[str] = None,
        tone_mode: Optional[str] = None,
        delivery_style: Optional[str] = None,
        min_outlier: Optional[float] = 1.5,
        match_count: int = 5,
    ) -> List[MatchedReferenceReel]:
        params = {
            "query_embedding": list(query_embedding),
            "p_pillar": pillar,
            "p_tone_mode": tone_mode,
            "p_delivery_style": delivery_style,
            "p_min_outlier": min_outlier,
            "match_count": match_count,
        }
        resp = self._with_retry(lambda: self._client.rpc("match_reference_reels", params).execute())
        return [MatchedReferenceReel.model_validate(r) for r in (resp.data or [])]

    def match_voice_samples(
        self,
        query_embedding: Sequence[float],
        profile_slug: str = "sneha",
        pillar: Optional[str] = None,
        tone_mode: Optional[str] = None,
        match_count: int = 3,
    ) -> List[MatchedVoiceSample]:
        params = {
            "query_embedding": list(query_embedding),
            "p_profile_slug": profile_slug,
            "p_pillar": pillar,
            "p_tone_mode": tone_mode,
            "match_count": match_count,
        }
        resp = self._with_retry(lambda: self._client.rpc("match_voice_samples", params).execute())
        return [MatchedVoiceSample.model_validate(r) for r in (resp.data or [])]

    def get_reels_by_shortcodes(self, shortcodes: Sequence[str]) -> List[SourceReel]:
        if not shortcodes:
            return []
        unique = list(dict.fromkeys(shortcodes))
        resp = self._with_retry(
            lambda: (
                self._client.table("ig_reels")
                .select(
                    "shortcode,creator_handle,url,views,likes,comments,duration_seconds,"
                    "outlier_ratio,caption,script,transcript_segments,transcript_language,dropbox_path"
                )
                .in_("shortcode", unique)
                .execute()
            )
        )
        out: List[SourceReel] = []
        for row in resp.data or []:
            row["script"] = (row.get("script") or "").strip()
            row["caption"] = row.get("caption") or ""
            row["transcript_segments"] = row.get("transcript_segments") or []
            out.append(SourceReel.model_validate(row))
        return out

    def save_pattern_run(
        self, run: PatternRun, patterns: Sequence[DiscoveredPattern]
    ) -> Tuple[PatternRun, List[DiscoveredPattern]]:
        run_payload = run.model_dump(mode="json", exclude={"id"})
        run_resp = self._with_retry(
            lambda: self._client.table("si_pattern_runs").insert(run_payload).execute()
        )
        saved_run = PatternRun.model_validate(run_resp.data[0])
        assert saved_run.id is not None

        pat_payloads = []
        for p in patterns:
            item = p.model_dump(mode="json")
            item["run_id"] = saved_run.id
            pat_payloads.append(item)

        saved_patterns: List[DiscoveredPattern] = []
        if pat_payloads:
            pat_resp = self._with_retry(
                lambda: self._client.table("si_patterns").insert(pat_payloads).execute()
            )
            saved_patterns = [DiscoveredPattern.model_validate(r) for r in (pat_resp.data or [])]

        return saved_run, saved_patterns

    def get_latest_pattern_run(self) -> Optional[Tuple[PatternRun, List[DiscoveredPattern]]]:
        run_resp = self._with_retry(
            lambda: (
                self._client.table("si_pattern_runs")
                .select("*")
                .order("created_at", desc=True)
                .limit(1)
                .execute()
            )
        )
        runs = run_resp.data or []
        if not runs:
            return None
        run = PatternRun.model_validate(runs[0])
        pat_resp = self._with_retry(
            lambda: (
                self._client.table("si_patterns")
                .select("*")
                .eq("run_id", run.id)
                .execute()
            )
        )
        patterns = [DiscoveredPattern.model_validate(r) for r in (pat_resp.data or [])]
        return run, patterns
