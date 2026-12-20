"""FastAPI HTTP service + Streamable HTTP /mcp mount for Claude.ai, Claude Code, Antigravity, and Muse."""

from contextlib import asynccontextmanager
import hmac
import json
import logging
from typing import Any, Callable, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .config import Settings, get_settings
from .llm import EmbeddingClient
from .mcp_server import _build_embedder, _build_repo, create_mcp_server
from .rag import render_rag_bundle_markdown, retrieve_script_rag
from .repository import ScriptIntelRepository
from .voice import build_voice_prompt_block

logger = logging.getLogger(__name__)


class RAGQueryRequest(BaseModel):
    draft_or_idea: str = Field(..., min_length=1)
    pillar: Optional[str] = None
    tone_mode: Optional[str] = None
    delivery_style: Optional[str] = None
    top_k: int = Field(4, ge=1, le=20)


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

    def __init__(
        self,
        app: Any,
        service_api_key: str = "",
        mcp_path_token: str = "",
    ) -> None:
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

        # Secret URL suffix path: /mcp/<MCP_PATH_TOKEN> (for Claude.ai custom connectors)
        if self.mcp_path_token and path.startswith("/mcp/"):
            suffix = path[len("/mcp/") :].rstrip("/")
            if suffix and hmac.compare_digest(suffix, self.mcp_path_token):
                rewritten = {**scope, "path": "/mcp", "raw_path": b"/mcp"}
                await self.app(rewritten, receive, send)
                return
            await _send_json_error(send, status.HTTP_401_UNAUTHORIZED, "Invalid or missing bearer token")
            return

        # Standard /mcp (or /mcp/) authenticated via Bearer token
        if path.rstrip("/") == "/mcp":
            auth_header = _get_header(scope.get("headers", []), b"authorization")
            if not _verify_bearer(auth_header, self.service_api_key):
                await _send_json_error(send, status.HTTP_401_UNAUTHORIZED, "Invalid or missing bearer token")
                return
            if path != "/mcp":
                scope = {**scope, "path": "/mcp", "raw_path": b"/mcp"}
            await self.app(scope, receive, send)
            return

        # Any unrecognized suffix under /mcp/...
        await _send_json_error(send, status.HTTP_401_UNAUTHORIZED, "Invalid or missing bearer token")


def create_app(
    repo_factory: Callable[[], ScriptIntelRepository] = _build_repo,
    embedder_factory: Callable[[], EmbeddingClient] = _build_embedder,
    settings: Optional[Settings] = None,
) -> FastAPI:
    """Create the FastAPI application with injected repo/embedder factories for testability."""
    cfg = settings or get_settings()
    if not cfg.service_api_key and not cfg.mcp_path_token:
        logger.warning(
            "SERVICE_API_KEY and MCP_PATH_TOKEN are unset; HTTP & /mcp endpoints are unauthenticated"
        )

    mcp_server = create_mcp_server(
        repo_factory=repo_factory,
        embedder_factory=embedder_factory,
    )
    # host="0.0.0.0" disables localhost-only DNS rebinding rejection on Railway/Cloud Run.
    # stateless_http=True avoids 404 Session not found across container restarts/scaling.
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
        title="Script Intelligence Service",
        version="0.1.0",
        lifespan=lifespan,
    )

    # Added first = inner middleware; CORSMiddleware added second = outer middleware.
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
            "service": "script-intelligence",
            "auth_enabled": bool(cfg.service_api_key or cfg.mcp_path_token),
        }

    @app.post(
        "/v1/rag/query",
        dependencies=[Depends(require_auth)],
    )
    def rag_query_endpoint(body: RAGQueryRequest):
        repo = repo_factory()
        embedder = embedder_factory()
        bundle = retrieve_script_rag(
            query_text=body.draft_or_idea,
            repo=repo,
            embedding_client=embedder,
            pillar=body.pillar,
            tone_mode=body.tone_mode,
            delivery_style=body.delivery_style,
            top_k=body.top_k,
        )
        return {
            "markdown": render_rag_bundle_markdown(bundle),
            "bundle": bundle.model_dump(mode="json"),
        }

    @app.get(
        "/v1/patterns",
        dependencies=[Depends(require_auth)],
    )
    def list_patterns_endpoint(
        dimension: Optional[str] = Query(None),
        pillar: Optional[str] = Query(None),
        tone_mode: Optional[str] = Query(None),
    ):
        repo = repo_factory()
        latest = repo.get_latest_pattern_run()
        if not latest:
            return []
        run, _ = latest
        assert run.id is not None
        patterns = repo.list_patterns_for_run(
            run_id=run.id, dimension=dimension, pillar=pillar, tone_mode=tone_mode
        )
        return [
            {
                "id": p.id,
                "dimension": p.dimension,
                "name": p.name,
                "slug": p.slug,
                "template": p.template,
                "beat_blueprint": p.beat_blueprint,
                "pillars": p.pillars,
                "tone_modes": p.tone_modes,
                "reel_count": p.reel_count,
                "creator_count": p.creator_count,
                "median_outlier_ratio": p.median_outlier_ratio,
                "best_paired_with": p.best_paired_with,
            }
            for p in patterns
        ]

    @app.get(
        "/v1/patterns/{pattern_slug}/examples",
        dependencies=[Depends(require_auth)],
    )
    def pattern_examples_endpoint(
        pattern_slug: str,
        limit: int = Query(5, ge=1, le=50),
    ):
        repo = repo_factory()
        latest = repo.get_latest_pattern_run()
        if not latest:
            raise HTTPException(status_code=404, detail="No pattern run found")
        run, _ = latest
        assert run.id is not None
        patterns = repo.list_patterns_for_run(run_id=run.id)
        match = next((p for p in patterns if p.slug == pattern_slug), None)
        if not match:
            raise HTTPException(
                status_code=404, detail=f"Pattern {pattern_slug!r} not found"
            )
        shortcodes = match.example_shortcodes[:limit] or match.member_shortcodes[:limit]
        reels = repo.get_reels_by_shortcodes(shortcodes)
        return [
            {
                "shortcode": r.shortcode,
                "creator_handle": r.creator_handle,
                "url": r.url,
                "outlier_ratio": r.outlier_ratio,
                "duration_seconds": r.duration_seconds,
                "dropbox_path": r.dropbox_path,
                "script": r.script,
            }
            for r in reels
        ]

    @app.get(
        "/v1/voice",
        dependencies=[Depends(require_auth)],
    )
    def voice_os_endpoint(
        pillar: Optional[str] = Query(None),
        tone_mode: Optional[str] = Query(None),
    ):
        repo = repo_factory()
        profile = repo.get_voice_profile("sneha")
        if not profile:
            raise HTTPException(
                status_code=404,
                detail="Voice OS profile 'sneha' not found in Supabase. Run `script-intel voice sync`.",
            )
        samples = repo.list_voice_samples("sneha")
        prompt_block = build_voice_prompt_block(
            profile=profile,
            pillar=pillar,  # type: ignore[arg-type]
            samples=samples,
            tone_mode=tone_mode,  # type: ignore[arg-type]
        )
        return {"profile_slug": profile.slug, "prompt_block": prompt_block}

    # Mount at "/" LAST so POST /mcp matches Route("/mcp") directly with no 307 redirect.
    app.mount("/", mcp_http_app)
    return app


app = create_app()
