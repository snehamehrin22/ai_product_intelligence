"""Persistence repository for styles and edit jobs (Supabase + in-memory fake/dev)."""

import uuid
from datetime import datetime, timezone
from typing import Dict, List, Literal, Optional, Protocol

from supabase import Client, create_client

from .schemas import (
    AudioInfo,
    EditJobRecord,
    EditPlan,
    JobStatus,
    QAReport,
    StyleRecord,
    VideoStyleSpec,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class VideoEditorRepository(Protocol):
    """Protocol for persisting `ve_styles` and `ve_edit_jobs`."""

    def get_style_by_id(self, style_id: str) -> Optional[StyleRecord]: ...
    def get_style_by_name(self, name: str) -> Optional[StyleRecord]: ...
    def get_style_by_hash(self, content_hash: str) -> Optional[StyleRecord]: ...
    def list_styles(self, limit: int = 50) -> List[StyleRecord]: ...
    def upsert_style(
        self,
        *,
        name: str,
        reference_dropbox_path: str,
        content_hash: str,
        style_spec: VideoStyleSpec,
        contact_sheet_dropbox_path: Optional[str] = None,
        reference_reel_shortcode: Optional[str] = None,
        source_dropbox_paths: Optional[List[str]] = None,
        audio_sfx_profile: Optional[Dict[str, object]] = None,
        guidelines_markdown: str = "",
    ) -> StyleRecord: ...

    def create_job(
        self,
        *,
        style_id: Optional[str],
        raw_dropbox_paths: List[str],
        broll_dropbox_paths: List[str],
        instructions: str,
        render_backend: Literal["remotion", "ffmpeg"],
        export_capcut_draft: bool = False,
        parent_job_id: Optional[str] = None,
        raw_transcript: Optional[AudioInfo] = None,
        edit_plan: Optional[EditPlan] = None,
    ) -> EditJobRecord: ...

    def get_job(self, job_id: str) -> Optional[EditJobRecord]: ...

    def update_job(
        self,
        job_id: str,
        *,
        status: Optional[JobStatus] = None,
        stage_message: Optional[str] = None,
        raw_transcript: Optional[AudioInfo] = None,
        edit_plan: Optional[EditPlan] = None,
        qa_report: Optional[QAReport] = None,
        output_dropbox_path: Optional[str] = None,
        contact_sheet_dropbox_path: Optional[str] = None,
        capcut_draft_dropbox_path: Optional[str] = None,
        error: Optional[str] = None,
    ) -> EditJobRecord: ...


def normalize_supabase_url(url: str) -> str:
    """Normalize a Supabase project, REST, or dashboard URL to the base project URL."""
    cleaned = url.strip().rstrip("/")
    if "dashboard/project/" in cleaned:
        project_id = cleaned.split("dashboard/project/")[-1].split("/")[0]
        return f"https://{project_id}.supabase.co"
    if cleaned.lower().endswith("/rest/v1"):
        cleaned = cleaned[:-8].rstrip("/")
    return cleaned


class SupabaseVideoEditorRepository:
    """Supabase PostgREST implementation backed by `ve_styles` and `ve_edit_jobs`."""

    def __init__(self, url: str, service_role_key: str, client: Optional[Client] = None) -> None:
        if client is None:
            if not (url and service_role_key):
                raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required")
            client = create_client(normalize_supabase_url(url), service_role_key)
        self._db = client

    def get_style_by_id(self, style_id: str) -> Optional[StyleRecord]:
        res = self._db.table("ve_styles").select("*").eq("id", style_id).limit(1).execute()
        return StyleRecord.model_validate(res.data[0]) if res.data else None

    def get_style_by_name(self, name: str) -> Optional[StyleRecord]:
        res = self._db.table("ve_styles").select("*").eq("name", name).limit(1).execute()
        return StyleRecord.model_validate(res.data[0]) if res.data else None

    def get_style_by_hash(self, content_hash: str) -> Optional[StyleRecord]:
        res = (
            self._db.table("ve_styles")
            .select("*")
            .eq("content_hash", content_hash)
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        return StyleRecord.model_validate(res.data[0]) if res.data else None

    def list_styles(self, limit: int = 50) -> List[StyleRecord]:
        res = (
            self._db.table("ve_styles")
            .select("*")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return [StyleRecord.model_validate(row) for row in (res.data or [])]

    def upsert_style(
        self,
        *,
        name: str,
        reference_dropbox_path: str,
        content_hash: str,
        style_spec: VideoStyleSpec,
        contact_sheet_dropbox_path: Optional[str] = None,
        reference_reel_shortcode: Optional[str] = None,
        source_dropbox_paths: Optional[List[str]] = None,
        audio_sfx_profile: Optional[Dict[str, object]] = None,
        guidelines_markdown: str = "",
    ) -> StyleRecord:
        payload = {
            "name": name,
            "reference_dropbox_path": reference_dropbox_path,
            "reference_reel_shortcode": reference_reel_shortcode,
            "content_hash": content_hash,
            "style_spec": style_spec.model_dump(mode="json"),
            "contact_sheet_dropbox_path": contact_sheet_dropbox_path,
            "source_dropbox_paths": source_dropbox_paths
            if source_dropbox_paths is not None
            else (style_spec.source_references or [reference_dropbox_path]),
            "audio_sfx_profile": audio_sfx_profile
            if audio_sfx_profile is not None
            else style_spec.audio_sfx_profile.model_dump(mode="json"),
            "guidelines_markdown": guidelines_markdown or style_spec.guidelines_markdown,
            "updated_at": _now_iso(),
        }
        res = self._db.table("ve_styles").upsert(payload, on_conflict="name").execute()
        return StyleRecord.model_validate(res.data[0])

    def create_job(
        self,
        *,
        style_id: Optional[str],
        raw_dropbox_paths: List[str],
        broll_dropbox_paths: List[str],
        instructions: str,
        render_backend: Literal["remotion", "ffmpeg"],
        export_capcut_draft: bool = False,
        parent_job_id: Optional[str] = None,
        raw_transcript: Optional[AudioInfo] = None,
        edit_plan: Optional[EditPlan] = None,
    ) -> EditJobRecord:
        payload = {
            "style_id": style_id,
            "parent_job_id": parent_job_id,
            "raw_dropbox_paths": raw_dropbox_paths,
            "broll_dropbox_paths": broll_dropbox_paths,
            "instructions": instructions,
            "render_backend": render_backend,
            "export_capcut_draft": export_capcut_draft,
            "status": "queued",
            "stage_message": "Queued",
            "raw_transcript": raw_transcript.model_dump(mode="json") if raw_transcript else None,
            "edit_plan": edit_plan.model_dump(mode="json") if edit_plan else None,
        }
        res = self._db.table("ve_edit_jobs").insert(payload).execute()
        return EditJobRecord.model_validate(res.data[0])

    def get_job(self, job_id: str) -> Optional[EditJobRecord]:
        res = self._db.table("ve_edit_jobs").select("*").eq("id", job_id).limit(1).execute()
        return EditJobRecord.model_validate(res.data[0]) if res.data else None

    def update_job(
        self,
        job_id: str,
        *,
        status: Optional[JobStatus] = None,
        stage_message: Optional[str] = None,
        raw_transcript: Optional[AudioInfo] = None,
        edit_plan: Optional[EditPlan] = None,
        qa_report: Optional[QAReport] = None,
        output_dropbox_path: Optional[str] = None,
        contact_sheet_dropbox_path: Optional[str] = None,
        capcut_draft_dropbox_path: Optional[str] = None,
        error: Optional[str] = None,
    ) -> EditJobRecord:
        patch: Dict[str, object] = {"updated_at": _now_iso()}
        if status is not None:
            patch["status"] = status
            if status in ("completed", "failed"):
                patch["completed_at"] = _now_iso()
        if stage_message is not None:
            patch["stage_message"] = stage_message
        if raw_transcript is not None:
            patch["raw_transcript"] = raw_transcript.model_dump(mode="json")
        if edit_plan is not None:
            patch["edit_plan"] = edit_plan.model_dump(mode="json")
        if qa_report is not None:
            patch["qa_report"] = qa_report.model_dump(mode="json")
        if output_dropbox_path is not None:
            patch["output_dropbox_path"] = output_dropbox_path
        if contact_sheet_dropbox_path is not None:
            patch["contact_sheet_dropbox_path"] = contact_sheet_dropbox_path
        if capcut_draft_dropbox_path is not None:
            patch["capcut_draft_dropbox_path"] = capcut_draft_dropbox_path
        if error is not None:
            patch["error"] = error
        res = self._db.table("ve_edit_jobs").update(patch).eq("id", job_id).execute()
        return EditJobRecord.model_validate(res.data[0])


class InMemoryVideoEditorRepository:
    """In-memory repository for offline tests and local non-Supabase runs."""

    def __init__(self) -> None:
        self.styles: Dict[str, StyleRecord] = {}
        self.jobs: Dict[str, EditJobRecord] = {}

    def get_style_by_id(self, style_id: str) -> Optional[StyleRecord]:
        return self.styles.get(style_id)

    def get_style_by_name(self, name: str) -> Optional[StyleRecord]:
        return next((s for s in self.styles.values() if s.name == name), None)

    def get_style_by_hash(self, content_hash: str) -> Optional[StyleRecord]:
        matches = [s for s in self.styles.values() if s.content_hash == content_hash]
        return matches[-1] if matches else None

    def list_styles(self, limit: int = 50) -> List[StyleRecord]:
        return list(reversed(list(self.styles.values())))[:limit]

    def upsert_style(
        self,
        *,
        name: str,
        reference_dropbox_path: str,
        content_hash: str,
        style_spec: VideoStyleSpec,
        contact_sheet_dropbox_path: Optional[str] = None,
        reference_reel_shortcode: Optional[str] = None,
        source_dropbox_paths: Optional[List[str]] = None,
        audio_sfx_profile: Optional[Dict[str, object]] = None,
        guidelines_markdown: str = "",
    ) -> StyleRecord:
        existing = self.get_style_by_name(name)
        now = datetime.now(timezone.utc)
        rec = StyleRecord(
            id=existing.id if existing else str(uuid.uuid4()),
            name=name,
            reference_dropbox_path=reference_dropbox_path,
            reference_reel_shortcode=reference_reel_shortcode,
            content_hash=content_hash,
            style_spec=style_spec,
            contact_sheet_dropbox_path=contact_sheet_dropbox_path,
            source_dropbox_paths=source_dropbox_paths
            if source_dropbox_paths is not None
            else (style_spec.source_references or [reference_dropbox_path]),
            audio_sfx_profile=audio_sfx_profile
            if audio_sfx_profile is not None
            else style_spec.audio_sfx_profile.model_dump(mode="json"),
            guidelines_markdown=guidelines_markdown or style_spec.guidelines_markdown,
            created_at=existing.created_at if existing else now,
            updated_at=now,
        )
        self.styles[rec.id] = rec
        return rec

    def create_job(
        self,
        *,
        style_id: Optional[str],
        raw_dropbox_paths: List[str],
        broll_dropbox_paths: List[str],
        instructions: str,
        render_backend: Literal["remotion", "ffmpeg"],
        export_capcut_draft: bool = False,
        parent_job_id: Optional[str] = None,
        raw_transcript: Optional[AudioInfo] = None,
        edit_plan: Optional[EditPlan] = None,
    ) -> EditJobRecord:
        now = datetime.now(timezone.utc)
        rec = EditJobRecord(
            id=str(uuid.uuid4()),
            style_id=style_id,
            parent_job_id=parent_job_id,
            raw_dropbox_paths=list(raw_dropbox_paths),
            broll_dropbox_paths=list(broll_dropbox_paths),
            instructions=instructions,
            render_backend=render_backend,
            export_capcut_draft=export_capcut_draft,
            status="queued",
            stage_message="Queued",
            raw_transcript=raw_transcript,
            edit_plan=edit_plan,
            created_at=now,
            updated_at=now,
        )
        self.jobs[rec.id] = rec
        return rec

    def get_job(self, job_id: str) -> Optional[EditJobRecord]:
        return self.jobs.get(job_id)

    def update_job(
        self,
        job_id: str,
        *,
        status: Optional[JobStatus] = None,
        stage_message: Optional[str] = None,
        raw_transcript: Optional[AudioInfo] = None,
        edit_plan: Optional[EditPlan] = None,
        qa_report: Optional[QAReport] = None,
        output_dropbox_path: Optional[str] = None,
        contact_sheet_dropbox_path: Optional[str] = None,
        capcut_draft_dropbox_path: Optional[str] = None,
        error: Optional[str] = None,
    ) -> EditJobRecord:
        cur = self.jobs[job_id]
        updates: Dict[str, object] = {"updated_at": datetime.now(timezone.utc)}
        if status is not None:
            updates["status"] = status
            if status in ("completed", "failed"):
                updates["completed_at"] = datetime.now(timezone.utc)
        if stage_message is not None:
            updates["stage_message"] = stage_message
        if raw_transcript is not None:
            updates["raw_transcript"] = raw_transcript
        if edit_plan is not None:
            updates["edit_plan"] = edit_plan
        if qa_report is not None:
            updates["qa_report"] = qa_report
        if output_dropbox_path is not None:
            updates["output_dropbox_path"] = output_dropbox_path
        if contact_sheet_dropbox_path is not None:
            updates["contact_sheet_dropbox_path"] = contact_sheet_dropbox_path
        if capcut_draft_dropbox_path is not None:
            updates["capcut_draft_dropbox_path"] = capcut_draft_dropbox_path
        if error is not None:
            updates["error"] = error
        nxt = cur.model_copy(update=updates)
        self.jobs[job_id] = nxt
        return nxt
