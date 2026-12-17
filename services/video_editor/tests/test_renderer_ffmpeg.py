"""End-to-end real FFmpeg+Pillow render verification on synthetic 9:16 footage."""

from pathlib import Path

from PIL import Image

from conftest import generate_synthetic_clip
from video_editor import media
from video_editor.renderer_ffmpeg import FFmpegRenderBackend
from video_editor.schemas import (
    CaptionMode,
    CaptionStyleSpec,
    CaptionWord,
    CutawayCard,
    CutSegment,
    EditPlan,
    EmphasisStyle,
    TitleOverlay,
)


def test_ffmpeg_backend_renders_1080x1920_mp4_with_overlays_and_captions(tmp_path: Path) -> None:
    raw = generate_synthetic_clip(tmp_path / "raw.mp4", duration_s=2.6, color="darkslategray", with_audio=True)
    card_img = tmp_path / "card_1.png"
    Image.new("RGB", (512, 768), (195, 130, 90)).save(card_img, format="PNG")

    plan = EditPlan(
        title="Smoke Test Reel",
        segments=[
            CutSegment(source_index=0, start_s=0.0, end_s=1.1, zoom_scale=1.0),
            CutSegment(source_index=0, start_s=1.2, end_s=2.4, zoom_scale=1.14),
        ],
        caption_style=CaptionStyleSpec(
            mode=CaptionMode.WORD_POP,
            emphasis=EmphasisStyle.OUTLINE,
            font_size_px=64,
        ),
        captions=[
            CaptionWord(word="Hello", start_s=0.1, end_s=0.5),
            CaptionWord(word="Toronto", start_s=0.6, end_s=1.1),
            CaptionWord(word="coffee", start_s=1.3, end_s=1.9),
        ],
        cutaway_cards=[
            CutawayCard(
                id="card_1",
                card_type="photo_fullbleed",
                start_s=0.5,
                duration_s=0.7,
                title="1. Book clubs",
                badge_text="CASE STUDY",
                asset_filename="card_1.png",
            ),
            CutawayCard(
                id="card_2",
                card_type="comparison_card",
                start_s=1.3,
                duration_s=0.7,
                background_hex="#EBF2EF",
                title="Loyalty Shift",
                items=["Old: Stamp cards", "New: Personal recognition"],
            ),
        ],
        title_overlays=[
            TitleOverlay(text="Toronto Gems", start_s=0.0, duration_s=0.7, emphasis=EmphasisStyle.PILL)
        ],
    )

    backend = FFmpegRenderBackend()
    res = backend.render(
        plan=plan,
        source_videos=[raw],
        asset_files={"card_1.png": card_img},
        work_dir=tmp_path / "render_work",
        output_mp4=tmp_path / "final.mp4",
    )

    assert Path(res.output_mp4).exists()
    assert Path(res.contact_sheet_jpg).exists()
    assert res.width == 1080
    assert res.height == 1920
    assert res.fps == 30.0
    assert res.backend == "ffmpeg"

    probe = media.probe_video(Path(res.output_mp4))
    assert probe["width"] == 1080
    assert probe["height"] == 1920
    assert probe["has_audio"] is True
    assert 2.0 <= float(probe["duration"]) <= 2.6
