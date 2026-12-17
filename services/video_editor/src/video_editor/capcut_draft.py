"""Optional portable CapCut Desktop draft zip generator (`draft_content.json`)."""

import json
import uuid
import zipfile
from pathlib import Path
from typing import Dict, List, Sequence

from .schemas import EditPlan

US_PER_SEC = 1_000_000


def _us(seconds: float) -> int:
    return max(0, int(round(seconds * US_PER_SEC)))


def build_capcut_draft_dicts(
    plan: EditPlan,
    source_filenames: Sequence[str],
    asset_filenames: Dict[str, str],
) -> tuple[dict, dict]:
    """Build best-effort `draft_content.json` and `draft_meta_info.json` structures."""
    draft_id = str(uuid.uuid4()).upper()
    total_us = _us(plan.total_duration_s)

    video_materials: List[dict] = []
    video_segments: List[dict] = []
    timeline_cursor_us = 0

    for idx, seg in enumerate(plan.segments):
        mat_id = str(uuid.uuid4()).upper()
        src_name = source_filenames[seg.source_index] if seg.source_index < len(source_filenames) else "raw.mp4"
        dur_us = _us(seg.duration_s)
        video_materials.append(
            {
                "id": mat_id,
                "type": "video",
                "path": f"./assets/{src_name}",
                "material_name": src_name,
                "width": plan.width,
                "height": plan.height,
                "duration": dur_us,
            }
        )
        video_segments.append(
            {
                "id": str(uuid.uuid4()).upper(),
                "material_id": mat_id,
                "source_timerange": {"start": _us(seg.start_s), "duration": dur_us},
                "target_timerange": {"start": timeline_cursor_us, "duration": dur_us},
                "clip": {
                    "scale": {"x": seg.zoom_scale, "y": seg.zoom_scale},
                    "transform": {"x": seg.offset_x, "y": seg.offset_y},
                },
            }
        )
        timeline_cursor_us += dur_us

    text_materials: List[dict] = []
    text_segments: List[dict] = []

    for cap in plan.captions:
        t_id = str(uuid.uuid4()).upper()
        text_materials.append(
            {
                "id": t_id,
                "type": "text",
                "content": cap.word,
                "font_size": plan.caption_style.font_size_px,
                "text_color": plan.caption_style.color_hex,
            }
        )
        text_segments.append(
            {
                "id": str(uuid.uuid4()).upper(),
                "material_id": t_id,
                "target_timerange": {
                    "start": _us(cap.start_s),
                    "duration": max(60_000, _us(cap.end_s - cap.start_s)),
                },
                "clip": {"transform": {"x": 0.0, "y": round(plan.caption_style.position_y * 2 - 1, 3)}},
            }
        )

    for title in plan.title_overlays:
        t_id = str(uuid.uuid4()).upper()
        text_materials.append(
            {
                "id": t_id,
                "type": "text",
                "content": title.text,
                "font_size": title.font_size_px,
                "text_color": title.color_hex,
            }
        )
        text_segments.append(
            {
                "id": str(uuid.uuid4()).upper(),
                "material_id": t_id,
                "target_timerange": {
                    "start": _us(title.start_s),
                    "duration": _us(title.duration_s),
                },
                "clip": {"transform": {"x": round(title.x * 2 - 1, 3), "y": round(title.y * 2 - 1, 3)}},
            }
        )

    overlay_materials: List[dict] = []
    overlay_segments: List[dict] = []
    for card in plan.cutaway_cards:
        if card.asset_filename and card.asset_filename in asset_filenames:
            m_id = str(uuid.uuid4()).upper()
            rel = asset_filenames[card.asset_filename]
            overlay_materials.append(
                {
                    "id": m_id,
                    "type": "photo",
                    "path": f"./assets/{rel}",
                    "material_name": rel,
                    "width": 1024,
                    "height": 1536,
                }
            )
            overlay_segments.append(
                {
                    "id": str(uuid.uuid4()).upper(),
                    "material_id": m_id,
                    "target_timerange": {
                        "start": _us(card.start_s),
                        "duration": _us(card.duration_s),
                    },
                }
            )

    draft_content = {
        "id": draft_id,
        "version": 360000,
        "duration": total_us,
        "canvas_config": {"width": plan.width, "height": plan.height, "ratio": "9:16"},
        "fps": float(plan.fps),
        "materials": {
            "videos": video_materials + overlay_materials,
            "texts": text_materials,
        },
        "tracks": [
            {"id": str(uuid.uuid4()).upper(), "type": "video", "segments": video_segments},
            {"id": str(uuid.uuid4()).upper(), "type": "video", "segments": overlay_segments},
            {"id": str(uuid.uuid4()).upper(), "type": "text", "segments": text_segments},
        ],
    }
    draft_meta = {
        "draft_id": draft_id,
        "draft_name": plan.title,
        "tm_duration": total_us,
    }
    return draft_content, draft_meta


def export_capcut_draft(
    plan: EditPlan,
    source_videos: Sequence[Path],
    asset_files: Dict[str, Path],
    out_zip: Path,
) -> Path:
    """Package `draft_content.json`, `draft_meta_info.json`, and `assets/` into a zip file."""
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    source_names = [p.name for p in source_videos]
    asset_names = {k: v.name for k, v in asset_files.items() if v.exists()}
    draft_content, draft_meta = build_capcut_draft_dicts(plan, source_names, asset_names)

    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("draft_content.json", json.dumps(draft_content, indent=2))
        zf.writestr("draft_meta_info.json", json.dumps(draft_meta, indent=2))
        for src in source_videos:
            if src.exists():
                zf.write(src, arcname=f"assets/{src.name}")
        for _, asset_path in asset_files.items():
            if asset_path.exists():
                zf.write(asset_path, arcname=f"assets/{asset_path.name}")
    return out_zip
