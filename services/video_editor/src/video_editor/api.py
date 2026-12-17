"""FastAPI HTTP service + Streamable HTTP MCP mount for Muse, Claude, and webhooks."""

import hmac
import logging
from contextlib import asynccontextmanager
from typing import Callable, List, Literal, Optional

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .config import Settings, get_settings
from .mcp_server import create_mcp_server
from .pipeline import VideoEditorService, build_service
from .schemas import DropboxFileEntry, EditJobRecord, StyleRecord

logger = logging.getLogger(__name__)


class AnalyzeStyleRequest(BaseModel):
    reference_dropbox_path: str
    name: str
    reference_reel_shortcode: Optional[str] = None
    force: bool = False


class CreateEditRequest(BaseModel):
    raw_dropbox_paths: List[str] = Field(..., min_length=1)
    instructions: str = ""
    style_id: Optional[str] = None
    style_name: Optional[str] = None
    reference_dropbox_path: Optional[str] = None
    broll_dropbox_paths: List[str] = Field(default_factory=list)
    render_backend: Optional[Literal["remotion", "ffmpeg"]] = None
    export_capcut_draft: bool = False


class ReviseEditRequest(BaseModel):
    feedback: str = Field(..., min_length=1)
    render_backend: Optional[Literal["remotion", "ffmpeg"]] = None
    export_capcut_draft: Optional[bool] = None


def _verify_bearer(auth_header: Optional[str], expected_key: str) -> bool:
    if not expected_key:
        return True
    if not auth_header or not auth_header.startswith("Bearer "):
        return False
    token = auth_header[len("Bearer ") :].strip()
    return hmac.compare_digest(token, expected_key)


def create_app(
    service_factory: Callable[[], VideoEditorService] = build_service,
    settings: Optional[Settings] = None,
) -> FastAPI:
    """Create the FastAPI application with injected service factory for testability."""
    cfg = settings or get_settings()
    if not cfg.service_api_key:
        logger.warning("SERVICE_API_KEY is unset; HTTP & /mcp endpoints are unauthenticated")

    mcp_server = create_mcp_server(service_factory=service_factory)
    mcp_http_app = mcp_server.streamable_http_app(streamable_http_path="/")

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        async with mcp_server.session_manager.run():
            yield

    app = FastAPI(
        title="Cloud Video Editor Service",
        version="0.1.0",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def mcp_auth_middleware(request: Request, call_next):
        if request.url.path.startswith("/mcp") and not _verify_bearer(
            request.headers.get("authorization"), cfg.service_api_key
        ):
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={"detail": "Invalid or missing bearer token"},
            )
        return await call_next(request)

    def require_auth(request: Request) -> None:
        if not _verify_bearer(request.headers.get("authorization"), cfg.service_api_key):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing bearer token",
            )

    def _run_edit_bg(job_id: str, reference_dropbox_path: Optional[str]) -> None:
        svc = service_factory()
        svc.run_edit_job(job_id, reference_dropbox_path=reference_dropbox_path)

    def _run_revision_bg(job_id: str) -> None:
        svc = service_factory()
        svc.run_revision_job(job_id)

    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "dropbox_mode": cfg.dropbox_mode,
            "render_backend": cfg.render_backend,
        }

    @app.get(
        "/v1/files",
        response_model=List[DropboxFileEntry],
        dependencies=[Depends(require_auth)],
    )
    def list_files_endpoint(folder: Optional[str] = Query(None)):
        svc = service_factory()
        return svc.list_files(folder)

    @app.post(
        "/v1/styles/analyze",
        response_model=StyleRecord,
        dependencies=[Depends(require_auth)],
    )
    def analyze_style_endpoint(body: AnalyzeStyleRequest):
        svc = service_factory()
        try:
            return svc.analyze_style(
                reference_dropbox_path=body.reference_dropbox_path,
                name=body.name,
                reference_reel_shortcode=body.reference_reel_shortcode,
                force=body.force,
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get(
        "/v1/styles",
        response_model=List[StyleRecord],
        dependencies=[Depends(require_auth)],
    )
    def list_styles_endpoint(limit: int = Query(20, ge=1, le=100)):
        svc = service_factory()
        return svc.list_styles(limit=limit)

    @app.post(
        "/v1/edits",
        response_model=EditJobRecord,
        dependencies=[Depends(require_auth)],
    )
    def create_edit_endpoint(
        body: CreateEditRequest,
        background_tasks: BackgroundTasks,
        sync: bool = Query(False),
    ):
        svc = service_factory()
        try:
            job = svc.create_edit_job(
                raw_dropbox_paths=body.raw_dropbox_paths,
                style_id=body.style_id,
                style_name=body.style_name,
                reference_dropbox_path=body.reference_dropbox_path,
                instructions=body.instructions,
                broll_dropbox_paths=body.broll_dropbox_paths,
                render_backend=body.render_backend,
                export_capcut_draft=body.export_capcut_draft,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if sync:
            return svc.run_edit_job(job.id, reference_dropbox_path=body.reference_dropbox_path)

        background_tasks.add_task(_run_edit_bg, job.id, body.reference_dropbox_path)
        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content=job.model_dump(mode="json"),
        )

    @app.get(
        "/v1/edits/{job_id}",
        response_model=EditJobRecord,
        dependencies=[Depends(require_auth)],
    )
    def get_edit_endpoint(job_id: str):
        svc = service_factory()
        job = svc.get_job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"Edit job {job_id!r} not found")
        return job

    @app.post(
        "/v1/edits/{job_id}/revise",
        response_model=EditJobRecord,
        dependencies=[Depends(require_auth)],
    )
    def revise_edit_endpoint(
        job_id: str,
        body: ReviseEditRequest,
        background_tasks: BackgroundTasks,
        sync: bool = Query(False),
    ):
        svc = service_factory()
        try:
            rev = svc.create_revision_job(
                parent_job_id=job_id,
                feedback=body.feedback,
                render_backend=body.render_backend,
                export_capcut_draft=body.export_capcut_draft,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if sync:
            return svc.run_revision_job(rev.id)

        background_tasks.add_task(_run_revision_bg, rev.id)
        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content=rev.model_dump(mode="json"),
        )

    app.mount("/mcp", mcp_http_app)
    return app


app = create_app()
