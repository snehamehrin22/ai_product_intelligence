"""Core Taste Studio business logic with Protocol-injected dependencies."""

import json
import logging
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .config import Settings, get_settings
from .embeddings import (
    AudioTranscriber,
    GeminiMultimodalEmbedder,
    OpenAITasteAnalyzer,
    OpenAITextEmbedder,
    OpenAIWhisperTranscriber,
    TasteAnalyzer,
    TextEmbedder,
    VisualEmbedder,
)
from .media import (
    detect_scene_cuts,
    extract_audio_mp3,
    extract_clip_mp3,
    extract_frame_webp,
    extract_full_frame_jpg,
    extract_strip_jpeg,
    make_image_thumbnail_webp,
    probe_media,
    trim_clip_mp4,
)
from .repository import SupabaseTasteRepository, TasteRepository
from .schemas import (
    AssetDetailResponse,
    AssetRecord,
    CreatorCount,
    DeleteResult,
    DropboxBrowseEntry,
    ExportFormat,
    ExportRecord,
    MatchedMomentRecord,
    MomentRecord,
    ReelBrowseItem,
    ReviewSaveRequest,
    ReviewSaveResponse,
    TasteProfileRecord,
    TranscriptSegment,
    VoiceTranscribeResponse,
    normalize_aspects,
    slugify,
)
from .storage import (
    DropboxAPIMediaStorage,
    DropboxMediaStorage,
    LiveSupabaseImageStorage,
    LocalDropboxMediaStorage,
    SupabaseImageStorage,
    detect_media_type,
    normalize_ig_ref_path,
)

logger = logging.getLogger(__name__)


def _today_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _extract_transcript_excerpt(segments: Sequence[TranscriptSegment], start: float, end: float) -> str:
    hits = [s.text.strip() for s in segments if s.end >= start and s.start <= end and s.text.strip()]
    return " ".join(hits)


def _compose_taste_text(
    note_text: str,
    voice_transcript: Optional[str],
    aspects: Sequence[str],
    transcript_excerpt: str,
    breakdown: Dict[str, Any],
) -> str:
    parts: List[str] = []
    if note_text.strip():
        parts.append(f"What I like: {note_text.strip()}")
    if voice_transcript and voice_transcript.strip() and voice_transcript.strip() != note_text.strip():
        parts.append(f"Voice note: {voice_transcript.strip()}")
    if aspects:
        parts.append(f"Aspects: {', '.join(aspects)}")
    if transcript_excerpt.strip():
        parts.append(f"Spoken line: {transcript_excerpt.strip()}")
    for key in ("visual_summary", "caption_style", "framing", "lighting_color", "pacing_edit", "audio_cue"):
        val = str(breakdown.get(key) or "").strip()
        if val and val.lower() != "none":
            parts.append(f"{key.replace('_', ' ').title()}: {val}")
    return "\n".join(parts) or "Saved reference moment"


class TasteStudioService:
    """Orchestrates browsing, draft-review batch commits, indexing, search, exports, and taste synthesis."""

    def __init__(
        self,
        repo: TasteRepository,
        dropbox: DropboxMediaStorage,
        image_storage: SupabaseImageStorage,
        text_embedder: Optional[TextEmbedder] = None,
        visual_embedder: Optional[VisualEmbedder] = None,
        transcriber: Optional[AudioTranscriber] = None,
        analyzer: Optional[TasteAnalyzer] = None,
        settings: Optional[Settings] = None,
    ) -> None:
        self.repo = repo
        self.dropbox = dropbox
        self.image_storage = image_storage
        self.text_embedder = text_embedder
        self.visual_embedder = visual_embedder
        self.transcriber = transcriber
        self.analyzer = analyzer
        self.settings = settings or get_settings()

    def _hydrate_asset_urls(self, asset: AssetRecord) -> AssetRecord:
        if asset.thumbnail_storage_path:
            asset.thumbnail_url = self.image_storage.create_signed_url(asset.thumbnail_storage_path)
        return asset

    def _hydrate_moment_urls(self, moments: Sequence[MomentRecord]) -> List[MomentRecord]:
        paths: List[str] = []
        for m in moments:
            if m.keyframe_storage_path:
                paths.append(m.keyframe_storage_path)
            if m.strip_storage_path:
                paths.append(m.strip_storage_path)
        url_map = self.image_storage.create_signed_urls(paths) if paths else {}
        for m in moments:
            if m.keyframe_storage_path:
                m.keyframe_url = url_map.get(m.keyframe_storage_path)
            if m.strip_storage_path:
                m.strip_url = url_map.get(m.strip_storage_path)
        return list(moments)

    def _get_or_materialize_video(self, stored_path: str, tmpdir: Path) -> Path:
        local = self.dropbox.resolve_local_path(stored_path)
        if local is not None:
            return local
        ext = Path(stored_path).suffix or ".mp4"
        dest = tmpdir / f"source{ext}"
        return self.dropbox.download_to(stored_path, dest)

    # ------------------------------------------------------------------
    # Library & Browsing
    # ------------------------------------------------------------------

    def list_assets(
        self,
        review_status: Optional[str] = None,
        media_type: Optional[str] = None,
        aspect: Optional[str] = None,
        q: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[AssetRecord]:
        assets = self.repo.list_assets(
            review_status=review_status,
            media_type=media_type,
            aspect=aspect,
            q=q,
            limit=limit,
            offset=offset,
        )
        thumb_paths = [a.thumbnail_storage_path for a in assets if a.thumbnail_storage_path]
        url_map = self.image_storage.create_signed_urls(thumb_paths) if thumb_paths else {}
        for a in assets:
            if a.thumbnail_storage_path:
                a.thumbnail_url = url_map.get(a.thumbnail_storage_path)
        return assets

    def list_ig_reels(
        self,
        creator_handle: Optional[str] = None,
        q: Optional[str] = None,
        visual_format: Optional[str] = None,
        sort_by: str = "outlier_ratio",
        limit: int = 40,
        offset: int = 0,
    ) -> List[ReelBrowseItem]:
        return self.repo.list_ig_reels(
            creator_handle=creator_handle,
            q=q,
            visual_format=visual_format,
            sort_by=sort_by,
            limit=limit,
            offset=offset,
        )

    def list_ig_creators(self, limit: int = 100) -> List[CreatorCount]:
        return self.repo.list_ig_creators(limit=limit)

    def list_dropbox_folder(self, rel_folder: str = "") -> List[DropboxBrowseEntry]:
        entries = self.dropbox.list_folder(rel_folder)
        if not entries:
            return entries
        candidates = [f"Instagram Reference/{e.path}" for e in entries if not e.is_dir]
        # Also check bare relative paths
        all_keys = candidates + [e.path for e in entries if not e.is_dir]
        existing = self.repo.get_assets_by_dropbox_paths(all_keys)
        for e in entries:
            if e.is_dir:
                continue
            linked = existing.get(f"Instagram Reference/{e.path}") or existing.get(e.path)
            if linked:
                e.asset_id = linked.id
                e.review_status = linked.review_status
                e.moment_count = linked.moment_count
        return entries

    # ------------------------------------------------------------------
    # Asset Open / Upload / Media Prep
    # ------------------------------------------------------------------

    def open_reel_asset(self, shortcode: str) -> AssetDetailResponse:
        existing = self.repo.get_asset_by_shortcode(shortcode)
        if existing is not None:
            return self.get_asset_detail(existing.id)

        reel = self.repo.get_ig_reel_detail(shortcode)
        if reel is None:
            raise ValueError(f"Instagram reel {shortcode!r} not found")
        dropbox_path = reel.get("dropbox_path")
        if not dropbox_path:
            raise ValueError(f"Reel {shortcode!r} has no dropbox_path recorded")

        by_path = self.repo.get_asset_by_dropbox_path(dropbox_path)
        if by_path is not None:
            return self.get_asset_detail(by_path.id)

        raw_segs = reel.get("transcript_segments") or []
        parsed_segs: List[Dict[str, Any]] = []
        for s in raw_segs:
            if isinstance(s, dict) and s.get("text"):
                parsed_segs.append(
                    {
                        "start": max(0.0, float(s.get("start") or 0.0)),
                        "end": max(float(s.get("start") or 0.0), float(s.get("end") or s.get("start") or 0.0)),
                        "text": str(s.get("text") or "").strip(),
                    }
                )
        caption = str(reel.get("caption") or "").strip()
        title = (caption.splitlines()[0][:80] if caption else f"{reel['creator_handle']} {shortcode}").strip()
        asset = self.repo.create_asset(
            {
                "source_type": "ig_reel",
                "ig_shortcode": shortcode,
                "media_type": "video",
                "title": title,
                "creator_handle": reel.get("creator_handle"),
                "dropbox_path": dropbox_path,
                "duration_seconds": reel.get("duration_seconds"),
                "transcript_segments": parsed_segs,
                "scene_cuts": [],
                "review_status": "unreviewed",
            }
        )
        return self.get_asset_detail(asset.id)

    def open_dropbox_file(self, rel_path: str) -> AssetDetailResponse:
        norm = normalize_ig_ref_path(rel_path)
        media_type = detect_media_type(norm)
        if media_type is None:
            raise ValueError(f"Unsupported media file type: {rel_path}")
        canonical = f"Instagram Reference/{norm}"
        existing = self.repo.get_asset_by_dropbox_path(canonical) or self.repo.get_asset_by_dropbox_path(norm)
        if existing is not None:
            return self.get_asset_detail(existing.id)

        title = Path(norm).stem.replace("_", " ").replace("-", " ").strip() or Path(norm).name
        asset = self.repo.create_asset(
            {
                "source_type": "dropbox_file",
                "media_type": media_type,
                "title": title[:100],
                "dropbox_path": canonical,
                "review_status": "unreviewed",
            }
        )
        return self.get_asset_detail(asset.id)

    def upload_media(self, filename: str, data: bytes, title: Optional[str] = None) -> AssetDetailResponse:
        media_type = detect_media_type(filename)
        if media_type is None:
            raise ValueError(f"Unsupported upload format for {filename!r}. Use mp4, mov, webm, jpg, png, or webp.")
        ext = Path(filename).suffix.lower()
        stem = slugify(title or Path(filename).stem, max_len=50)
        rel_path = f"Uploads/{_today_str()}_{stem}{ext}"
        stored_path = self.dropbox.save(rel_path, data)

        duration_s: Optional[float] = None
        width: Optional[int] = None
        height: Optional[int] = None
        thumb_bytes: Optional[bytes] = None
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_file = Path(tmpdir) / f"upload{ext}"
            tmp_file.write_bytes(data)
            try:
                dur, w, h = probe_media(tmp_file)
                duration_s = dur if media_type == "video" else None
                width, height = w, h
                if media_type == "video":
                    thumb_ts = min(1.0, max(0.0, dur * 0.15)) if dur > 0 else 0.0
                    thumb_bytes = extract_frame_webp(tmp_file, thumb_ts, width=640)
                else:
                    thumb_bytes = make_image_thumbnail_webp(data, max_width=640)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Media probe/thumbnail skipped for upload %s: %s", filename, exc)

        existing = self.repo.get_asset_by_dropbox_path(stored_path)
        if existing is not None:
            asset = existing
        else:
            asset = self.repo.create_asset(
                {
                    "source_type": "upload",
                    "media_type": media_type,
                    "title": (title or Path(filename).stem).strip()[:100] or stem,
                    "dropbox_path": stored_path,
                    "duration_seconds": duration_s,
                    "width": width,
                    "height": height,
                    "review_status": "unreviewed",
                }
            )

        if thumb_bytes is not None:
            storage_path = f"assets/{asset.id}/thumb.webp"
            self.image_storage.upload_image(storage_path, thumb_bytes, content_type="image/webp")
            self.repo.update_asset(asset.id, {"thumbnail_storage_path": storage_path})

        return self.get_asset_detail(asset.id)

    def get_asset_detail(self, asset_id: str) -> AssetDetailResponse:
        asset = self.repo.get_asset(asset_id)
        if asset is None:
            raise ValueError(f"Asset {asset_id!r} not found")
        self._hydrate_asset_urls(asset)
        moments = self._hydrate_moment_urls(self.repo.list_moments(asset_id))
        ig_metadata: Optional[Dict[str, Any]] = None
        if asset.ig_shortcode:
            ig_metadata = self.repo.get_ig_reel_detail(asset.ig_shortcode)
            if ig_metadata:
                ig_metadata.pop("transcript_segments", None)
        return AssetDetailResponse(
            **asset.model_dump(),
            stream_url=f"/v1/assets/{asset.id}/stream",
            moments=moments,
            ig_metadata=ig_metadata,
        )

    def analyze_asset_media(self, asset_id: str, force: bool = False) -> AssetDetailResponse:
        asset = self.repo.get_asset(asset_id)
        if asset is None:
            raise ValueError(f"Asset {asset_id!r} not found")
        if asset.media_type != "video":
            return self.get_asset_detail(asset_id)

        with tempfile.TemporaryDirectory() as tmpdir:
            video_path = self._get_or_materialize_video(asset.dropbox_path, Path(tmpdir))
            dur, w, h = probe_media(video_path)
            updates: Dict[str, Any] = {
                "duration_seconds": dur,
                "width": w,
                "height": h,
            }
            if force or not asset.scene_cuts:
                updates["scene_cuts"] = detect_scene_cuts(video_path)
            if (force or not asset.transcript_segments) and self.transcriber is not None:
                try:
                    audio_bytes = extract_audio_mp3(video_path)
                    segs, _ = self.transcriber.transcribe(audio_bytes, filename="track.mp3")
                    updates["transcript_segments"] = [s.model_dump() for s in segs]
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Transcript extraction failed for %s: %s", asset_id, exc)
            if force or not asset.thumbnail_storage_path:
                ts = min(1.0, max(0.0, dur * 0.15)) if dur > 0 else 0.0
                thumb_bytes = extract_frame_webp(video_path, ts, width=640)
                storage_path = f"assets/{asset.id}/thumb.webp"
                self.image_storage.upload_image(storage_path, thumb_bytes, content_type="image/webp")
                updates["thumbnail_storage_path"] = storage_path
            self.repo.update_asset(asset_id, updates)
        return self.get_asset_detail(asset_id)

    def transcribe_voice_note(self, audio_bytes: bytes, filename: str = "note.webm") -> VoiceTranscribeResponse:
        if self.transcriber is None:
            raise RuntimeError("Audio transcriber is not configured (missing OPENAI_API_KEY)")
        _, result = self.transcriber.transcribe(audio_bytes, filename=filename)
        return result

    # ------------------------------------------------------------------
    # Batch Review Save + Single Background Indexing Pass
    # ------------------------------------------------------------------

    def save_review(self, asset_id: str, req: ReviewSaveRequest) -> ReviewSaveResponse:
        asset = self.repo.get_asset(asset_id)
        if asset is None:
            raise ValueError(f"Asset {asset_id!r} not found")

        enriched_moments = []
        for draft in req.moments:
            excerpt = draft.transcript_excerpt.strip()
            if not excerpt and asset.transcript_segments:
                excerpt = _extract_transcript_excerpt(
                    asset.transcript_segments, draft.start_seconds, draft.end_seconds
                )
            enriched_moments.append(draft.model_copy(update={"transcript_excerpt": excerpt}))

        saved_asset, moments, deleted_count, queued = self.repo.save_review_batch(
            asset_id=asset_id,
            overall_note=req.overall_note,
            moments=enriched_moments,
            delete_moment_ids=req.delete_moment_ids,
        )
        self._hydrate_asset_urls(saved_asset)
        self._hydrate_moment_urls(moments)
        return ReviewSaveResponse(
            asset=saved_asset,
            moments=moments,
            deleted_count=deleted_count,
            queued_for_indexing=queued,
        )

    def index_asset_review(self, asset_id: str) -> AssetDetailResponse:
        """Process all pending moments for an asset in ONE batch media pass."""
        asset = self.repo.get_asset(asset_id)
        if asset is None:
            raise ValueError(f"Asset {asset_id!r} not found")

        moments = [m for m in self.repo.list_moments(asset_id) if m.indexing_status in ("pending", "failed")]
        if not moments:
            self.repo.update_asset(asset_id, {"review_status": "indexed", "review_error": None})
            return self.get_asset_detail(asset_id)

        self.repo.update_asset(asset_id, {"review_status": "indexing", "review_error": None})
        errors: List[str] = []

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            try:
                if asset.media_type == "video":
                    media_path = self._get_or_materialize_video(asset.dropbox_path, tmp_path)
                    dur, w, h = probe_media(media_path)
                    asset_updates: Dict[str, Any] = {}
                    if not asset.duration_seconds and dur > 0:
                        asset_updates["duration_seconds"] = dur
                    if not asset.width and w:
                        asset_updates["width"] = w
                        asset_updates["height"] = h
                    if not asset.thumbnail_storage_path:
                        ts = min(1.0, max(0.0, dur * 0.15)) if dur > 0 else 0.0
                        thumb_bytes = extract_frame_webp(media_path, ts, width=640)
                        tpath = f"assets/{asset.id}/thumb.webp"
                        self.image_storage.upload_image(tpath, thumb_bytes, content_type="image/webp")
                        asset_updates["thumbnail_storage_path"] = tpath
                    if asset_updates:
                        asset = self.repo.update_asset(asset_id, asset_updates)
                else:
                    raw_image = self.dropbox.read_bytes(asset.dropbox_path)
                    ext = Path(asset.dropbox_path).suffix or ".jpg"
                    media_path = tmp_path / f"image{ext}"
                    media_path.write_bytes(raw_image)
                    if not asset.thumbnail_storage_path:
                        thumb_bytes = make_image_thumbnail_webp(raw_image, max_width=640)
                        tpath = f"assets/{asset.id}/thumb.webp"
                        self.image_storage.upload_image(tpath, thumb_bytes, content_type="image/webp")
                        asset = self.repo.update_asset(asset_id, {"thumbnail_storage_path": tpath})
            except Exception as exc:  # noqa: BLE001
                msg = f"{type(exc).__name__}: {exc}"
                self.repo.update_asset(asset_id, {"review_status": "failed", "review_error": msg})
                raise

            for moment in moments:
                try:
                    self.repo.update_moment(moment.id, {"indexing_status": "indexing", "indexing_error": None})
                    if asset.media_type == "video":
                        keyframe_bytes = extract_frame_webp(media_path, moment.pause_seconds, width=640)
                        strip_bytes = extract_strip_jpeg(
                            media_path, moment.start_seconds, moment.end_seconds, frames=3, tile_width=360
                        )
                    else:
                        raw_img = media_path.read_bytes()
                        keyframe_bytes = make_image_thumbnail_webp(raw_img, max_width=640)
                        strip_bytes = extract_strip_jpeg(media_path, 0.0, 0.0, frames=1, tile_width=720)

                    kf_path = f"assets/{asset.id}/moments/{moment.id}_frame.webp"
                    st_path = f"assets/{asset.id}/moments/{moment.id}_strip.jpg"
                    self.image_storage.upload_image(kf_path, keyframe_bytes, content_type="image/webp")
                    self.image_storage.upload_image(st_path, strip_bytes, content_type="image/jpeg")

                    breakdown_dict: Dict[str, Any] = dict(moment.ai_visual_breakdown or {})
                    merged_aspects = list(moment.aspects)
                    if self.analyzer is not None:
                        bd = self.analyzer.analyze_moment_visual(
                            strip_jpeg=strip_bytes,
                            note_text=moment.note_text or moment.voice_transcript or "",
                            transcript_excerpt=moment.transcript_excerpt,
                            user_aspects=moment.aspects,
                        )
                        breakdown_dict = bd.model_dump()
                        merged_aspects = normalize_aspects(list(moment.aspects) + list(bd.suggested_aspects))

                    visual_vec: Optional[List[float]] = None
                    if self.visual_embedder is not None:
                        visual_vec = self.visual_embedder.embed_image(
                            strip_bytes,
                            mime_type="image/jpeg",
                            hint_text=moment.note_text or None,
                        )

                    taste_vec: Optional[List[float]] = None
                    if self.text_embedder is not None:
                        taste_text = _compose_taste_text(
                            note_text=moment.note_text,
                            voice_transcript=moment.voice_transcript,
                            aspects=merged_aspects,
                            transcript_excerpt=moment.transcript_excerpt,
                            breakdown=breakdown_dict,
                        )
                        taste_vec = self.text_embedder.embed_text(taste_text)

                    update_fields: Dict[str, Any] = {
                        "keyframe_storage_path": kf_path,
                        "strip_storage_path": st_path,
                        "aspects": merged_aspects,
                        "ai_visual_breakdown": breakdown_dict,
                        "indexing_status": "indexed",
                        "indexing_error": None,
                    }
                    if visual_vec is not None:
                        update_fields["visual_embedding"] = visual_vec
                    if taste_vec is not None:
                        update_fields["taste_embedding"] = taste_vec
                    self.repo.update_moment(moment.id, update_fields)
                except Exception as exc:  # noqa: BLE001
                    msg = f"{type(exc).__name__}: {exc}"
                    logger.exception("Failed indexing moment %s for asset %s", moment.id, asset_id)
                    errors.append(f"{moment.id}: {msg}")
                    self.repo.update_moment(moment.id, {"indexing_status": "failed", "indexing_error": msg})

        if errors:
            self.repo.update_asset(
                asset_id,
                {"review_status": "failed", "review_error": "; ".join(errors[:5])},
            )
        else:
            self.repo.update_asset(asset_id, {"review_status": "indexed", "review_error": None})

        return self.get_asset_detail(asset_id)

    # ------------------------------------------------------------------
    # Hybrid Text + Visual Search
    # ------------------------------------------------------------------

    def search_moments(
        self,
        q: Optional[str] = None,
        image_bytes: Optional[bytes] = None,
        image_mime: str = "image/jpeg",
        similar_to_moment_id: Optional[str] = None,
        aspects: Optional[List[str]] = None,
        media_type: Optional[str] = None,
        asset_id: Optional[str] = None,
        limit: int = 24,
    ) -> List[MatchedMomentRecord]:
        clean_q = (q or "").strip()
        clean_aspects = normalize_aspects(aspects or [])

        taste_vec: Optional[List[float]] = None
        visual_vec: Optional[List[float]] = None
        taste_weight = 0.6
        visual_weight = 0.4

        if similar_to_moment_id:
            visual_vec = self.repo.get_moment_visual_embedding(similar_to_moment_id)
            taste_weight = 0.0
            visual_weight = 1.0
        else:
            if clean_q and self.text_embedder is not None:
                taste_vec = self.text_embedder.embed_text(clean_q)
            if image_bytes and self.visual_embedder is not None:
                visual_vec = self.visual_embedder.embed_image(image_bytes, mime_type=image_mime)
                taste_weight = 0.35 if taste_vec is not None else 0.0
                visual_weight = 0.65 if taste_vec is not None else 1.0
            elif clean_q and self.visual_embedder is not None:
                visual_vec = self.visual_embedder.embed_text_for_visual(clean_q)

        results = self.repo.match_moments(
            taste_embedding=taste_vec,
            visual_embedding=visual_vec,
            aspects=clean_aspects or None,
            media_type=media_type or None,
            asset_id=asset_id or None,
            taste_weight=taste_weight,
            visual_weight=visual_weight,
            match_count=limit,
        )
        paths = [r.keyframe_storage_path for r in results if r.keyframe_storage_path]
        url_map = self.image_storage.create_signed_urls(paths) if paths else {}
        for r in results:
            if r.keyframe_storage_path:
                r.keyframe_url = url_map.get(r.keyframe_storage_path)
        return results

    # ------------------------------------------------------------------
    # Reference Clip Exports (back to Dropbox Taste Clips/)
    # ------------------------------------------------------------------

    def export_moment(self, moment_id: str, export_format: ExportFormat = "mp4") -> ExportRecord:
        moment = self.repo.get_moment(moment_id)
        if moment is None:
            raise ValueError(f"Moment {moment_id!r} not found")
        asset = self.repo.get_asset(moment.asset_id)
        if asset is None:
            raise ValueError(f"Asset {moment.asset_id!r} not found")

        primary_aspect = moment.aspects[0] if moment.aspects else "general"
        slug = slugify(moment.note_text or asset.title, max_len=40)
        ts_label = f"{int(moment.start_seconds)}s-{int(moment.end_seconds)}s"
        base_name = f"{_today_str()}_{slug}_{ts_label}_{moment.id[:6]}"

        if asset.media_type == "image":
            export_format = "jpg"

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            out_file = tmp_path / f"{base_name}.{export_format}"
            if asset.media_type == "image":
                out_file.write_bytes(self.dropbox.read_bytes(asset.dropbox_path))
            else:
                video_path = self._get_or_materialize_video(asset.dropbox_path, tmp_path)
                if export_format == "mp4":
                    trim_clip_mp4(video_path, moment.start_seconds, moment.end_seconds, out_file)
                elif export_format == "mp3":
                    extract_clip_mp3(video_path, moment.start_seconds, moment.end_seconds, out_file)
                else:
                    extract_full_frame_jpg(video_path, moment.pause_seconds, out_file)

            file_bytes = out_file.read_bytes()
            clip_rel = f"Taste Clips/{primary_aspect}/{base_name}.{export_format}"
            sidecar_rel = f"Taste Clips/{primary_aspect}/{base_name}.json"

            sidecar = {
                "moment_id": moment.id,
                "asset_id": asset.id,
                "asset_title": asset.title,
                "creator_handle": asset.creator_handle,
                "ig_shortcode": asset.ig_shortcode,
                "source_dropbox_path": asset.dropbox_path,
                "start_seconds": moment.start_seconds,
                "end_seconds": moment.end_seconds,
                "pause_seconds": moment.pause_seconds,
                "pin_x": moment.pin_x,
                "pin_y": moment.pin_y,
                "note_text": moment.note_text,
                "voice_transcript": moment.voice_transcript,
                "aspects": moment.aspects,
                "transcript_excerpt": moment.transcript_excerpt,
                "ai_visual_breakdown": moment.ai_visual_breakdown,
                "export_format": export_format,
                "exported_at": datetime.now(timezone.utc).isoformat(),
            }
            stored_clip = self.dropbox.save(clip_rel, file_bytes)
            stored_sidecar = self.dropbox.save(sidecar_rel, json.dumps(sidecar, indent=2).encode("utf-8"))

        record = self.repo.create_export(
            {
                "moment_id": moment.id,
                "asset_id": asset.id,
                "export_format": export_format,
                "primary_aspect": primary_aspect,
                "dropbox_path": stored_clip,
                "sidecar_dropbox_path": stored_sidecar,
                "file_size_bytes": len(file_bytes),
            }
        )
        self.repo.update_moment(moment.id, {"exported_dropbox_path": stored_clip})
        record.download_url = f"/v1/exports/{record.id}/download"
        return record

    def export_batch(self, moment_ids: Sequence[str], export_format: ExportFormat = "mp4") -> List[ExportRecord]:
        return [self.export_moment(mid, export_format=export_format) for mid in moment_ids]

    def list_exports(self, asset_id: Optional[str] = None, limit: int = 100) -> List[ExportRecord]:
        records = self.repo.list_exports(asset_id=asset_id, limit=limit)
        for r in records:
            r.download_url = f"/v1/exports/{r.id}/download"
        return records

    # ------------------------------------------------------------------
    # Taste Profile Synthesis
    # ------------------------------------------------------------------

    def refresh_taste_profile(self, scope: str = "all") -> TasteProfileRecord:
        if self.analyzer is None:
            raise RuntimeError("Taste analyzer is not configured (missing OPENAI_API_KEY)")
        moments = self.repo.list_all_indexed_moments(scope=scope, limit=250)
        if not moments:
            raise ValueError("No indexed moments found yet. Save and index at least one video review first.")
        summary_md, rules = self.analyzer.synthesize_taste_profile(moments, scope=scope)
        return self.repo.create_taste_profile(
            {
                "scope": scope,
                "summary_md": summary_md,
                "rules": [r.model_dump() for r in rules],
                "moment_count": len(moments),
                "model_used": self.settings.openai_profile_model,
            }
        )

    def get_latest_taste_profile(self, scope: str = "all") -> Optional[TasteProfileRecord]:
        return self.repo.get_latest_taste_profile(scope=scope)

    # ------------------------------------------------------------------
    # Delete (library only vs Dropbox + library)
    # ------------------------------------------------------------------

    def _cleanup_asset_images(self, asset: AssetRecord, moments: Sequence[MomentRecord]) -> None:
        paths: List[str] = []
        if asset.thumbnail_storage_path:
            paths.append(asset.thumbnail_storage_path)
        for m in moments:
            if m.keyframe_storage_path:
                paths.append(m.keyframe_storage_path)
            if m.strip_storage_path:
                paths.append(m.strip_storage_path)
        if paths:
            self.image_storage.delete_images(paths)

    def delete_asset(self, asset_id: str, delete_dropbox: bool = False) -> DeleteResult:
        asset = self.repo.get_asset(asset_id)
        if asset is None:
            raise ValueError(f"Asset {asset_id!r} not found")
        moments = self.repo.list_moments(asset_id)

        deleted_dbx = False
        if delete_dropbox:
            deleted_dbx = self.dropbox.delete(asset.dropbox_path)

        self._cleanup_asset_images(asset, moments)
        deleted_lib = self.repo.delete_asset(asset_id)

        if asset.ig_shortcode:
            if delete_dropbox:
                self.repo.delete_ig_reel(asset.ig_shortcode)
            else:
                self.repo.hide_ig_reel(asset.ig_shortcode)

        return DeleteResult(
            deleted_from_library=deleted_lib,
            deleted_from_dropbox=deleted_dbx,
            dropbox_path=asset.dropbox_path,
            asset_id=asset_id,
            shortcode=asset.ig_shortcode,
        )

    def delete_reel(self, shortcode: str, delete_dropbox: bool = False) -> DeleteResult:
        existing = self.repo.get_asset_by_shortcode(shortcode)
        if existing is not None:
            return self.delete_asset(existing.id, delete_dropbox=delete_dropbox)

        reel = self.repo.get_ig_reel_detail(shortcode)
        if reel is None:
            raise ValueError(f"Instagram reel {shortcode!r} not found")

        dbx_path = reel.get("dropbox_path")
        deleted_dbx = False
        if delete_dropbox:
            if dbx_path:
                deleted_dbx = self.dropbox.delete(str(dbx_path))
            self.repo.delete_ig_reel(shortcode)
        else:
            self.repo.hide_ig_reel(shortcode)

        return DeleteResult(
            deleted_from_library=True,
            deleted_from_dropbox=deleted_dbx,
            dropbox_path=str(dbx_path) if dbx_path else None,
            shortcode=shortcode,
        )

    def delete_dropbox_file(self, rel_path: str, delete_dropbox: bool = False) -> DeleteResult:
        norm = normalize_ig_ref_path(rel_path)
        canonical = f"Instagram Reference/{norm}"
        existing = self.repo.get_asset_by_dropbox_path(canonical) or self.repo.get_asset_by_dropbox_path(norm)
        if existing is not None:
            return self.delete_asset(existing.id, delete_dropbox=delete_dropbox)

        deleted_dbx = False
        if delete_dropbox:
            deleted_dbx = self.dropbox.delete(canonical)
        return DeleteResult(
            deleted_from_library=False,
            deleted_from_dropbox=deleted_dbx,
            dropbox_path=canonical,
        )


def build_service(settings: Optional[Settings] = None) -> TasteStudioService:
    """Build a live TasteStudioService wired to Supabase, Dropbox, OpenAI, and Gemini."""
    from supabase import create_client

    cfg = settings or get_settings()
    if not (cfg.supabase_url and cfg.supabase_service_role_key):
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required")

    base_supabase_url = cfg.supabase_url.strip().rstrip("/")
    if base_supabase_url.endswith("/rest/v1"):
        base_supabase_url = base_supabase_url[: -len("/rest/v1")]
    sb_client = create_client(base_supabase_url, cfg.supabase_service_role_key)
    repo = SupabaseTasteRepository(sb_client)
    image_storage = LiveSupabaseImageStorage(
        sb_client,
        bucket=cfg.supabase_storage_bucket,
        ttl_seconds=cfg.signed_url_ttl_seconds,
    )

    dropbox: DropboxMediaStorage
    if cfg.dropbox_mode == "api":
        dropbox = DropboxAPIMediaStorage(
            app_key=cfg.dropbox_app_key,
            app_secret=cfg.dropbox_app_secret,
            refresh_token=cfg.dropbox_refresh_token,
            root_path=cfg.dropbox_root_path,
        )
    else:
        dropbox = LocalDropboxMediaStorage(local_root=cfg.dropbox_local_root)

    text_embedder = (
        OpenAITextEmbedder(api_key=cfg.openai_api_key, model=cfg.openai_embedding_model)
        if cfg.openai_api_key
        else None
    )
    visual_embedder = (
        GeminiMultimodalEmbedder(
            api_key=cfg.gemini_api_key,
            model=cfg.gemini_embedding_model,
            output_dimensionality=cfg.gemini_embedding_dims,
        )
        if cfg.gemini_api_key
        else None
    )
    transcriber = (
        OpenAIWhisperTranscriber(api_key=cfg.openai_api_key, model=cfg.openai_whisper_model)
        if cfg.openai_api_key
        else None
    )
    analyzer = (
        OpenAITasteAnalyzer(
            api_key=cfg.openai_api_key,
            vision_model=cfg.openai_vision_model,
            profile_model=cfg.openai_profile_model,
        )
        if cfg.openai_api_key
        else None
    )

    return TasteStudioService(
        repo=repo,
        dropbox=dropbox,
        image_storage=image_storage,
        text_embedder=text_embedder,
        visual_embedder=visual_embedder,
        transcriber=transcriber,
        analyzer=analyzer,
        settings=cfg,
    )
