"""Tests for optional CapCut Desktop draft zip export."""

import json
import zipfile
from pathlib import Path

from PIL import Image

from video_editor.capcut_draft import export_capcut_draft
from video_editor.schemas import CaptionWord, CutawayCard, CutSegment, EditPlan, TitleOverlay


def test_export_capcut_draft_creates_valid_zip(tmp_path: Path) -> None:
    raw = tmp_path / "raw.mp4"
    raw.write_bytes(b"mp4")
    card_img = tmp_path / "card_1.png"
    Image.new("RGB", (100, 150), (120, 160, 200)).save(card_img)

    plan = EditPlan(
        title="Draft Test",
        segments=[CutSegment(source_index=0, start_s=0.0, end_s=2.0)],
        captions=[CaptionWord(word="Hello", start_s=0.1, end_s=0.6)],
        cutaway_cards=[
            CutawayCard(id="card_1", start_s=0.5, duration_s=1.0, asset_filename="card_1.png")
        ],
        title_overlays=[TitleOverlay(text="1. Intro", start_s=0.0, duration_s=0.7)],
    )
    out_zip = export_capcut_draft(plan, [raw], {"card_1.png": card_img}, tmp_path / "draft.zip")
    assert out_zip.exists()

    with zipfile.ZipFile(out_zip) as zf:
        names = set(zf.namelist())
        assert {"draft_content.json", "draft_meta_info.json", "assets/raw.mp4", "assets/card_1.png"} <= names
        content = json.loads(zf.read("draft_content.json"))
        assert content["duration"] == 2_000_000
        assert len(content["tracks"]) == 3
