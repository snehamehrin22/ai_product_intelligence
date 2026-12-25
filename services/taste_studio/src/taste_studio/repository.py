"""Supabase repository (and Protocol) for Taste Studio tables and existing ig_reels views."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Protocol, Sequence, Tuple

from .schemas import (
    AssetRecord,
    CreatorCount,
    ExportRecord,
    MatchedMomentRecord,
    MomentDraftInput,
    MomentRecord,
    ReelBrowseItem,
    TasteProfileRecord,
    TranscriptSegment,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _format_vector(vec: Optional[Sequence[float]]) -> Optional[str]:
    if vec is None:
        return None
    return "[" + ",".join(f"{float(v):.8f}" for v in vec) + "]"


def _row_to_asset(row: Dict[str, Any], moment_count: int = 0) -> AssetRecord:
    raw_segs = row.get("transcript_segments") or []
    segs = [TranscriptSegment.model_validate(s) for s in raw_segs if isinstance(s, dict)]
    cuts = [float(c) for c in (row.get("scene_cuts") or [])]
    return AssetRecord(
        id=str(row["id"]),
        source_type=row["source_type"],
        ig_shortcode=row.get("ig_shortcode"),
        media_type=row["media_type"],
        title=row["title"],
        creator_handle=row.get("creator_handle"),
        dropbox_path=row["dropbox_path"],
        content_hash=row.get("content_hash"),
        thumbnail_storage_path=row.get("thumbnail_storage_path"),
        duration_seconds=row.get("duration_seconds"),
        width=row.get("width"),
        height=row.get("height"),
        transcript_segments=segs,
        scene_cuts=cuts,
        overall_note=row.get("overall_note") or "",
        review_status=row.get("review_status") or "unreviewed",
        review_error=row.get("review_error"),
        moment_count=moment_count,
        created_at=row.get("created_at"),
        updated_at=row.get("updated_at"),
        reviewed_at=row.get("reviewed_at"),
    )


def _row_to_moment(row: Dict[str, Any]) -> MomentRecord:
    return MomentRecord(
        id=str(row["id"]),
        asset_id=str(row["asset_id"]),
        start_seconds=float(row.get("start_seconds") or 0.0),
        end_seconds=float(row.get("end_seconds") or 0.0),
        pause_seconds=float(row.get("pause_seconds") or 0.0),
        pin_x=float(row["pin_x"]) if row.get("pin_x") is not None else None,
        pin_y=float(row["pin_y"]) if row.get("pin_y") is not None else None,
        note_text=row.get("note_text") or "",
        voice_transcript=row.get("voice_transcript"),
        aspects=list(row.get("aspects") or []),
        transcript_excerpt=row.get("transcript_excerpt") or "",
        ai_visual_breakdown=dict(row.get("ai_visual_breakdown") or {}),
        keyframe_storage_path=row.get("keyframe_storage_path"),
        strip_storage_path=row.get("strip_storage_path"),
        exported_dropbox_path=row.get("exported_dropbox_path"),
        indexing_status=row.get("indexing_status") or "pending",
        indexing_error=row.get("indexing_error"),
        created_at=row.get("created_at"),
        updated_at=row.get("updated_at"),
    )


def _row_to_export(row: Dict[str, Any]) -> ExportRecord:
    return ExportRecord(
        id=str(row["id"]),
        moment_id=str(row["moment_id"]) if row.get("moment_id") else None,
        asset_id=str(row["asset_id"]),
        export_format=row["export_format"],
        primary_aspect=row.get("primary_aspect") or "general",
        dropbox_path=row["dropbox_path"],
        sidecar_dropbox_path=row.get("sidecar_dropbox_path"),
        file_size_bytes=row.get("file_size_bytes"),
        created_at=row.get("created_at"),
    )


def _row_to_profile(row: Dict[str, Any]) -> TasteProfileRecord:
    return TasteProfileRecord(
        id=str(row["id"]),
        scope=row.get("scope") or "all",
        summary_md=row.get("summary_md") or "",
        rules=list(row.get("rules") or []),
        moment_count=int(row.get("moment_count") or 0),
        model_used=row.get("model_used"),
        created_at=row.get("created_at"),
    )


class TasteRepository(Protocol):
    def list_assets(
        self,
        review_status: Optional[str] = None,
        media_type: Optional[str] = None,
        aspect: Optional[str] = None,
        q: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[AssetRecord]: ...
    def get_asset(self, asset_id: str) -> Optional[AssetRecord]: ...
    def get_asset_by_shortcode(self, shortcode: str) -> Optional[AssetRecord]: ...
    def get_asset_by_dropbox_path(self, dropbox_path: str) -> Optional[AssetRecord]: ...
    def create_asset(self, payload: Dict[str, Any]) -> AssetRecord: ...
    def update_asset(self, asset_id: str, fields: Dict[str, Any]) -> AssetRecord: ...
    def list_moments(self, asset_id: str) -> List[MomentRecord]: ...
    def get_moment(self, moment_id: str) -> Optional[MomentRecord]: ...
    def get_moment_visual_embedding(self, moment_id: str) -> Optional[List[float]]: ...
    def save_review_batch(
        self,
        asset_id: str,
        overall_note: str,
        moments: Sequence[MomentDraftInput],
        delete_moment_ids: Sequence[str],
    ) -> Tuple[AssetRecord, List[MomentRecord], int, int]: ...
    def update_moment(self, moment_id: str, fields: Dict[str, Any]) -> MomentRecord: ...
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
    ) -> List[MatchedMomentRecord]: ...
    def list_ig_reels(
        self,
        creator_handle: Optional[str] = None,
        q: Optional[str] = None,
        visual_format: Optional[str] = None,
        sort_by: str = "outlier_ratio",
        limit: int = 40,
        offset: int = 0,
    ) -> List[ReelBrowseItem]: ...
    def list_ig_creators(self, limit: int = 100) -> List[CreatorCount]: ...
    def get_ig_reel_detail(self, shortcode: str) -> Optional[Dict[str, Any]]: ...
    def get_assets_by_dropbox_paths(self, dropbox_paths: Sequence[str]) -> Dict[str, AssetRecord]: ...
    def create_export(self, payload: Dict[str, Any]) -> ExportRecord: ...
    def list_exports(self, asset_id: Optional[str] = None, limit: int = 100) -> List[ExportRecord]: ...
    def get_export(self, export_id: str) -> Optional[ExportRecord]: ...
    def create_taste_profile(self, payload: Dict[str, Any]) -> TasteProfileRecord: ...
    def get_latest_taste_profile(self, scope: str = "all") -> Optional[TasteProfileRecord]: ...
    def list_all_indexed_moments(self, scope: str = "all", limit: int = 250) -> List[Dict[str, Any]]: ...
    def get_owner_user(self) -> Optional[Dict[str, Any]]: ...
    def create_owner_user(self, username: str, password_salt: str, password_hash: str) -> Dict[str, Any]: ...
    def delete_asset(self, asset_id: str) -> bool: ...
    def hide_ig_reel(self, shortcode: str) -> None: ...
    def delete_ig_reel(self, shortcode: str) -> bool: ...


_ASSET_COLS = (
    "id,source_type,ig_shortcode,media_type,title,creator_handle,dropbox_path,"
    "content_hash,thumbnail_storage_path,duration_seconds,width,height,"
    "transcript_segments,scene_cuts,overall_note,review_status,review_error,"
    "created_at,updated_at,reviewed_at"
)

_MOMENT_COLS = (
    "id,asset_id,start_seconds,end_seconds,pause_seconds,pin_x,pin_y,"
    "note_text,voice_transcript,aspects,transcript_excerpt,ai_visual_breakdown,"
    "keyframe_storage_path,strip_storage_path,exported_dropbox_path,"
    "indexing_status,indexing_error,created_at,updated_at"
)


class SupabaseTasteRepository:
    """Live Supabase implementation of TasteRepository."""

    def __init__(self, client: object) -> None:
        self._client = client

    def _moment_counts_for_assets(self, asset_ids: Sequence[str]) -> Dict[str, int]:
        if not asset_ids:
            return {}
        res = (
            self._client.table("ts_moments")  # type: ignore[attr-defined]
            .select("asset_id")
            .in_("asset_id", list(asset_ids))
            .execute()
        )
        counts: Dict[str, int] = {}
        for row in res.data or []:
            aid = str(row["asset_id"])
            counts[aid] = counts.get(aid, 0) + 1
        return counts

    def list_assets(
        self,
        review_status: Optional[str] = None,
        media_type: Optional[str] = None,
        aspect: Optional[str] = None,
        q: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[AssetRecord]:
        filtered_asset_ids: Optional[set[str]] = None
        if aspect:
            mres = (
                self._client.table("ts_moments")  # type: ignore[attr-defined]
                .select("asset_id")
                .contains("aspects", [aspect.strip().lower()])
                .execute()
            )
            filtered_asset_ids = {str(r["asset_id"]) for r in (mres.data or [])}
            if not filtered_asset_ids:
                return []

        query = self._client.table("ts_assets").select(_ASSET_COLS)  # type: ignore[attr-defined]
        if review_status:
            query = query.eq("review_status", review_status)
        if media_type:
            query = query.eq("media_type", media_type)
        if filtered_asset_ids is not None:
            query = query.in_("id", list(filtered_asset_ids))
        if q and q.strip():
            term = q.strip().replace(",", " ")
            query = query.or_(f"title.ilike.%{term}%,creator_handle.ilike.%{term}%,overall_note.ilike.%{term}%")
        res = query.order("updated_at", desc=True).range(offset, offset + limit - 1).execute()
        rows = list(res.data or [])
        counts = self._moment_counts_for_assets([str(r["id"]) for r in rows])
        return [_row_to_asset(r, counts.get(str(r["id"]), 0)) for r in rows]

    def get_asset(self, asset_id: str) -> Optional[AssetRecord]:
        res = (
            self._client.table("ts_assets")  # type: ignore[attr-defined]
            .select(_ASSET_COLS)
            .eq("id", asset_id)
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        row = res.data[0]
        counts = self._moment_counts_for_assets([asset_id])
        return _row_to_asset(row, counts.get(asset_id, 0))

    def get_asset_by_shortcode(self, shortcode: str) -> Optional[AssetRecord]:
        res = (
            self._client.table("ts_assets")  # type: ignore[attr-defined]
            .select(_ASSET_COLS)
            .eq("ig_shortcode", shortcode)
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        row = res.data[0]
        counts = self._moment_counts_for_assets([str(row["id"])])
        return _row_to_asset(row, counts.get(str(row["id"]), 0))

    def get_asset_by_dropbox_path(self, dropbox_path: str) -> Optional[AssetRecord]:
        res = (
            self._client.table("ts_assets")  # type: ignore[attr-defined]
            .select(_ASSET_COLS)
            .eq("dropbox_path", dropbox_path)
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        row = res.data[0]
        counts = self._moment_counts_for_assets([str(row["id"])])
        return _row_to_asset(row, counts.get(str(row["id"]), 0))

    def get_assets_by_dropbox_paths(self, dropbox_paths: Sequence[str]) -> Dict[str, AssetRecord]:
        if not dropbox_paths:
            return {}
        res = (
            self._client.table("ts_assets")  # type: ignore[attr-defined]
            .select(_ASSET_COLS)
            .in_("dropbox_path", list(dropbox_paths))
            .execute()
        )
        rows = list(res.data or [])
        counts = self._moment_counts_for_assets([str(r["id"]) for r in rows])
        return {r["dropbox_path"]: _row_to_asset(r, counts.get(str(r["id"]), 0)) for r in rows}

    def create_asset(self, payload: Dict[str, Any]) -> AssetRecord:
        body = dict(payload)
        body.setdefault("updated_at", _utc_now_iso())
        res = self._client.table("ts_assets").insert(body).execute()  # type: ignore[attr-defined]
        return _row_to_asset(res.data[0], 0)

    def update_asset(self, asset_id: str, fields: Dict[str, Any]) -> AssetRecord:
        body = dict(fields)
        if "visual_embedding" in body and isinstance(body["visual_embedding"], list):
            body["visual_embedding"] = _format_vector(body["visual_embedding"])
        if "taste_embedding" in body and isinstance(body["taste_embedding"], list):
            body["taste_embedding"] = _format_vector(body["taste_embedding"])
        body["updated_at"] = _utc_now_iso()
        res = (
            self._client.table("ts_assets")  # type: ignore[attr-defined]
            .update(body)
            .eq("id", asset_id)
            .execute()
        )
        if not res.data:
            raise ValueError(f"Asset {asset_id!r} not found")
        counts = self._moment_counts_for_assets([asset_id])
        return _row_to_asset(res.data[0], counts.get(asset_id, 0))

    def list_moments(self, asset_id: str) -> List[MomentRecord]:
        res = (
            self._client.table("ts_moments")  # type: ignore[attr-defined]
            .select(_MOMENT_COLS)
            .eq("asset_id", asset_id)
            .order("start_seconds", desc=False)
            .execute()
        )
        return [_row_to_moment(r) for r in (res.data or [])]

    def get_moment(self, moment_id: str) -> Optional[MomentRecord]:
        res = (
            self._client.table("ts_moments")  # type: ignore[attr-defined]
            .select(_MOMENT_COLS)
            .eq("id", moment_id)
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        return _row_to_moment(res.data[0])

    def get_moment_visual_embedding(self, moment_id: str) -> Optional[List[float]]:
        res = (
            self._client.table("ts_moments")  # type: ignore[attr-defined]
            .select("visual_embedding")
            .eq("id", moment_id)
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        raw = res.data[0].get("visual_embedding")
        if raw is None:
            return None
        if isinstance(raw, list):
            return [float(x) for x in raw]
        if isinstance(raw, str):
            stripped = raw.strip().strip("[]")
            if not stripped:
                return None
            return [float(x) for x in stripped.split(",")]
        return None

    def save_review_batch(
        self,
        asset_id: str,
        overall_note: str,
        moments: Sequence[MomentDraftInput],
        delete_moment_ids: Sequence[str],
    ) -> Tuple[AssetRecord, List[MomentRecord], int, int]:
        existing = {m.id: m for m in self.list_moments(asset_id)}
        now = _utc_now_iso()

        deleted_count = 0
        valid_delete_ids = [mid for mid in delete_moment_ids if mid in existing]
        if valid_delete_ids:
            self._client.table("ts_moments").delete().eq("asset_id", asset_id).in_("id", valid_delete_ids).execute()  # type: ignore[attr-defined]
            deleted_count = len(valid_delete_ids)

        queued_for_indexing = 0
        for draft in moments:
            if draft.id and draft.id in existing:
                prev = existing[draft.id]
                changed = (
                    abs(prev.start_seconds - draft.start_seconds) > 0.05
                    or abs(prev.end_seconds - draft.end_seconds) > 0.05
                    or prev.note_text != draft.note_text
                    or (prev.voice_transcript or "") != (draft.voice_transcript or "")
                    or prev.aspects != draft.aspects
                    or prev.pin_x != draft.pin_x
                    or prev.pin_y != draft.pin_y
                )
                update_payload: Dict[str, Any] = {
                    "start_seconds": draft.start_seconds,
                    "end_seconds": draft.end_seconds,
                    "pause_seconds": draft.pause_seconds,
                    "pin_x": draft.pin_x,
                    "pin_y": draft.pin_y,
                    "note_text": draft.note_text,
                    "voice_transcript": draft.voice_transcript,
                    "aspects": draft.aspects,
                    "transcript_excerpt": draft.transcript_excerpt,
                    "updated_at": now,
                }
                if changed or prev.indexing_status != "indexed":
                    update_payload["indexing_status"] = "pending"
                    update_payload["indexing_error"] = None
                    queued_for_indexing += 1
                self._client.table("ts_moments").update(update_payload).eq("id", draft.id).eq("asset_id", asset_id).execute()  # type: ignore[attr-defined]
            else:
                insert_payload: Dict[str, Any] = {
                    "asset_id": asset_id,
                    "start_seconds": draft.start_seconds,
                    "end_seconds": draft.end_seconds,
                    "pause_seconds": draft.pause_seconds,
                    "pin_x": draft.pin_x,
                    "pin_y": draft.pin_y,
                    "note_text": draft.note_text,
                    "voice_transcript": draft.voice_transcript,
                    "aspects": draft.aspects,
                    "transcript_excerpt": draft.transcript_excerpt,
                    "indexing_status": "pending",
                    "updated_at": now,
                }
                self._client.table("ts_moments").insert(insert_payload).execute()  # type: ignore[attr-defined]
                queued_for_indexing += 1

        next_status = "indexing" if queued_for_indexing > 0 else ("indexed" if moments else "saved")
        asset = self.update_asset(
            asset_id,
            {
                "overall_note": overall_note,
                "review_status": next_status,
                "review_error": None,
                "reviewed_at": now,
            },
        )
        updated_moments = self.list_moments(asset_id)
        asset.moment_count = len(updated_moments)
        return asset, updated_moments, deleted_count, queued_for_indexing

    def update_moment(self, moment_id: str, fields: Dict[str, Any]) -> MomentRecord:
        body = dict(fields)
        if "visual_embedding" in body and isinstance(body["visual_embedding"], list):
            body["visual_embedding"] = _format_vector(body["visual_embedding"])
        if "taste_embedding" in body and isinstance(body["taste_embedding"], list):
            body["taste_embedding"] = _format_vector(body["taste_embedding"])
        body["updated_at"] = _utc_now_iso()
        res = (
            self._client.table("ts_moments")  # type: ignore[attr-defined]
            .update(body)
            .eq("id", moment_id)
            .execute()
        )
        if not res.data:
            raise ValueError(f"Moment {moment_id!r} not found")
        return _row_to_moment(res.data[0])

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
        params: Dict[str, Any] = {
            "query_taste_embedding": _format_vector(taste_embedding),
            "query_visual_embedding": _format_vector(visual_embedding),
            "p_aspects": aspects if aspects else None,
            "p_media_type": media_type or None,
            "p_asset_id": asset_id or None,
            "taste_weight": taste_weight,
            "visual_weight": visual_weight,
            "match_count": match_count,
        }
        res = self._client.rpc("match_taste_moments", params).execute()  # type: ignore[attr-defined]
        out: List[MatchedMomentRecord] = []
        for row in res.data or []:
            out.append(
                MatchedMomentRecord(
                    id=str(row["id"]),
                    asset_id=str(row["asset_id"]),
                    asset_title=row["asset_title"],
                    asset_media_type=row["asset_media_type"],
                    creator_handle=row.get("creator_handle"),
                    ig_shortcode=row.get("ig_shortcode"),
                    dropbox_path=row["dropbox_path"],
                    start_seconds=float(row.get("start_seconds") or 0.0),
                    end_seconds=float(row.get("end_seconds") or 0.0),
                    pause_seconds=float(row.get("pause_seconds") or 0.0),
                    pin_x=float(row["pin_x"]) if row.get("pin_x") is not None else None,
                    pin_y=float(row["pin_y"]) if row.get("pin_y") is not None else None,
                    note_text=row.get("note_text") or "",
                    voice_transcript=row.get("voice_transcript"),
                    aspects=list(row.get("aspects") or []),
                    transcript_excerpt=row.get("transcript_excerpt") or "",
                    ai_visual_breakdown=dict(row.get("ai_visual_breakdown") or {}),
                    keyframe_storage_path=row.get("keyframe_storage_path"),
                    exported_dropbox_path=row.get("exported_dropbox_path"),
                    indexing_status=row.get("indexing_status") or "indexed",
                    created_at=row.get("created_at"),
                    taste_similarity=float(row["taste_similarity"]) if row.get("taste_similarity") is not None else None,
                    visual_similarity=float(row["visual_similarity"]) if row.get("visual_similarity") is not None else None,
                    similarity=float(row.get("similarity") or 0.0),
                )
            )
        return out

    def list_ig_reels(
        self,
        creator_handle: Optional[str] = None,
        q: Optional[str] = None,
        visual_format: Optional[str] = None,
        sort_by: str = "outlier_ratio",
        limit: int = 40,
        offset: int = 0,
    ) -> List[ReelBrowseItem]:
        cols = (
            "shortcode,creator_handle,url,posted_at,views,likes,comments,duration_seconds,"
            "outlier_ratio,caption,dropbox_path,visual_format,audio_format,caption_style,"
            "avg_shot_seconds,cuts_per_minute,primary_pillar,reference_tier"
        )
        hidden_res = self._client.table("ts_hidden_reels").select("shortcode").execute()  # type: ignore[attr-defined]
        hidden_shortcodes = [str(r["shortcode"]) for r in (hidden_res.data or []) if r.get("shortcode")]
        query = self._client.table("ig_reference_library").select(cols)  # type: ignore[attr-defined]
        if hidden_shortcodes:
            query = query.not_.in_("shortcode", hidden_shortcodes)
        if creator_handle:
            query = query.eq("creator_handle", creator_handle.strip().lstrip("@").lower())
        if visual_format:
            query = query.eq("visual_format", visual_format)
        if q and q.strip():
            term = q.strip().replace(",", " ")
            query = query.or_(f"caption.ilike.%{term}%,script.ilike.%{term}%,creator_handle.ilike.%{term}%")

        order_col = {
            "outlier_ratio": "outlier_ratio",
            "views": "views",
            "recent": "posted_at",
        }.get(sort_by, "outlier_ratio")
        res = query.order(order_col, desc=True, nullsfirst=False).range(offset, offset + limit - 1).execute()
        rows = list(res.data or [])
        shortcodes = [str(r["shortcode"]) for r in rows]

        asset_by_sc: Dict[str, AssetRecord] = {}
        if shortcodes:
            ares = (
                self._client.table("ts_assets")  # type: ignore[attr-defined]
                .select(_ASSET_COLS)
                .in_("ig_shortcode", shortcodes)
                .execute()
            )
            arows = list(ares.data or [])
            counts = self._moment_counts_for_assets([str(a["id"]) for a in arows])
            for a in arows:
                sc = a.get("ig_shortcode")
                if sc:
                    asset_by_sc[str(sc)] = _row_to_asset(a, counts.get(str(a["id"]), 0))

        items: List[ReelBrowseItem] = []
        for r in rows:
            sc = str(r["shortcode"])
            linked = asset_by_sc.get(sc)
            items.append(
                ReelBrowseItem(
                    shortcode=sc,
                    creator_handle=r["creator_handle"],
                    url=r["url"],
                    posted_at=r.get("posted_at"),
                    views=int(r.get("views") or 0),
                    likes=r.get("likes"),
                    comments=r.get("comments"),
                    duration_seconds=r.get("duration_seconds"),
                    outlier_ratio=r.get("outlier_ratio"),
                    caption=r.get("caption") or "",
                    dropbox_path=r.get("dropbox_path"),
                    visual_format=r.get("visual_format"),
                    audio_format=r.get("audio_format"),
                    caption_style=r.get("caption_style"),
                    avg_shot_seconds=r.get("avg_shot_seconds"),
                    cuts_per_minute=r.get("cuts_per_minute"),
                    primary_pillar=r.get("primary_pillar"),
                    reference_tier=r.get("reference_tier"),
                    asset_id=linked.id if linked else None,
                    review_status=linked.review_status if linked else None,
                    moment_count=linked.moment_count if linked else 0,
                )
            )
        return items

    def list_ig_creators(self, limit: int = 100) -> List[CreatorCount]:
        res = (
            self._client.table("ig_reels")  # type: ignore[attr-defined]
            .select("creator_handle")
            .eq("status", "ingested")
            .execute()
        )
        counts: Dict[str, int] = {}
        for r in res.data or []:
            h = r.get("creator_handle")
            if h:
                counts[str(h)] = counts.get(str(h), 0) + 1
        sorted_items = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
        return [CreatorCount(handle=h, reel_count=c) for h, c in sorted_items]

    def get_ig_reel_detail(self, shortcode: str) -> Optional[Dict[str, Any]]:
        res = (
            self._client.table("ig_reference_library")  # type: ignore[attr-defined]
            .select("*")
            .eq("shortcode", shortcode)
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        row = dict(res.data[0])
        raw_res = (
            self._client.table("ig_reels")  # type: ignore[attr-defined]
            .select("transcript_segments")
            .eq("shortcode", shortcode)
            .limit(1)
            .execute()
        )
        if raw_res.data:
            row["transcript_segments"] = raw_res.data[0].get("transcript_segments") or []
        return row

    def create_export(self, payload: Dict[str, Any]) -> ExportRecord:
        res = self._client.table("ts_exports").insert(payload).execute()  # type: ignore[attr-defined]
        return _row_to_export(res.data[0])

    def list_exports(self, asset_id: Optional[str] = None, limit: int = 100) -> List[ExportRecord]:
        query = self._client.table("ts_exports").select("*")  # type: ignore[attr-defined]
        if asset_id:
            query = query.eq("asset_id", asset_id)
        res = query.order("created_at", desc=True).limit(limit).execute()
        return [_row_to_export(r) for r in (res.data or [])]

    def get_export(self, export_id: str) -> Optional[ExportRecord]:
        res = (
            self._client.table("ts_exports")  # type: ignore[attr-defined]
            .select("*")
            .eq("id", export_id)
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        return _row_to_export(res.data[0])

    def create_taste_profile(self, payload: Dict[str, Any]) -> TasteProfileRecord:
        res = self._client.table("ts_taste_profiles").insert(payload).execute()  # type: ignore[attr-defined]
        return _row_to_profile(res.data[0])

    def get_latest_taste_profile(self, scope: str = "all") -> Optional[TasteProfileRecord]:
        res = (
            self._client.table("ts_taste_profiles")  # type: ignore[attr-defined]
            .select("*")
            .eq("scope", scope)
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        return _row_to_profile(res.data[0])

    def list_all_indexed_moments(self, scope: str = "all", limit: int = 250) -> List[Dict[str, Any]]:
        query = (
            self._client.table("ts_moments")  # type: ignore[attr-defined]
            .select(
                "id,asset_id,start_seconds,end_seconds,note_text,voice_transcript,"
                "aspects,transcript_excerpt,ai_visual_breakdown,created_at"
            )
            .eq("indexing_status", "indexed")
        )
        if scope and scope != "all":
            query = query.contains("aspects", [scope.strip().lower()])
        res = query.order("created_at", desc=True).limit(limit).execute()
        return list(res.data or [])

    def get_owner_user(self) -> Optional[Dict[str, Any]]:
        res = (
            self._client.table("ts_users")  # type: ignore[attr-defined]
            .select("username,password_salt,password_hash,created_at,updated_at")
            .eq("is_owner", True)
            .limit(1)
            .execute()
        )
        return dict(res.data[0]) if res.data else None

    def create_owner_user(self, username: str, password_salt: str, password_hash: str) -> Dict[str, Any]:
        payload = {
            "is_owner": True,
            "username": username,
            "password_salt": password_salt,
            "password_hash": password_hash,
            "updated_at": _utc_now_iso(),
        }
        res = self._client.table("ts_users").insert(payload).execute()  # type: ignore[attr-defined]
        return dict(res.data[0])

    def delete_asset(self, asset_id: str) -> bool:
        res = self._client.table("ts_assets").delete().eq("id", asset_id).execute()  # type: ignore[attr-defined]
        return bool(res.data)

    def hide_ig_reel(self, shortcode: str) -> None:
        self._client.table("ts_hidden_reels").upsert({"shortcode": shortcode}).execute()  # type: ignore[attr-defined]

    def delete_ig_reel(self, shortcode: str) -> bool:
        res = self._client.table("ig_reels").delete().eq("shortcode", shortcode).execute()  # type: ignore[attr-defined]
        return bool(res.data)
