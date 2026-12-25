"""FastAPI HTTP API + cookie/Bearer auth + Range video streaming + SPA host + /mcp mount."""

import hashlib
import hmac
import logging
import mimetypes
import re
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Callable, List, Optional

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import Settings, get_settings
from .mcp_server import create_mcp_server
from .schemas import (
    ASPECT_CHOICES,
    AssetDetailResponse,
    AssetRecord,
    BatchExportRequest,
    CreatorCount,
    DeleteResult,
    DropboxBrowseEntry,
    ExportRecord,
    ExportRequest,
    MatchedMomentRecord,
    ReelBrowseItem,
    ReviewSaveRequest,
    ReviewSaveResponse,
    TasteProfileRecord,
    VoiceTranscribeResponse,
)
from .service import TasteStudioService, build_service

logger = logging.getLogger(__name__)


class CredentialsRequest(BaseModel):
    username: str
    password: str


class OpenDropboxRequest(BaseModel):
    path: str


class RefreshProfileRequest(BaseModel):
    scope: str = "all"


_USERNAME_RE = re.compile(r"^[a-z0-9._-]{2,40}$")


def _hash_password(password: str, salt_hex: Optional[str] = None) -> tuple[str, str]:
    salt = salt_hex or secrets.token_hex(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=bytes.fromhex(salt),
        n=2**14,
        r=8,
        p=1,
        dklen=64,
    ).hex()
    return salt, digest


def _verify_password(password: str, salt_hex: str, expected_hash_hex: str) -> bool:
    _, computed = _hash_password(password, salt_hex=salt_hex)
    return hmac.compare_digest(computed, expected_hash_hex)


def _make_session_token(username: str, secret: str, issued_at: Optional[int] = None) -> str:
    ts = int(issued_at if issued_at is not None else time.time())
    payload = f"ts-user:{username}:{ts}"
    sig = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{username}|{ts}|{sig}"


def _verify_session_token(token: Optional[str], secret: str, max_age_seconds: int) -> Optional[str]:
    if not token or not secret:
        return None
    parts = token.split("|", 2)
    if len(parts) != 3:
        return None
    username, ts_str, sig = parts
    if not username or not ts_str.isdigit():
        return None
    ts = int(ts_str)
    if time.time() - ts > max_age_seconds:
        return None
    expected = hmac.new(
        secret.encode("utf-8"), f"ts-user:{username}:{ts}".encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return username if hmac.compare_digest(sig, expected) else None


def _authenticated_identity(request: Request, cfg: Settings) -> Optional[str]:
    if cfg.auth_disabled:
        return "local"
    if cfg.service_api_key:
        auth_header = request.headers.get("authorization") or ""
        if auth_header.startswith("Bearer "):
            token = auth_header[len("Bearer ") :].strip()
            if hmac.compare_digest(token, cfg.service_api_key):
                return "api"
    cookie = request.cookies.get(cfg.session_cookie_name)
    return _verify_session_token(cookie, cfg.effective_session_secret, cfg.session_max_age_seconds)


def _is_authenticated(request: Request, cfg: Settings) -> bool:
    return _authenticated_identity(request, cfg) is not None


def _set_session_cookie(resp: JSONResponse, request: Request, cfg: Settings, username: str) -> None:
    token = _make_session_token(username, cfg.effective_session_secret)
    is_secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    resp.set_cookie(
        key=cfg.session_cookie_name,
        value=token,
        max_age=cfg.session_max_age_seconds,
        httponly=True,
        samesite="lax",
        secure=is_secure,
        path="/",
    )


def create_app(
    service_factory: Callable[[], TasteStudioService] = build_service,
    settings: Optional[Settings] = None,
) -> FastAPI:
    cfg = settings or get_settings()
    if cfg.auth_disabled:
        logger.warning("AUTH_DISABLED=true; Taste Studio endpoints are unauthenticated")

    mcp_server = create_mcp_server(service_factory=service_factory)
    mcp_http_app = mcp_server.streamable_http_app(streamable_http_path="/")

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        async with mcp_server.session_manager.run():
            yield

    app = FastAPI(title="Taste Studio", version="0.1.0", lifespan=lifespan)

    @app.middleware("http")
    async def mcp_auth_middleware(request: Request, call_next):
        if request.url.path.startswith("/mcp") and not _is_authenticated(request, cfg):
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={"detail": "Invalid or missing bearer token"},
            )
        return await call_next(request)

    def require_auth(request: Request) -> None:
        if not _is_authenticated(request, cfg):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
            )

    def _run_index_job(asset_id: str) -> None:
        try:
            svc = service_factory()
            svc.index_asset_review(asset_id)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Background indexing failed for asset %s: %s", asset_id, exc)

    def _needs_setup(svc: TasteStudioService) -> bool:
        if cfg.auth_disabled:
            return False
        if cfg.app_username and cfg.app_password:
            return False
        return svc.repo.get_owner_user() is None

    # ------------------------------------------------------------------
    # Health & Auth
    # ------------------------------------------------------------------

    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "dropbox_mode": cfg.dropbox_mode,
            "auth_required": not cfg.auth_disabled,
            "aspects": list(ASPECT_CHOICES),
        }

    @app.get("/v1/auth/me")
    def auth_me(request: Request):
        if cfg.auth_disabled:
            return {
                "authenticated": True,
                "auth_required": False,
                "needs_setup": False,
                "username": "local",
            }
        svc = service_factory()
        username = _authenticated_identity(request, cfg)
        return {
            "authenticated": username is not None,
            "auth_required": True,
            "needs_setup": _needs_setup(svc),
            "username": username,
        }

    @app.post("/v1/auth/setup")
    def auth_setup(body: CredentialsRequest, request: Request):
        if cfg.auth_disabled:
            return {
                "authenticated": True,
                "auth_required": False,
                "needs_setup": False,
                "username": "local",
            }
        if cfg.app_username and cfg.app_password:
            raise HTTPException(status_code=403, detail="Account already configured")
        svc = service_factory()
        if svc.repo.get_owner_user() is not None:
            raise HTTPException(status_code=403, detail="Account already configured")

        username = body.username.strip().lower()
        if not _USERNAME_RE.match(username):
            raise HTTPException(
                status_code=400,
                detail="Username must be 2-40 characters (letters, numbers, ., _, or -).",
            )
        if len(body.password) < 8:
            raise HTTPException(status_code=400, detail="Password must be at least 8 characters.")

        salt, pw_hash = _hash_password(body.password)
        try:
            svc.repo.create_owner_user(username=username, password_salt=salt, password_hash=pw_hash)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=403, detail="Account already configured") from exc

        resp = JSONResponse(
            {
                "authenticated": True,
                "auth_required": True,
                "needs_setup": False,
                "username": username,
            }
        )
        _set_session_cookie(resp, request, cfg, username)
        return resp

    @app.post("/v1/auth/login")
    def auth_login(body: CredentialsRequest, request: Request):
        if cfg.auth_disabled:
            return {
                "authenticated": True,
                "auth_required": False,
                "needs_setup": False,
                "username": "local",
            }
        username = body.username.strip().lower()
        if cfg.app_username and cfg.app_password:
            expected_user = cfg.app_username.strip().lower()
            valid = hmac.compare_digest(username, expected_user) and hmac.compare_digest(
                body.password, cfg.app_password
            )
            if not valid:
                raise HTTPException(status_code=401, detail="Invalid username or password")
            resp = JSONResponse(
                {
                    "authenticated": True,
                    "auth_required": True,
                    "needs_setup": False,
                    "username": expected_user,
                }
            )
            _set_session_cookie(resp, request, cfg, expected_user)
            return resp

        svc = service_factory()
        owner = svc.repo.get_owner_user()
        if owner is None:
            raise HTTPException(status_code=400, detail="Account not set up yet")

        owner_user = str(owner["username"]).strip().lower()
        valid = hmac.compare_digest(username, owner_user) and _verify_password(
            body.password,
            str(owner["password_salt"]),
            str(owner["password_hash"]),
        )
        if not valid:
            raise HTTPException(status_code=401, detail="Invalid username or password")

        resp = JSONResponse(
            {
                "authenticated": True,
                "auth_required": True,
                "needs_setup": False,
                "username": owner_user,
            }
        )
        _set_session_cookie(resp, request, cfg, owner_user)
        return resp

    @app.post("/v1/auth/logout")
    def auth_logout():
        resp = JSONResponse({"authenticated": False})
        resp.delete_cookie(key=cfg.session_cookie_name, path="/")
        return resp

    # ------------------------------------------------------------------
    # Library Browsing
    # ------------------------------------------------------------------

    @app.get("/v1/assets", response_model=List[AssetRecord], dependencies=[Depends(require_auth)])
    def list_assets(
        review_status: Optional[str] = Query(None),
        media_type: Optional[str] = Query(None),
        aspect: Optional[str] = Query(None),
        q: Optional[str] = Query(None),
        limit: int = Query(50, ge=1, le=200),
        offset: int = Query(0, ge=0),
    ):
        svc = service_factory()
        return svc.list_assets(
            review_status=review_status,
            media_type=media_type,
            aspect=aspect,
            q=q,
            limit=limit,
            offset=offset,
        )

    @app.get("/v1/library/reels", response_model=List[ReelBrowseItem], dependencies=[Depends(require_auth)])
    def list_library_reels(
        creator_handle: Optional[str] = Query(None),
        q: Optional[str] = Query(None),
        visual_format: Optional[str] = Query(None),
        sort_by: str = Query("outlier_ratio"),
        limit: int = Query(40, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ):
        svc = service_factory()
        return svc.list_ig_reels(
            creator_handle=creator_handle,
            q=q,
            visual_format=visual_format,
            sort_by=sort_by,
            limit=limit,
            offset=offset,
        )

    @app.get("/v1/library/creators", response_model=List[CreatorCount], dependencies=[Depends(require_auth)])
    def list_library_creators(limit: int = Query(100, ge=1, le=300)):
        svc = service_factory()
        return svc.list_ig_creators(limit=limit)

    @app.get("/v1/library/dropbox", response_model=List[DropboxBrowseEntry], dependencies=[Depends(require_auth)])
    def list_library_dropbox(path: str = Query("")):
        svc = service_factory()
        try:
            return svc.list_dropbox_folder(path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ------------------------------------------------------------------
    # Asset Open / Upload / Detail / Streaming / Analysis
    # ------------------------------------------------------------------

    @app.post(
        "/v1/assets/from-reel/{shortcode}",
        response_model=AssetDetailResponse,
        dependencies=[Depends(require_auth)],
    )
    def open_reel_asset(shortcode: str):
        svc = service_factory()
        try:
            return svc.open_reel_asset(shortcode)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post(
        "/v1/assets/from-dropbox",
        response_model=AssetDetailResponse,
        dependencies=[Depends(require_auth)],
    )
    def open_dropbox_asset(body: OpenDropboxRequest):
        svc = service_factory()
        try:
            return svc.open_dropbox_file(body.path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post(
        "/v1/assets/upload",
        response_model=AssetDetailResponse,
        dependencies=[Depends(require_auth)],
    )
    async def upload_asset(
        file: UploadFile = File(...),
        title: Optional[str] = Form(None),
    ):
        svc = service_factory()
        data = await file.read()
        if not data:
            raise HTTPException(status_code=400, detail="Uploaded file is empty")
        try:
            return svc.upload_media(filename=file.filename or "upload.mp4", data=data, title=title)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get(
        "/v1/assets/{asset_id}",
        response_model=AssetDetailResponse,
        dependencies=[Depends(require_auth)],
    )
    def get_asset_detail(asset_id: str):
        svc = service_factory()
        try:
            return svc.get_asset_detail(asset_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.delete(
        "/v1/assets/{asset_id}",
        response_model=DeleteResult,
        dependencies=[Depends(require_auth)],
    )
    def delete_asset_endpoint(
        asset_id: str,
        delete_dropbox: bool = Query(False),
    ):
        svc = service_factory()
        try:
            return svc.delete_asset(asset_id, delete_dropbox=delete_dropbox)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.delete(
        "/v1/library/reels/{shortcode}",
        response_model=DeleteResult,
        dependencies=[Depends(require_auth)],
    )
    def delete_reel_endpoint(
        shortcode: str,
        delete_dropbox: bool = Query(False),
    ):
        svc = service_factory()
        try:
            return svc.delete_reel(shortcode, delete_dropbox=delete_dropbox)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.delete(
        "/v1/library/dropbox",
        response_model=DeleteResult,
        dependencies=[Depends(require_auth)],
    )
    def delete_dropbox_endpoint(
        path: str = Query(...),
        delete_dropbox: bool = Query(False),
    ):
        svc = service_factory()
        try:
            return svc.delete_dropbox_file(path, delete_dropbox=delete_dropbox)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/v1/assets/{asset_id}/stream", dependencies=[Depends(require_auth)])
    def stream_asset(asset_id: str):
        svc = service_factory()
        asset = svc.repo.get_asset(asset_id)
        if asset is None:
            raise HTTPException(status_code=404, detail=f"Asset {asset_id!r} not found")
        local = svc.dropbox.resolve_local_path(asset.dropbox_path)
        if local is not None:
            media_type, _ = mimetypes.guess_type(str(local))
            return FileResponse(path=str(local), media_type=media_type or "application/octet-stream")
        temp_url = svc.dropbox.get_temporary_link(asset.dropbox_path)
        if temp_url:
            return RedirectResponse(url=temp_url, status_code=status.HTTP_302_FOUND)
        raise HTTPException(status_code=404, detail=f"Media file not accessible: {asset.dropbox_path}")

    @app.post(
        "/v1/assets/{asset_id}/analyze",
        response_model=AssetDetailResponse,
        dependencies=[Depends(require_auth)],
    )
    def analyze_asset(asset_id: str, force: bool = Query(False)):
        svc = service_factory()
        try:
            return svc.analyze_asset_media(asset_id, force=force)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    # ------------------------------------------------------------------
    # Batch Review Commit + Single Background Indexing Job
    # ------------------------------------------------------------------

    @app.post(
        "/v1/assets/{asset_id}/review",
        response_model=ReviewSaveResponse,
        dependencies=[Depends(require_auth)],
    )
    def save_review(
        asset_id: str,
        body: ReviewSaveRequest,
        background_tasks: BackgroundTasks,
        sync: bool = Query(False),
    ):
        svc = service_factory()
        try:
            res = svc.save_review(asset_id, body)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        if res.queued_for_indexing > 0:
            if sync:
                detail = svc.index_asset_review(asset_id)
                res.asset = AssetRecord(**{k: detail.model_dump()[k] for k in AssetRecord.model_fields})
                res.moments = detail.moments
            else:
                background_tasks.add_task(_run_index_job, asset_id)
        return res

    # ------------------------------------------------------------------
    # Voice Note Transcription
    # ------------------------------------------------------------------

    @app.post(
        "/v1/voice/transcribe",
        response_model=VoiceTranscribeResponse,
        dependencies=[Depends(require_auth)],
    )
    async def transcribe_voice(file: UploadFile = File(...)):
        svc = service_factory()
        data = await file.read()
        if not data:
            raise HTTPException(status_code=400, detail="Audio recording is empty")
        try:
            return svc.transcribe_voice_note(data, filename=file.filename or "note.webm")
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    # ------------------------------------------------------------------
    # Hybrid Search
    # ------------------------------------------------------------------

    @app.get("/v1/search/moments", response_model=List[MatchedMomentRecord], dependencies=[Depends(require_auth)])
    def search_moments_get(
        q: Optional[str] = Query(None),
        aspect: Optional[List[str]] = Query(None),
        media_type: Optional[str] = Query(None),
        asset_id: Optional[str] = Query(None),
        similar_to_moment_id: Optional[str] = Query(None),
        limit: int = Query(24, ge=1, le=100),
    ):
        svc = service_factory()
        return svc.search_moments(
            q=q,
            aspects=aspect,
            media_type=media_type,
            asset_id=asset_id,
            similar_to_moment_id=similar_to_moment_id,
            limit=limit,
        )

    @app.post("/v1/search/moments", response_model=List[MatchedMomentRecord], dependencies=[Depends(require_auth)])
    async def search_moments_post(
        q: Optional[str] = Form(None),
        aspects: Optional[str] = Form(None),
        media_type: Optional[str] = Form(None),
        asset_id: Optional[str] = Form(None),
        similar_to_moment_id: Optional[str] = Form(None),
        limit: int = Form(24),
        image: Optional[UploadFile] = File(None),
    ):
        svc = service_factory()
        image_bytes: Optional[bytes] = None
        image_mime = "image/jpeg"
        if image is not None:
            image_bytes = await image.read()
            image_mime = image.content_type or "image/jpeg"
        aspect_list = [a.strip() for a in (aspects or "").split(",") if a.strip()] if aspects else None
        return svc.search_moments(
            q=q,
            image_bytes=image_bytes,
            image_mime=image_mime,
            similar_to_moment_id=similar_to_moment_id,
            aspects=aspect_list,
            media_type=media_type,
            asset_id=asset_id,
            limit=max(1, min(100, limit)),
        )

    # ------------------------------------------------------------------
    # Exports
    # ------------------------------------------------------------------

    @app.post(
        "/v1/moments/{moment_id}/export",
        response_model=ExportRecord,
        dependencies=[Depends(require_auth)],
    )
    def export_moment(moment_id: str, body: ExportRequest):
        svc = service_factory()
        try:
            return svc.export_moment(moment_id=moment_id, export_format=body.export_format)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/v1/exports/batch", response_model=List[ExportRecord], dependencies=[Depends(require_auth)])
    def export_batch(body: BatchExportRequest):
        svc = service_factory()
        try:
            return svc.export_batch(moment_ids=body.moment_ids, export_format=body.export_format)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/v1/exports", response_model=List[ExportRecord], dependencies=[Depends(require_auth)])
    def list_exports(asset_id: Optional[str] = Query(None), limit: int = Query(100, ge=1, le=200)):
        svc = service_factory()
        return svc.list_exports(asset_id=asset_id, limit=limit)

    @app.get("/v1/exports/{export_id}/download", dependencies=[Depends(require_auth)])
    def download_export(export_id: str):
        svc = service_factory()
        rec = svc.repo.get_export(export_id)
        if rec is None:
            raise HTTPException(status_code=404, detail=f"Export {export_id!r} not found")
        local = svc.dropbox.resolve_local_path(rec.dropbox_path)
        if local is not None:
            media_type, _ = mimetypes.guess_type(str(local))
            return FileResponse(
                path=str(local),
                media_type=media_type or "application/octet-stream",
                filename=local.name,
            )
        data = svc.dropbox.read_bytes(rec.dropbox_path)
        fname = Path(rec.dropbox_path).name
        media_type, _ = mimetypes.guess_type(fname)
        return Response(
            content=data,
            media_type=media_type or "application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )

    # ------------------------------------------------------------------
    # Taste Profile
    # ------------------------------------------------------------------

    @app.get("/v1/taste-profile", dependencies=[Depends(require_auth)])
    def get_taste_profile(scope: str = Query("all")):
        svc = service_factory()
        profile = svc.get_latest_taste_profile(scope=scope)
        if profile is None:
            return None
        return profile.model_dump(mode="json")

    @app.post(
        "/v1/taste-profile/refresh",
        response_model=TasteProfileRecord,
        dependencies=[Depends(require_auth)],
    )
    def refresh_taste_profile(body: RefreshProfileRequest):
        svc = service_factory()
        try:
            return svc.refresh_taste_profile(scope=body.scope)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    app.mount("/mcp", mcp_http_app)

    # ------------------------------------------------------------------
    # Built Frontend SPA Static Host
    # ------------------------------------------------------------------
    dist_dir = Path(cfg.frontend_dist_dir)
    if dist_dir.is_dir():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="static-assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str):
            if full_path.startswith(("v1/", "mcp/", "health")):
                raise HTTPException(status_code=404, detail="Not found")
            candidate = (dist_dir / full_path).resolve()
            try:
                candidate.relative_to(dist_dir.resolve())
                if candidate.is_file():
                    return FileResponse(str(candidate))
            except ValueError:
                pass
            index = dist_dir / "index.html"
            if index.is_file():
                return FileResponse(str(index))
            raise HTTPException(status_code=404, detail="Frontend build not found")

    return app


app = create_app()
