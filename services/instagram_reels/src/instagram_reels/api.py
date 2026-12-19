"""FastAPI HTTP service + Streamable HTTP MCP mount for Muse, webhooks, and remote clients."""

import hmac
import logging
from contextlib import asynccontextmanager
from typing import Callable, List, Literal, Optional

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .config import Settings, get_settings
from .mcp_server import create_mcp_server
from .pipeline import ReelIngestionService, build_service
from .schemas import (
    IngestReelResult,
    JobRecord,
    ReelRecord,
    ReelVisualTagsRecord,
    ReferenceReelRecord,
)

logger = logging.getLogger(__name__)


class IngestReelRequest(BaseModel):
    url: str
    force: bool = False


class IngestCreatorRequest(BaseModel):
    handle: str
    top_n: int = Field(5, ge=1, le=50)
    scan_limit: int = Field(20, ge=1, le=100)
    force: bool = False


class NotionSyncRequest(BaseModel):
    database_id: Optional[str] = None
    mode: Literal["reels", "creators", "both"] = "reels"
    category: Optional[str] = None
    limit: int = Field(10, ge=1, le=100)
    top_n: int = Field(3, ge=1, le=20)
    scan_limit: int = Field(20, ge=1, le=100)
    force: bool = False


class TagReelRequest(BaseModel):
    visual_format: Optional[str] = None
    audio_format: Optional[str] = None
    editing_patterns: Optional[List[str]] = None
    caption_style: Optional[str] = None
    setting: Optional[str] = None
    primary_pillar: Optional[str] = None
    topic_tags: Optional[List[str]] = None
    topic_summary: Optional[str] = None
    reference_tier: Optional[str] = None
    user_notes: Optional[str] = None
    editing_notes: Optional[str] = None


def _verify_bearer(auth_header: Optional[str], expected_key: str) -> bool:
    if not expected_key:
        return True
    if not auth_header or not auth_header.startswith("Bearer "):
        return False
    token = auth_header[len("Bearer ") :].strip()
    return hmac.compare_digest(token, expected_key)


def create_app(
    service_factory: Callable[[], ReelIngestionService] = build_service,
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
        title="Instagram Reels Service",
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

    def _run_reel_job(job_id: str, url: str, force: bool) -> None:
        svc = service_factory()
        svc.repo.update_job(job_id, status="running")
        try:
            res = svc.ingest_reel(url=url, force=force)
            svc.repo.update_job(
                job_id,
                status="failed" if res.status == "failed" else "completed",
                result=res.model_dump(mode="json"),
                error=res.error,
            )
        except Exception as exc:  # noqa: BLE001
            svc.repo.update_job(job_id, status="failed", error=f"{type(exc).__name__}: {exc}")

    def _run_creator_job(
        job_id: str, handle: str, top_n: int, scan_limit: int, force: bool
    ) -> None:
        svc = service_factory()
        svc.repo.update_job(job_id, status="running")
        try:
            res = svc.ingest_creator(
                handle=handle, top_n=top_n, scan_limit=scan_limit, force=force
            )
            svc.repo.update_job(
                job_id,
                status="completed",
                result=res.model_dump(mode="json"),
            )
        except Exception as exc:  # noqa: BLE001
            svc.repo.update_job(job_id, status="failed", error=f"{type(exc).__name__}: {exc}")

    def _run_notion_job(job_id: str, body: NotionSyncRequest) -> None:
        svc = service_factory()
        svc.repo.update_job(job_id, status="running")
        try:
            res = svc.sync_from_notion(
                database_id=body.database_id,
                mode=body.mode,
                category=body.category,
                limit=body.limit,
                top_n=body.top_n,
                scan_limit=body.scan_limit,
                force=body.force,
            )
            svc.repo.update_job(
                job_id,
                status="completed",
                result=res.model_dump(mode="json"),
            )
        except Exception as exc:  # noqa: BLE001
            svc.repo.update_job(job_id, status="failed", error=f"{type(exc).__name__}: {exc}")

    @app.get("/health")
    def health():
        return {"status": "ok", "dropbox_mode": cfg.dropbox_mode}

    @app.post(
        "/v1/reels/ingest",
        dependencies=[Depends(require_auth)],
    )
    def ingest_reel_endpoint(
        body: IngestReelRequest,
        background_tasks: BackgroundTasks,
        async_mode: bool = Query(False, alias="async"),
    ):
        svc = service_factory()
        if async_mode:
            job = svc.repo.create_job("reel", body.url)
            background_tasks.add_task(_run_reel_job, job.id, body.url, body.force)
            return JSONResponse(
                status_code=status.HTTP_202_ACCEPTED,
                content=job.model_dump(mode="json"),
            )
        result: IngestReelResult = svc.ingest_reel(url=body.url, force=body.force)
        return result.model_dump(mode="json")

    @app.post(
        "/v1/creators/ingest",
        dependencies=[Depends(require_auth)],
    )
    def ingest_creator_endpoint(
        body: IngestCreatorRequest,
        background_tasks: BackgroundTasks,
        sync: bool = Query(False),
    ):
        svc = service_factory()
        if sync:
            result = svc.ingest_creator(
                handle=body.handle,
                top_n=body.top_n,
                scan_limit=body.scan_limit,
                force=body.force,
            )
            return result.model_dump(mode="json")

        job = svc.repo.create_job("creator", body.handle)
        background_tasks.add_task(
            _run_creator_job,
            job.id,
            body.handle,
            body.top_n,
            body.scan_limit,
            body.force,
        )
        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content=job.model_dump(mode="json"),
        )

    @app.get(
        "/v1/jobs/{job_id}",
        response_model=JobRecord,
        dependencies=[Depends(require_auth)],
    )
    def get_job_endpoint(job_id: str):
        svc = service_factory()
        job = svc.repo.get_job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"Job {job_id!r} not found")
        return job

    @app.post(
        "/v1/notion/sync",
        dependencies=[Depends(require_auth)],
    )
    def notion_sync_endpoint(
        body: NotionSyncRequest,
        background_tasks: BackgroundTasks,
        sync: bool = Query(False),
    ):
        svc = service_factory()
        if sync:
            res = svc.sync_from_notion(
                database_id=body.database_id,
                mode=body.mode,
                category=body.category,
                limit=body.limit,
                top_n=body.top_n,
                scan_limit=body.scan_limit,
                force=body.force,
            )
            return res.model_dump(mode="json")

        target = f"{body.mode}:{body.category or 'all'}"
        job = svc.repo.create_job("notion", target)
        background_tasks.add_task(_run_notion_job, job.id, body)
        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content=job.model_dump(mode="json"),
        )

    @app.get(
        "/v1/reels",
        response_model=List[ReelRecord],
        dependencies=[Depends(require_auth)],
    )
    def search_reels_endpoint(
        handle: Optional[str] = Query(None),
        q: Optional[str] = Query(None),
        min_outlier_ratio: Optional[float] = Query(None),
        limit: int = Query(20, ge=1, le=100),
    ):
        svc = service_factory()
        return svc.repo.search_reels(
            query=q,
            handle=handle,
            min_outlier_ratio=min_outlier_ratio,
            limit=limit,
        )

    @app.get(
        "/v1/references",
        response_model=List[ReferenceReelRecord],
        dependencies=[Depends(require_auth)],
    )
    def find_references_endpoint(
        visual_format: Optional[str] = Query(None),
        audio_format: Optional[str] = Query(None),
        editing_patterns: Optional[List[str]] = Query(None),
        caption_style: Optional[str] = Query(None),
        primary_pillar: Optional[str] = Query(None),
        topic: Optional[str] = Query(None),
        handle: Optional[str] = Query(None),
        min_outlier_ratio: Optional[float] = Query(None),
        max_avg_shot_seconds: Optional[float] = Query(None),
        reference_tier: Optional[str] = Query(None),
        limit: int = Query(20, ge=1, le=100),
    ):
        svc = service_factory()
        return svc.repo.find_references(
            visual_format=visual_format,
            audio_format=audio_format,
            editing_patterns=editing_patterns,
            caption_style=caption_style,
            primary_pillar=primary_pillar,
            topic=topic,
            handle=handle,
            min_outlier_ratio=min_outlier_ratio,
            max_avg_shot_seconds=max_avg_shot_seconds,
            reference_tier=reference_tier,
            limit=limit,
        )

    @app.patch(
        "/v1/reels/{shortcode}/tags",
        response_model=ReelVisualTagsRecord,
        dependencies=[Depends(require_auth)],
    )
    def tag_reel_endpoint(shortcode: str, body: TagReelRequest):
        svc = service_factory()
        try:
            return svc.repo.tag_reel(shortcode, **body.model_dump(exclude_none=True))
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    app.mount("/mcp", mcp_http_app)
    return app


app = create_app()
