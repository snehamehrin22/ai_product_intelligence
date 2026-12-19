"""End-to-end video editing orchestration service."""

import hashlib
import logging
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Literal, Optional, Sequence, Tuple

from . import assets as assets_mod
from . import capcut_draft, media
from .analyzer import OpenAIStyleVisionClient, StyleAnalyzer, render_style_markdown
from .assets import (
    HiggsfieldAssetGenerator,
    ImageGenerator,
    OpenAIImageGenerator,
    VideoGenerator,
)
from .config import Settings, get_settings
from .planner import EditPlanner, OpenAIEditPlanner
from .qa import OpenAIVisualQAClient, VisualQAClient
from .renderer_base import RenderBackend
from .renderer_ffmpeg import FFmpegRenderBackend
from .renderer_remotion import RemotionRenderBackend
from .repository import (
    InMemoryVideoEditorRepository,
    SupabaseVideoEditorRepository,
    VideoEditorRepository,
)
from .schemas import (
    AudioInfo,
    DropboxFileEntry,
    EditJobRecord,
    EditPlan,
    QAReport,
    RenderResult,
    StyleRecord,
    VideoStyleSpec,
)
from .storage import DropboxAPIClient, DropboxClient, LocalDropboxClient
from .transcribe import OpenAIWhisperTranscriber, Transcriber

logger = logging.getLogger(__name__)


def _slugify(value: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    return s[:40] or "reel"


class VideoEditorService:
    """Coordinates reference analysis, edit planning, asset generation, rendering, and QA."""

    def __init__(
        self,
        *,
        dropbox: DropboxClient,
        repo: VideoEditorRepository,
        analyzer: StyleAnalyzer,
        transcriber: Transcriber,
        planner: EditPlanner,
        image_gen: ImageGenerator,
        qa_client: VisualQAClient,
        renderers: Dict[str, RenderBackend],
        settings: Settings,
        video_gen: Optional[VideoGenerator] = None,
    ) -> None:
        self.dropbox = dropbox
        self.repo = repo
        self.analyzer = analyzer
        self.transcriber = transcriber
        self.planner = planner
        self.image_gen = image_gen
        self.video_gen = video_gen
        self.qa_client = qa_client
        self.renderers = renderers
        self.settings = settings

    def list_files(self, folder_rel_path: Optional[str] = None) -> List[DropboxFileEntry]:
        target = folder_rel_path or self.settings.default_raw_folder
        return self.dropbox.list_files(target)

    def list_styles(self, limit: int = 50) -> List[StyleRecord]:
        return self.repo.list_styles(limit=limit)

    def get_job(self, job_id: str) -> Optional[EditJobRecord]:
        return self.repo.get_job(job_id)

    def analyze_style(
        self,
        *,
        reference_dropbox_path: str,
        name: str,
        reference_reel_shortcode: Optional[str] = None,
        force: bool = False,
    ) -> StyleRecord:
        if not self.dropbox.exists(reference_dropbox_path):
            raise FileNotFoundError(f"Reference video not found in Dropbox: {reference_dropbox_path}")

        content_hash = self.dropbox.file_hash(reference_dropbox_path)
        if not force:
            cached = self.repo.get_style_by_hash(content_hash)
            if cached is not None:
                if cached.name == name:
                    return cached
                return self.repo.upsert_style(
                    name=name,
                    reference_dropbox_path=reference_dropbox_path,
                    content_hash=content_hash,
                    style_spec=cached.style_spec,
                    contact_sheet_dropbox_path=cached.contact_sheet_dropbox_path,
                    reference_reel_shortcode=reference_reel_shortcode or cached.reference_reel_shortcode,
                )

        job_work = self.settings.work_dir / "style_analysis" / _slugify(name)
        if job_work.exists():
            shutil.rmtree(job_work, ignore_errors=True)
        job_work.mkdir(parents=True, exist_ok=True)

        local_ref = self.dropbox.download_to(
            reference_dropbox_path, job_work / Path(reference_dropbox_path).name
        )
        spec, contact_sheet_path = self.analyzer.analyze(local_ref, reference_dropbox_path, job_work)
        sheet_rel = f"{self.settings.default_reference_folder}/_sheets/{_slugify(name)}.jpg"
        sheet_dropbox_path = self.dropbox.upload_file(contact_sheet_path, sheet_rel)

        return self.repo.upsert_style(
            name=name,
            reference_dropbox_path=reference_dropbox_path,
            content_hash=content_hash,
            style_spec=spec,
            contact_sheet_dropbox_path=sheet_dropbox_path,
            reference_reel_shortcode=reference_reel_shortcode,
        )

    def analyze_local_references(
        self,
        *,
        local_videos: Sequence[Tuple[Path, str]],
        name: str,
        export_markdown_path: Optional[Path] = None,
        upload_sheet: bool = False,
        max_shots_per_video: int = 12,
    ) -> StyleRecord:
        if not local_videos:
            raise ValueError("local_videos cannot be empty")
        job_work = self.settings.work_dir / "style_analysis" / _slugify(name)
        if job_work.exists():
            shutil.rmtree(job_work, ignore_errors=True)
        job_work.mkdir(parents=True, exist_ok=True)

        spec, combined_sheet = self.analyzer.analyze_multiple(
            local_videos,
            job_work,
            max_shots_per_video=max_shots_per_video,
        )
        markdown = render_style_markdown(name, spec)
        spec = spec.model_copy(update={"guidelines_markdown": markdown})

        if export_markdown_path is not None:
            export_markdown_path.parent.mkdir(parents=True, exist_ok=True)
            export_markdown_path.write_text(markdown, encoding="utf-8")

        hasher = hashlib.sha256()
        for path, label in local_videos:
            stat_size = path.stat().st_size if path.exists() else 0
            hasher.update(f"{label}:{stat_size}|".encode("utf-8"))
        content_hash = hasher.hexdigest()

        sheet_dropbox_path: Optional[str] = None
        if upload_sheet and combined_sheet.exists():
            sheet_rel = f"{self.settings.default_reference_folder}/_sheets/{_slugify(name)}.jpg"
            sheet_dropbox_path = self.dropbox.upload_file(combined_sheet, sheet_rel)

        labels = [label for _, label in local_videos]
        return self.repo.upsert_style(
            name=name,
            reference_dropbox_path=labels[0],
            content_hash=content_hash,
            style_spec=spec,
            contact_sheet_dropbox_path=sheet_dropbox_path,
            source_dropbox_paths=labels,
            audio_sfx_profile=spec.audio_sfx_profile.model_dump(mode="json"),
            guidelines_markdown=markdown,
        )

    def analyze_style_folder(
        self,
        *,
        folder_dropbox_path: str,
        name: str,
        export_markdown_path: Optional[Path] = None,
        max_shots_per_video: int = 12,
    ) -> StyleRecord:
        entries = self.dropbox.list_files(folder_dropbox_path)
        video_exts = {".mp4", ".mov", ".m4v"}
        vid_entries = [
            e for e in entries if not e.is_dir and Path(e.name).suffix.lower() in video_exts
        ]
        if not vid_entries:
            raise FileNotFoundError(
                f"No video files (.mp4/.mov/.m4v) found in Dropbox folder: {folder_dropbox_path}"
            )
        dl_dir = self.settings.work_dir / "ref_folder_dl" / _slugify(name)
        dl_dir.mkdir(parents=True, exist_ok=True)
        local_videos: List[Tuple[Path, str]] = []
        for entry in vid_entries:
            local = self.dropbox.download_to(entry.path, dl_dir / entry.name)
            local_videos.append((local, entry.path))
        return self.analyze_local_references(
            local_videos=local_videos,
            name=name,
            export_markdown_path=export_markdown_path,
            upload_sheet=True,
            max_shots_per_video=max_shots_per_video,
        )

    def get_style_guidelines(self, name: str) -> str:
        rec = self.repo.get_style_by_name(name)
        if rec is None:
            raise ValueError(f"Style {name!r} not found")
        if rec.guidelines_markdown:
            return rec.guidelines_markdown
        return render_style_markdown(rec.name, rec.style_spec)

    def _resolve_style(
        self,
        *,
        style_id: Optional[str] = None,
        style_name: Optional[str] = None,
        reference_dropbox_path: Optional[str] = None,
    ) -> Optional[StyleRecord]:
        if style_id:
            rec = self.repo.get_style_by_id(style_id)
            if rec is None:
                raise ValueError(f"Style id {style_id!r} not found")
            return rec
        if style_name:
            rec = self.repo.get_style_by_name(style_name)
            if rec is None:
                raise ValueError(f"Style name {style_name!r} not found")
            return rec
        if reference_dropbox_path:
            return None
        styles = self.repo.list_styles(limit=1)
        if styles:
            return styles[0]
        raise ValueError("Provide style_id, style_name, or reference_dropbox_path")

    def create_edit_job(
        self,
        *,
        raw_dropbox_paths: Sequence[str],
        style_id: Optional[str] = None,
        style_name: Optional[str] = None,
        reference_dropbox_path: Optional[str] = None,
        instructions: str = "",
        broll_dropbox_paths: Sequence[str] = (),
        render_backend: Optional[Literal["remotion", "ffmpeg"]] = None,
        export_capcut_draft: bool = False,
    ) -> EditJobRecord:
        if not raw_dropbox_paths:
            raise ValueError("raw_dropbox_paths cannot be empty")
        backend = render_backend or self.settings.render_backend
        if backend not in self.renderers:
            raise ValueError(f"Unknown render_backend {backend!r}")

        style_rec = self._resolve_style(
            style_id=style_id,
            style_name=style_name,
            reference_dropbox_path=reference_dropbox_path,
        )
        return self.repo.create_job(
            style_id=style_rec.id if style_rec else None,
            raw_dropbox_paths=list(raw_dropbox_paths),
            broll_dropbox_paths=list(broll_dropbox_paths),
            instructions=instructions,
            render_backend=backend,
            export_capcut_draft=export_capcut_draft,
        )

    def _get_renderer(self, backend_name: str) -> RenderBackend:
        if backend_name not in self.renderers:
            raise ValueError(f"Unsupported render backend: {backend_name!r}")
        return self.renderers[backend_name]

    def _render_qa_and_upload(
        self,
        *,
        job: EditJobRecord,
        plan: EditPlan,
        style_spec: VideoStyleSpec,
        source_videos: List[Path],
        work_dir: Path,
        export_slug: str,
    ) -> EditJobRecord:
        self.repo.update_job(
            job.id,
            status="generating_assets",
            stage_message="Preparing cutaway card images and B-roll assets",
            edit_plan=plan,
        )
        assets_dir = work_dir / "assets"
        plan, asset_files = assets_mod.prepare_card_assets(
            plan=plan,
            assets_dir=assets_dir,
            dropbox=self.dropbox,
            image_gen=self.image_gen,
            video_gen=self.video_gen,
        )

        renderer = self._get_renderer(job.render_backend)
        output_mp4 = work_dir / "final.mp4"

        self.repo.update_job(
            job.id,
            status="rendering",
            stage_message=f"Rendering 1080x1920 reel via {job.render_backend}",
            edit_plan=plan,
        )
        render_res: RenderResult = renderer.render(
            plan=plan,
            source_videos=source_videos,
            asset_files=asset_files,
            work_dir=work_dir / "render_pass_1",
            output_mp4=output_mp4,
        )

        self.repo.update_job(
            job.id,
            status="qa",
            stage_message="Inspecting rendered contact sheet for legibility & safe margins",
        )
        qa_report: QAReport = self.qa_client.review(Path(render_res.contact_sheet_jpg), plan)

        has_high_issue = any(issue.severity == "high" for issue in qa_report.issues)
        if not qa_report.passed and has_high_issue:
            qa_feedback = "; ".join(
                f"[{i.area}] {i.description} ({i.suggested_fix})" for i in qa_report.issues
            )
            self.repo.update_job(
                job.id,
                stage_message=f"Auto-revising layout from QA feedback: {qa_feedback[:140]}",
                qa_report=qa_report,
            )
            plan = self.planner.revise_plan(plan, style_spec, qa_feedback)
            plan, asset_files = assets_mod.prepare_card_assets(
                plan=plan,
                assets_dir=assets_dir,
                dropbox=self.dropbox,
                image_gen=self.image_gen,
                video_gen=self.video_gen,
            )
            render_res = renderer.render(
                plan=plan,
                source_videos=source_videos,
                asset_files=asset_files,
                work_dir=work_dir / "render_pass_2",
                output_mp4=output_mp4,
            )
            qa_report = self.qa_client.review(Path(render_res.contact_sheet_jpg), plan)

        date_prefix = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        export_folder = f"{self.settings.default_exports_folder}/{date_prefix}_{export_slug}_{job.id[:8]}"

        mp4_dropbox = self.dropbox.upload_file(Path(render_res.output_mp4), f"{export_folder}/final.mp4")
        sheet_dropbox = self.dropbox.upload_file(
            Path(render_res.contact_sheet_jpg), f"{export_folder}/contact_sheet.jpg"
        )
        self.dropbox.upload_bytes(
            f"{export_folder}/edit_plan.json",
            plan.model_dump_json(indent=2).encode("utf-8"),
        )
        for filename, asset_path in asset_files.items():
            if asset_path.exists():
                self.dropbox.upload_file(asset_path, f"{export_folder}/assets/{filename}")

        capcut_dropbox: Optional[str] = None
        if job.export_capcut_draft:
            draft_zip = capcut_draft.export_capcut_draft(
                plan=plan,
                source_videos=source_videos,
                asset_files=asset_files,
                out_zip=work_dir / "capcut_draft.zip",
            )
            capcut_dropbox = self.dropbox.upload_file(draft_zip, f"{export_folder}/capcut_draft.zip")

        return self.repo.update_job(
            job.id,
            status="completed",
            stage_message="Completed",
            edit_plan=plan,
            qa_report=qa_report,
            output_dropbox_path=mp4_dropbox,
            contact_sheet_dropbox_path=sheet_dropbox,
            capcut_draft_dropbox_path=capcut_dropbox,
        )

    def run_edit_job(
        self,
        job_id: str,
        *,
        reference_dropbox_path: Optional[str] = None,
    ) -> EditJobRecord:
        job = self.repo.get_job(job_id)
        if job is None:
            raise ValueError(f"Job {job_id!r} not found")

        work_dir = self.settings.work_dir / "jobs" / job.id
        if work_dir.exists():
            shutil.rmtree(work_dir, ignore_errors=True)
        work_dir.mkdir(parents=True, exist_ok=True)

        try:
            self.repo.update_job(
                job.id,
                status="analyzing",
                stage_message="Analyzing reference style & downloading raw clips",
            )
            if job.style_id:
                style_rec = self.repo.get_style_by_id(job.style_id)
                if style_rec is None:
                    raise ValueError(f"Style {job.style_id!r} not found")
            elif reference_dropbox_path:
                style_name = _slugify(Path(reference_dropbox_path).stem)
                style_rec = self.analyze_style(
                    reference_dropbox_path=reference_dropbox_path,
                    name=style_name,
                )
            else:
                raise ValueError("Job has no style_id and no reference_dropbox_path")

            source_videos: List[Path] = []
            raw_durations: List[float] = []
            for idx, rel in enumerate(job.raw_dropbox_paths):
                local = self.dropbox.download_to(rel, work_dir / "raw" / f"{idx:02d}_{Path(rel).name}")
                source_videos.append(local)
                raw_durations.append(float(media.probe_video(local)["duration"]))

            audio_info: AudioInfo = self.transcriber.transcribe(source_videos[0], work_dir)
            self.repo.update_job(
                job.id,
                status="planning",
                stage_message="Generating EditPlan from reference style & transcript",
                raw_transcript=audio_info,
            )

            plan = self.planner.plan_edit(
                style_spec=style_rec.style_spec,
                raw_durations_s=raw_durations,
                audio_info=audio_info,
                instructions=job.instructions,
                broll_dropbox_paths=job.broll_dropbox_paths,
            )
            slug = _slugify(plan.title or Path(job.raw_dropbox_paths[0]).stem)
            return self._render_qa_and_upload(
                job=job,
                plan=plan,
                style_spec=style_rec.style_spec,
                source_videos=source_videos,
                work_dir=work_dir,
                export_slug=slug,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Edit job %s failed", job.id)
            return self.repo.update_job(
                job.id,
                status="failed",
                stage_message="Failed",
                error=f"{type(exc).__name__}: {exc}",
            )

    def create_revision_job(
        self,
        *,
        parent_job_id: str,
        feedback: str,
        render_backend: Optional[Literal["remotion", "ffmpeg"]] = None,
        export_capcut_draft: Optional[bool] = None,
    ) -> EditJobRecord:
        parent = self.repo.get_job(parent_job_id)
        if parent is None:
            raise ValueError(f"Parent job {parent_job_id!r} not found")
        if parent.edit_plan is None:
            raise ValueError(f"Parent job {parent_job_id!r} has no edit_plan to revise")

        return self.repo.create_job(
            style_id=parent.style_id,
            parent_job_id=parent.id,
            raw_dropbox_paths=parent.raw_dropbox_paths,
            broll_dropbox_paths=parent.broll_dropbox_paths,
            instructions=feedback,
            render_backend=render_backend or parent.render_backend,
            export_capcut_draft=(
                parent.export_capcut_draft
                if export_capcut_draft is None
                else export_capcut_draft
            ),
            raw_transcript=parent.raw_transcript,
            edit_plan=parent.edit_plan,
        )

    def run_revision_job(self, job_id: str) -> EditJobRecord:
        job = self.repo.get_job(job_id)
        if job is None:
            raise ValueError(f"Job {job_id!r} not found")
        if job.edit_plan is None:
            raise ValueError(f"Revision job {job_id!r} is missing base edit_plan")

        work_dir = self.settings.work_dir / "jobs" / job.id
        if work_dir.exists():
            shutil.rmtree(work_dir, ignore_errors=True)
        work_dir.mkdir(parents=True, exist_ok=True)

        try:
            self.repo.update_job(
                job.id,
                status="planning",
                stage_message="Revising EditPlan from feedback (reusing cached transcript)",
            )
            style_rec = self.repo.get_style_by_id(job.style_id) if job.style_id else None
            style_spec = style_rec.style_spec if style_rec else VideoStyleSpec(
                source="revision",
                duration_s=job.edit_plan.total_duration_s,
                resolution="1080x1920",
                fps=30.0,
                pacing=media.summarize_pacing([], 1.0),
            )

            source_videos: List[Path] = []
            for idx, rel in enumerate(job.raw_dropbox_paths):
                local = self.dropbox.download_to(rel, work_dir / "raw" / f"{idx:02d}_{Path(rel).name}")
                source_videos.append(local)

            revised_plan = self.planner.revise_plan(job.edit_plan, style_spec, job.instructions)
            slug = _slugify(f"{revised_plan.title}-rev")
            return self._render_qa_and_upload(
                job=job,
                plan=revised_plan,
                style_spec=style_spec,
                source_videos=source_videos,
                work_dir=work_dir,
                export_slug=slug,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Revision job %s failed", job.id)
            return self.repo.update_job(
                job.id,
                status="failed",
                stage_message="Failed",
                error=f"{type(exc).__name__}: {exc}",
            )


def build_service(settings: Optional[Settings] = None) -> VideoEditorService:
    """Construct the concrete VideoEditorService from environment settings."""
    cfg = settings or get_settings()

    if cfg.dropbox_mode == "api":
        dropbox: DropboxClient = DropboxAPIClient(
            app_key=cfg.dropbox_app_key,
            app_secret=cfg.dropbox_app_secret,
            refresh_token=cfg.dropbox_refresh_token,
            root_path=cfg.dropbox_root_path,
        )
    else:
        dropbox = LocalDropboxClient(
            local_root=cfg.dropbox_local_root,
            logical_root="Sneha Mehrin",
        )

    if cfg.supabase_url and cfg.supabase_service_role_key:
        repo: VideoEditorRepository = SupabaseVideoEditorRepository(
            url=cfg.supabase_url,
            service_role_key=cfg.supabase_service_role_key,
        )
    else:
        logger.warning("SUPABASE_URL unset; falling back to InMemoryVideoEditorRepository")
        repo = InMemoryVideoEditorRepository()

    transcriber = OpenAIWhisperTranscriber(api_key=cfg.openai_api_key, model=cfg.whisper_model)
    vision_client = OpenAIStyleVisionClient(api_key=cfg.openai_api_key, model=cfg.vision_model)
    analyzer = StyleAnalyzer(vision_client=vision_client, transcriber=transcriber)
    planner = OpenAIEditPlanner(api_key=cfg.openai_api_key, model=cfg.planner_model)
    hf_gen = HiggsfieldAssetGenerator(
        hf_key=cfg.hf_key,
        api_key_id=cfg.hf_api_key_id,
        api_key_secret=cfg.hf_api_key_secret,
        base_url=cfg.hf_api_base_url,
        image_model=cfg.hf_image_model,
        video_model=cfg.hf_video_model,
    )
    has_hf = bool(cfg.hf_key.strip() or (cfg.hf_api_key_id.strip() and cfg.hf_api_key_secret.strip()))
    if cfg.asset_provider == "higgsfield" and has_hf:
        image_gen: ImageGenerator = hf_gen
    else:
        image_gen = OpenAIImageGenerator(api_key=cfg.openai_api_key, model=cfg.image_model)

    qa_client = OpenAIVisualQAClient(api_key=cfg.openai_api_key, model=cfg.vision_model)

    renderers: Dict[str, RenderBackend] = {
        "ffmpeg": FFmpegRenderBackend(),
        "remotion": RemotionRenderBackend(remotion_dir=cfg.remotion_dir),
    }

    return VideoEditorService(
        dropbox=dropbox,
        repo=repo,
        analyzer=analyzer,
        transcriber=transcriber,
        planner=planner,
        image_gen=image_gen,
        video_gen=hf_gen,
        qa_client=qa_client,
        renderers=renderers,
        settings=cfg,
    )
