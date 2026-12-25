"""Shared offline fakes and synthetic FFmpeg media fixtures for Taste Studio tests."""

import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pytest

from taste_studio.schemas import (
    AssetRecord,
    CreatorCount,
    ExportRecord,
    MatchedMomentRecord,
    MomentDraftInput,
    MomentRecord,
    ReelBrowseItem,
    TasteProfileRecord,
    TasteRule,
    TranscriptSegment,
    VisualBreakdown,
    VoiceTranscribeResponse,
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@pytest.fixture(scope="session")
def sample_video_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Generate a tiny 3-second 360x640 vertical MP4 with a hard scene change at 1.5s + sine audio."""
    out_dir = tmp_path_factory.mktemp("media")
    out_file = out_dir / "sample_reel.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x1e3a8a:s=360x640:d=1.5:r=24",
            "-f",
            "lavfi",
            "-i",
            "color=c=0xf59e0b:s=360x640:d=1.5:r=24",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=3.0",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0[v]",
            "-map",
            "[v]",
            "-map",
            "2:a",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "ultrafast",
            "-c:a",
            "aac",
            "-shortest",
            str(out_file),
        ],
        check=True,
        capture_output=True,
    )
    return out_file


class FakeImageStorage:
    def __init__(self) -> None:
        self.files: Dict[str, bytes] = {}

    def upload_image(self, storage_path: str, data: bytes, content_type: str = "image/webp") -> str:
        clean = storage_path.strip().lstrip("/")
        self.files[clean] = data
        return clean

    def create_signed_url(self, storage_path: Optional[str]) -> Optional[str]:
        if not storage_path:
            return None
        return f"https://signed.example/{storage_path.lstrip('/')}"

    def create_signed_urls(self, storage_paths: List[str]) -> Dict[str, str]:
        return {p: f"https://signed.example/{p.lstrip('/')}" for p in storage_paths if p}

    def delete_images(self, storage_paths: List[str]) -> None:
        for p in storage_paths:
            self.files.pop(p.lstrip("/"), None)


class FakeTextEmbedder:
    def __init__(self, dims: int = 1536) -> None:
        self.dims = dims
        self.calls: List[str] = []

    def embed_text(self, text: str) -> List[float]:
        self.calls.append(text)
        return [0.01] * self.dims


class FakeVisualEmbedder:
    def __init__(self, dims: int = 1024) -> None:
        self.dims = dims
        self.image_calls = 0
        self.text_calls: List[str] = []

    def embed_image(
        self, image_bytes: bytes, mime_type: str = "image/jpeg", hint_text: Optional[str] = None
    ) -> List[float]:
        self.image_calls += 1
        return [0.02] * self.dims

    def embed_text_for_visual(self, text: str) -> List[float]:
        self.text_calls.append(text)
        return [0.03] * self.dims


class FakeTranscriber:
    def __init__(self, text: str = "Love how clean the beat drop feels here.") -> None:
        self.text = text

    def transcribe(
        self, audio_bytes: bytes, filename: str = "audio.webm"
    ) -> Tuple[List[TranscriptSegment], VoiceTranscribeResponse]:
        segs = [
            TranscriptSegment(start=0.0, end=1.5, text="First spoken line"),
            TranscriptSegment(start=1.5, end=3.0, text="Second spoken line"),
        ]
        return segs, VoiceTranscribeResponse(text=self.text, language="en", duration_seconds=3.0)


class FakeAnalyzer:
    def analyze_moment_visual(
        self,
        strip_jpeg: bytes,
        note_text: str,
        transcript_excerpt: str,
        user_aspects: Sequence[str],
    ) -> VisualBreakdown:
        return VisualBreakdown(
            visual_summary="High-contrast color shift from deep blue to warm amber.",
            caption_style="minimal centered sans",
            framing="vertical 9:16",
            lighting_color="cool to warm cut",
            pacing_edit="hard cut at 1.5s",
            audio_cue="beat sync",
            suggested_aspects=["color", "transition"],
        )

    def synthesize_taste_profile(
        self, moments_payload: Sequence[Dict[str, Any]], scope: str = "all"
    ) -> Tuple[str, List[TasteRule]]:
        first_id = str(moments_payload[0]["id"]) if moments_payload else ""
        return (
            "## Taste Summary\n- Prefers crisp color transitions and minimal captions.",
            [
                TasteRule(
                    category="edit",
                    rule="Cut sharply on color and energy shifts.",
                    evidence="Observed across saved moments.",
                    example_moment_ids=[first_id] if first_id else [],
                )
            ],
        )


class InMemoryTasteRepository:
    def __init__(self) -> None:
        self.assets: Dict[str, AssetRecord] = {}
        self.moments: Dict[str, MomentRecord] = {}
        self.moment_vectors: Dict[str, Tuple[Optional[List[float]], Optional[List[float]]]] = {}
        self.exports: Dict[str, ExportRecord] = {}
        self.profiles: List[TasteProfileRecord] = []
        self.ig_reels: Dict[str, Dict[str, Any]] = {}
        self.hidden_reels: set[str] = set()
        self.owner_user: Optional[Dict[str, Any]] = None

    def list_assets(
        self,
        review_status: Optional[str] = None,
        media_type: Optional[str] = None,
        aspect: Optional[str] = None,
        q: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[AssetRecord]:
        items = list(self.assets.values())
        if review_status:
            items = [a for a in items if a.review_status == review_status]
        if media_type:
            items = [a for a in items if a.media_type == media_type]
        if aspect:
            aids = {m.asset_id for m in self.moments.values() if aspect in m.aspects}
            items = [a for a in items if a.id in aids]
        if q:
            ql = q.lower()
            items = [a for a in items if ql in a.title.lower() or ql in (a.creator_handle or "").lower()]
        for a in items:
            a.moment_count = sum(1 for m in self.moments.values() if m.asset_id == a.id)
        return items[offset : offset + limit]

    def get_asset(self, asset_id: str) -> Optional[AssetRecord]:
        a = self.assets.get(asset_id)
        if a:
            a.moment_count = sum(1 for m in self.moments.values() if m.asset_id == a.id)
        return a

    def get_asset_by_shortcode(self, shortcode: str) -> Optional[AssetRecord]:
        for a in self.assets.values():
            if a.ig_shortcode == shortcode:
                return self.get_asset(a.id)
        return None

    def get_asset_by_dropbox_path(self, dropbox_path: str) -> Optional[AssetRecord]:
        for a in self.assets.values():
            if a.dropbox_path == dropbox_path:
                return self.get_asset(a.id)
        return None

    def get_assets_by_dropbox_paths(self, dropbox_paths: Sequence[str]) -> Dict[str, AssetRecord]:
        wanted = set(dropbox_paths)
        return {a.dropbox_path: a for a in self.assets.values() if a.dropbox_path in wanted}

    def create_asset(self, payload: Dict[str, Any]) -> AssetRecord:
        aid = payload.get("id") or str(uuid.uuid4())
        segs = [TranscriptSegment.model_validate(s) for s in payload.get("transcript_segments", [])]
        rec = AssetRecord(
            id=aid,
            source_type=payload["source_type"],
            ig_shortcode=payload.get("ig_shortcode"),
            media_type=payload["media_type"],
            title=payload["title"],
            creator_handle=payload.get("creator_handle"),
            dropbox_path=payload["dropbox_path"],
            content_hash=payload.get("content_hash"),
            thumbnail_storage_path=payload.get("thumbnail_storage_path"),
            duration_seconds=payload.get("duration_seconds"),
            width=payload.get("width"),
            height=payload.get("height"),
            transcript_segments=segs,
            scene_cuts=list(payload.get("scene_cuts") or []),
            overall_note=payload.get("overall_note") or "",
            review_status=payload.get("review_status") or "unreviewed",
            created_at=_now(),
            updated_at=_now(),
        )
        self.assets[aid] = rec
        return rec

    def update_asset(self, asset_id: str, fields: Dict[str, Any]) -> AssetRecord:
        rec = self.assets[asset_id]
        data = rec.model_dump()
        for k, v in fields.items():
            if k in data:
                data[k] = v
        data["updated_at"] = _now()
        updated = AssetRecord.model_validate(data)
        updated.moment_count = sum(1 for m in self.moments.values() if m.asset_id == asset_id)
        self.assets[asset_id] = updated
        return updated

    def list_moments(self, asset_id: str) -> List[MomentRecord]:
        return sorted(
            [m for m in self.moments.values() if m.asset_id == asset_id],
            key=lambda m: m.start_seconds,
        )

    def get_moment(self, moment_id: str) -> Optional[MomentRecord]:
        return self.moments.get(moment_id)

    def get_moment_visual_embedding(self, moment_id: str) -> Optional[List[float]]:
        vecs = self.moment_vectors.get(moment_id)
        return vecs[0] if vecs else None

    def save_review_batch(
        self,
        asset_id: str,
        overall_note: str,
        moments: Sequence[MomentDraftInput],
        delete_moment_ids: Sequence[str],
    ) -> Tuple[AssetRecord, List[MomentRecord], int, int]:
        deleted = 0
        for mid in delete_moment_ids:
            if mid in self.moments and self.moments[mid].asset_id == asset_id:
                del self.moments[mid]
                self.moment_vectors.pop(mid, None)
                deleted += 1

        queued = 0
        for d in moments:
            if d.id and d.id in self.moments:
                prev = self.moments[d.id]
                updated = prev.model_copy(
                    update={
                        "start_seconds": d.start_seconds,
                        "end_seconds": d.end_seconds,
                        "pause_seconds": d.pause_seconds,
                        "pin_x": d.pin_x,
                        "pin_y": d.pin_y,
                        "note_text": d.note_text,
                        "voice_transcript": d.voice_transcript,
                        "aspects": list(d.aspects),
                        "transcript_excerpt": d.transcript_excerpt,
                        "indexing_status": "pending",
                        "updated_at": _now(),
                    }
                )
                self.moments[d.id] = updated
                queued += 1
            else:
                mid = str(uuid.uuid4())
                self.moments[mid] = MomentRecord(
                    id=mid,
                    asset_id=asset_id,
                    start_seconds=d.start_seconds,
                    end_seconds=d.end_seconds,
                    pause_seconds=d.pause_seconds,
                    pin_x=d.pin_x,
                    pin_y=d.pin_y,
                    note_text=d.note_text,
                    voice_transcript=d.voice_transcript,
                    aspects=list(d.aspects),
                    transcript_excerpt=d.transcript_excerpt,
                    indexing_status="pending",
                    created_at=_now(),
                    updated_at=_now(),
                )
                queued += 1

        asset = self.update_asset(
            asset_id,
            {
                "overall_note": overall_note,
                "review_status": "indexing" if queued > 0 else "indexed",
                "reviewed_at": _now(),
            },
        )
        return asset, self.list_moments(asset_id), deleted, queued

    def update_moment(self, moment_id: str, fields: Dict[str, Any]) -> MomentRecord:
        prev = self.moments[moment_id]
        v_vec = fields.get("visual_embedding")
        t_vec = fields.get("taste_embedding")
        if v_vec is not None or t_vec is not None:
            old_v, old_t = self.moment_vectors.get(moment_id, (None, None))
            self.moment_vectors[moment_id] = (v_vec if v_vec is not None else old_v, t_vec if t_vec is not None else old_t)
        data = prev.model_dump()
        for k, v in fields.items():
            if k in data:
                data[k] = v
        data["updated_at"] = _now()
        updated = MomentRecord.model_validate(data)
        self.moments[moment_id] = updated
        return updated

    def match_moments(
        self,
        taste_embedding: Optional[List[float]] = None,
        visual_embedding: Optional[List[float]] = None,
        aspects: Optional[List[str]] = None,
        media_type: Optional[str] = None,
        asset_id: Optional[str] = None,
        taste_weight: float = 0.6,
        visual_weight: float = 0.4,
        match_count: int = 20,
    ) -> List[MatchedMomentRecord]:
        results: List[MatchedMomentRecord] = []
        asp_set = set(aspects or [])
        for m in self.moments.values():
            a = self.assets.get(m.asset_id)
            if not a:
                continue
            if asp_set and not (asp_set & set(m.aspects)):
                continue
            if media_type and a.media_type != media_type:
                continue
            if asset_id and m.asset_id != asset_id:
                continue
            t_sim = 0.91 if taste_embedding is not None else None
            v_sim = 0.87 if visual_embedding is not None else None
            if t_sim is not None and v_sim is not None:
                sim = (taste_weight * t_sim + visual_weight * v_sim) / (taste_weight + visual_weight)
            else:
                sim = t_sim if t_sim is not None else (v_sim if v_sim is not None else 1.0)
            results.append(
                MatchedMomentRecord(
                    id=m.id,
                    asset_id=m.asset_id,
                    asset_title=a.title,
                    asset_media_type=a.media_type,
                    creator_handle=a.creator_handle,
                    ig_shortcode=a.ig_shortcode,
                    dropbox_path=a.dropbox_path,
                    start_seconds=m.start_seconds,
                    end_seconds=m.end_seconds,
                    pause_seconds=m.pause_seconds,
                    pin_x=m.pin_x,
                    pin_y=m.pin_y,
                    note_text=m.note_text,
                    voice_transcript=m.voice_transcript,
                    aspects=m.aspects,
                    transcript_excerpt=m.transcript_excerpt,
                    ai_visual_breakdown=m.ai_visual_breakdown,
                    keyframe_storage_path=m.keyframe_storage_path,
                    exported_dropbox_path=m.exported_dropbox_path,
                    indexing_status=m.indexing_status,
                    created_at=m.created_at,
                    taste_similarity=t_sim,
                    visual_similarity=v_sim,
                    similarity=sim,
                )
            )
        return results[:match_count]

    def list_ig_reels(
        self,
        creator_handle: Optional[str] = None,
        q: Optional[str] = None,
        visual_format: Optional[str] = None,
        sort_by: str = "outlier_ratio",
        limit: int = 40,
        offset: int = 0,
    ) -> List[ReelBrowseItem]:
        rows = [r for sc, r in self.ig_reels.items() if sc not in self.hidden_reels]
        if creator_handle:
            rows = [r for r in rows if r["creator_handle"] == creator_handle]
        return [
            ReelBrowseItem(
                shortcode=r["shortcode"],
                creator_handle=r["creator_handle"],
                url=r["url"],
                views=int(r.get("views") or 0),
                duration_seconds=r.get("duration_seconds"),
                outlier_ratio=r.get("outlier_ratio"),
                caption=r.get("caption") or "",
                dropbox_path=r.get("dropbox_path"),
            )
            for r in rows[offset : offset + limit]
        ]

    def list_ig_creators(self, limit: int = 100) -> List[CreatorCount]:
        counts: Dict[str, int] = {}
        for r in self.ig_reels.values():
            h = r["creator_handle"]
            counts[h] = counts.get(h, 0) + 1
        return [CreatorCount(handle=h, reel_count=c) for h, c in sorted(counts.items())][:limit]

    def get_ig_reel_detail(self, shortcode: str) -> Optional[Dict[str, Any]]:
        return self.ig_reels.get(shortcode)

    def create_export(self, payload: Dict[str, Any]) -> ExportRecord:
        eid = str(uuid.uuid4())
        rec = ExportRecord(id=eid, created_at=_now(), **payload)
        self.exports[eid] = rec
        return rec

    def list_exports(self, asset_id: Optional[str] = None, limit: int = 100) -> List[ExportRecord]:
        items = list(self.exports.values())
        if asset_id:
            items = [e for e in items if e.asset_id == asset_id]
        return items[:limit]

    def get_export(self, export_id: str) -> Optional[ExportRecord]:
        return self.exports.get(export_id)

    def create_taste_profile(self, payload: Dict[str, Any]) -> TasteProfileRecord:
        rec = TasteProfileRecord(
            id=str(uuid.uuid4()),
            scope=payload.get("scope", "all"),
            summary_md=payload["summary_md"],
            rules=[TasteRule.model_validate(r) for r in payload.get("rules", [])],
            moment_count=int(payload.get("moment_count", 0)),
            model_used=payload.get("model_used"),
            created_at=_now(),
        )
        self.profiles.append(rec)
        return rec

    def get_latest_taste_profile(self, scope: str = "all") -> Optional[TasteProfileRecord]:
        matches = [p for p in self.profiles if p.scope == scope]
        return matches[-1] if matches else None

    def list_all_indexed_moments(self, scope: str = "all", limit: int = 250) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for m in self.moments.values():
            if m.indexing_status != "indexed":
                continue
            if scope != "all" and scope not in m.aspects:
                continue
            out.append(m.model_dump())
        return out[:limit]

    def get_owner_user(self) -> Optional[Dict[str, Any]]:
        return self.owner_user

    def delete_asset(self, asset_id: str) -> bool:
        if asset_id not in self.assets:
            return False
        del self.assets[asset_id]
        for mid in [k for k, m in self.moments.items() if m.asset_id == asset_id]:
            del self.moments[mid]
            self.moment_vectors.pop(mid, None)
        return True

    def hide_ig_reel(self, shortcode: str) -> None:
        self.hidden_reels.add(shortcode)

    def delete_ig_reel(self, shortcode: str) -> bool:
        return self.ig_reels.pop(shortcode, None) is not None

    def create_owner_user(self, username: str, password_salt: str, password_hash: str) -> Dict[str, Any]:
        if self.owner_user is not None:
            raise ValueError("Owner already exists")
        self.owner_user = {
            "username": username,
            "password_salt": password_salt,
            "password_hash": password_hash,
            "created_at": _now(),
            "updated_at": _now(),
        }
        return self.owner_user

    def delete_asset(self, asset_id: str) -> bool:
        if asset_id not in self.assets:
            return False
        del self.assets[asset_id]
        for mid in [k for k, m in self.moments.items() if m.asset_id == asset_id]:
            del self.moments[mid]
            self.moment_vectors.pop(mid, None)
        return True

    def hide_ig_reel(self, shortcode: str) -> None:
        self.hidden_reels.add(shortcode)

    def delete_ig_reel(self, shortcode: str) -> bool:
        return self.ig_reels.pop(shortcode, None) is not None
