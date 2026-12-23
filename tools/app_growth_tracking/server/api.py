"""FastAPI HTTP API + Streamable HTTP /mcp mount for Railway, Claude.ai, Claude Code, and Antigravity."""
import asyncio
from contextlib import asynccontextmanager
import hmac
import json
import logging
from typing import Any, Callable, Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .analyzer import analyze_app_growth, analyze_app_psychology
from .config import Settings, get_settings
from .mcp_server import (
    AuditReportInput,
    DetectedToolInput,
    GrowthInsightInput,
    _build_repo,
    create_mcp_server,
)
from .rpc_repository import GrowthRpcRepository
from .web_runner import inspect_web_page, parse_capture_jsonl, run_web_audit

logger = logging.getLogger(__name__)


class WebAuditRequest(BaseModel):
    app_slug: str = Field(..., min_length=1)
    app_name: str = Field(..., min_length=1)
    url: str = Field(..., min_length=8)
    extra_paths: List[str] = Field(default_factory=list)
    steps: List[str] = Field(default_factory=list)
    save_to_supabase: bool = True


class WebInspectRequest(BaseModel):
    url: str = Field(..., min_length=8)
    steps: List[str] = Field(default_factory=list)


class GrowthResearchRequest(BaseModel):
    app_slug: str = Field(..., min_length=1)
    app_name: str = Field(..., min_length=1)
    category: Optional[str] = None
    web_url: Optional[str] = None
    webapp_url: Optional[str] = None
    ios_bundle_id: Optional[str] = None
    android_package: Optional[str] = None
    notes: Optional[str] = None
    detected_tools: List[DetectedToolInput] = Field(default_factory=list)
    growth_insights: List[GrowthInsightInput] = Field(default_factory=list)
    report: Optional[AuditReportInput] = None


class GrowthAnalysisRequest(BaseModel):
    app_slug: str = Field(..., min_length=1)
    flow_ids: Optional[List[str]] = None
    extra_context: Optional[str] = None
    image_urls: Optional[List[str]] = None
    model: Optional[str] = None
    save_to_supabase: bool = True


class CaptureIngestRequest(BaseModel):
    app_slug: str = Field(..., min_length=1)
    app_name: Optional[str] = None
    surface: str = Field(..., pattern=r"^(web|webapp|android|ios)$")
    events_jsonl: str = Field(..., min_length=1)
    hosts_jsonl: Optional[str] = None
    app_version: Optional[str] = None
    auth_state: str = Field("logged_out", pattern=r"^(logged_out|logged_in|mixed)$")


def _verify_bearer(auth_header: Optional[str], expected_key: str) -> bool:
    if not expected_key:
        return True
    if not auth_header or not auth_header.startswith("Bearer "):
        return False
    token = auth_header[len("Bearer ") :].strip()
    return hmac.compare_digest(token, expected_key)


def _get_header(headers: List[tuple[bytes, bytes]], name: bytes) -> Optional[str]:
    target = name.lower()
    for k, v in headers:
        if k.lower() == target:
            return v.decode("latin-1")
    return None


async def _send_json_error(send: Callable[..., Any], status_code: int, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status_code,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("latin-1")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class MCPAuthMiddleware:
    """Pure ASGI auth middleware for /mcp and /mcp/<secret_token> (no SSE buffering)."""

    def __init__(self, app: Any, service_api_key: str = "", mcp_path_token: str = "") -> None:
        self.app = app
        self.service_api_key = service_api_key
        self.mcp_path_token = mcp_path_token

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http" or scope.get("method") == "OPTIONS":
            await self.app(scope, receive, send)
            return

        path: str = scope.get("path", "")
        if path != "/mcp" and not path.startswith("/mcp/"):
            await self.app(scope, receive, send)
            return

        if self.mcp_path_token and path.startswith("/mcp/"):
            suffix = path[len("/mcp/") :].rstrip("/")
            if suffix and hmac.compare_digest(suffix, self.mcp_path_token):
                rewritten = {**scope, "path": "/mcp", "raw_path": b"/mcp"}
                await self.app(rewritten, receive, send)
                return
            await _send_json_error(send, status.HTTP_401_UNAUTHORIZED, "Invalid or missing bearer token")
            return

        if path.rstrip("/") == "/mcp":
            auth_header = _get_header(scope.get("headers", []), b"authorization")
            if not _verify_bearer(auth_header, self.service_api_key):
                await _send_json_error(send, status.HTTP_401_UNAUTHORIZED, "Invalid or missing bearer token")
                return
            if path != "/mcp":
                scope = {**scope, "path": "/mcp", "raw_path": b"/mcp"}
            await self.app(scope, receive, send)
            return

        await _send_json_error(send, status.HTTP_401_UNAUTHORIZED, "Invalid or missing bearer token")


def create_app(
    repo_factory: Callable[[], GrowthRpcRepository] = _build_repo,
    web_auditor: Callable[..., Dict[str, Any]] = run_web_audit,
    web_inspector: Callable[..., Dict[str, Any]] = inspect_web_page,
    growth_analyzer: Callable[..., Dict[str, Any]] = analyze_app_growth,
    psychology_analyzer: Callable[..., Dict[str, Any]] = analyze_app_psychology,
    settings: Optional[Settings] = None,
) -> FastAPI:
    """Create the FastAPI application with injected repo/auditor/inspector/analyzer factories."""
    cfg = settings or get_settings()
    if not cfg.service_api_key and not cfg.mcp_path_token:
        logger.warning(
            "SERVICE_API_KEY and MCP_PATH_TOKEN are unset; HTTP & /mcp endpoints are unauthenticated"
        )

    mcp_server = create_mcp_server(
        repo_factory=repo_factory,
        web_auditor=web_auditor,
        web_inspector=web_inspector,
        growth_analyzer=growth_analyzer,
        psychology_analyzer=psychology_analyzer,
    )
    mcp_http_app = mcp_server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        host="0.0.0.0",
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        async with mcp_server.session_manager.run():
            yield

    app = FastAPI(
        title="App Growth Tracking Service",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        MCPAuthMiddleware,
        service_api_key=cfg.service_api_key,
        mcp_path_token=cfg.mcp_path_token,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["Mcp-Session-Id"],
    )

    def require_auth(request: Request) -> None:
        if not _verify_bearer(request.headers.get("authorization"), cfg.service_api_key):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing bearer token",
            )

    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "service": "app-growth-tracking",
            "auth_enabled": bool(cfg.service_api_key or cfg.mcp_path_token),
        }

    @app.get("/v1/apps", dependencies=[Depends(require_auth)])
    def list_apps_endpoint():
        return repo_factory().list_apps()

    @app.get("/v1/apps/{app_slug}", dependencies=[Depends(require_auth)])
    def get_app_audit_endpoint(app_slug: str):
        bundle = repo_factory().get_app_audit(app_slug)
        if not bundle:
            raise HTTPException(status_code=404, detail=f"App {app_slug!r} not found")
        return bundle

    @app.get("/v1/psychology", dependencies=[Depends(require_auth)])
    def psychology_endpoint(
        query: Optional[str] = Query(None),
        category: Optional[str] = Query(None),
        limit: int = Query(20, ge=1, le=106),
    ):
        return repo_factory().search_psychology(query=query, category=category, limit=limit)

    @app.get("/v1/patterns", dependencies=[Depends(require_auth)])
    def patterns_endpoint(
        query: Optional[str] = Query(None),
        app_slug: Optional[str] = Query(None),
        tool: Optional[str] = Query(None),
        psychology: Optional[str] = Query(None),
        strategy_type: Optional[str] = Query(None),
        event_name: Optional[str] = Query(None),
        surface: Optional[str] = Query(None),
        limit: int = Query(25, ge=1, le=100),
    ):
        return repo_factory().query_patterns(
            query=query,
            app_slug=app_slug,
            tool=tool,
            psychology=psychology,
            strategy_type=strategy_type,
            event_name=event_name,
            surface=surface,
            limit=limit,
        )

    @app.post("/v1/inspect/web", dependencies=[Depends(require_auth)])
    async def web_inspect_endpoint(body: WebInspectRequest):
        return await asyncio.to_thread(
            web_inspector,
            url=body.url,
            steps=body.steps,
            timeout_ms=cfg.playwright_timeout_ms,
        )

    @app.post("/v1/research", dependencies=[Depends(require_auth)])
    def save_research_endpoint(body: GrowthResearchRequest):
        app_payload: Dict[str, Any] = {"slug": body.app_slug, "name": body.app_name}
        for key in ("category", "web_url", "webapp_url", "ios_bundle_id", "android_package", "notes"):
            val = getattr(body, key)
            if val is not None:
                app_payload[key] = val
        payload: Dict[str, Any] = {
            "app": app_payload,
            "detected_tools": [t.model_dump(exclude_none=True) for t in body.detected_tools],
            "growth_insights": [g.model_dump(exclude_none=True) for g in body.growth_insights],
            "audit_reports": [body.report.model_dump(exclude_none=True)] if body.report else [],
        }
        return repo_factory().save_audit_bundle(payload)

    @app.post("/v1/audit/web", dependencies=[Depends(require_auth)])
    async def web_audit_endpoint(body: WebAuditRequest):
        result = await asyncio.to_thread(
            web_auditor,
            url=body.url,
            extra_paths=body.extra_paths,
            steps=body.steps,
            timeout_ms=cfg.playwright_timeout_ms,
        )
        saved = None
        if body.save_to_supabase:
            payload = {
                "app": {"slug": body.app_slug, "name": body.app_name, "web_url": body.url},
                "audit_run": result["audit_run"],
                "detected_tools": result["detected_tools"],
                "tracked_events": result["tracked_events"],
            }
            saved = await asyncio.to_thread(repo_factory().save_audit_bundle, payload)
        return {
            "saved": saved,
            "summary": result["audit_run"]["summary_markdown"],
            "globals": result.get("globals", []),
            "detected_tools": result["detected_tools"],
            "tracked_events_count": len(result["tracked_events"]),
            "unknown_hosts": result.get("unknown_hosts", []),
            "storage_audit": result["audit_run"].get("storage_audit", {}),
        }

    @app.post("/v1/analyze/growth", dependencies=[Depends(require_auth)])
    async def analyze_growth_endpoint(body: GrowthAnalysisRequest):
        try:
            return await asyncio.to_thread(
                growth_analyzer,
                repo_factory(),
                body.app_slug,
                settings=cfg,
                model=body.model,
                flow_ids=body.flow_ids,
                extra_context=body.extra_context,
                image_urls=body.image_urls,
                save_to_supabase=body.save_to_supabase,
            )
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/v1/analyze/psychology", dependencies=[Depends(require_auth)])
    async def analyze_psychology_endpoint(body: GrowthAnalysisRequest):
        try:
            return await asyncio.to_thread(
                psychology_analyzer,
                repo_factory(),
                body.app_slug,
                settings=cfg,
                model=body.model,
                flow_ids=body.flow_ids,
                extra_context=body.extra_context,
                image_urls=body.image_urls,
                save_to_supabase=body.save_to_supabase,
            )
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/v1/ingest/capture", dependencies=[Depends(require_auth)])
    def ingest_capture_endpoint(body: CaptureIngestRequest):
        parsed = parse_capture_jsonl(
            events_jsonl=body.events_jsonl,
            hosts_jsonl=body.hosts_jsonl,
            surface=body.surface,
            auth_state=body.auth_state,
            app_version=body.app_version,
        )
        payload = {
            "app": {"slug": body.app_slug, "name": body.app_name or body.app_slug},
            **parsed,
        }
        return repo_factory().save_audit_bundle(payload)

    app.mount("/", mcp_http_app)
    return app


app = create_app()
