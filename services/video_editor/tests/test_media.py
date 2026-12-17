"""Real FFmpeg + Pillow unit tests on synthetic clips."""

from pathlib import Path

from PIL import Image

from conftest import generate_synthetic_clip
from video_editor import media
from video_editor.schemas import CutSegment, WordTimestamp


def test_probe_detect_solid_bg_and_contact_sheet(tmp_path: Path) -> None:
    clip = generate_synthetic_clip(tmp_path / "card.mp4", duration_s=1.2, color="0xACDDFB")
    info = media.probe_video(clip)
    assert info["width"] == 540
    assert info["height"] == 960
    assert info["has_audio"] is True

    frame = media.extract_frame(clip, 0.5, tmp_path / "frame.jpg")
    solid = media.detect_solid_background(frame, tolerance=25)
    assert solid is not None
    # Sky blue frame should be roughly #ACDDFB (high B, medium-high G, lower R)
    r, g, b = int(solid[1:3], 16), int(solid[3:5], 16), int(solid[5:7], 16)
    assert b > r

    sheet = media.build_contact_sheet([(frame, "#0 0.0-1.2s")], tmp_path / "sheet.jpg")
    assert sheet.exists()
    with Image.open(sheet) as img:
        assert img.width > 200 and img.height > 400


def test_compute_auto_cut_segments_and_remap_words() -> None:
    words = [
        WordTimestamp(word="First", start=0.2, end=0.5),
        WordTimestamp(word="clip", start=0.55, end=0.9),
        WordTimestamp(word="Second", start=2.1, end=2.5),
        WordTimestamp(word="part", start=2.55, end=2.9),
    ]
    segs = media.compute_auto_cut_segments(duration_s=3.2, words=words, min_pause_s=0.45)
    assert len(segs) == 2
    assert segs[0].zoom_scale == 1.0
    assert segs[1].zoom_scale > 1.05

    remapped = media.remap_word_timestamps(words, segs)
    assert [w.word for w in remapped] == ["First", "clip", "Second", "part"]
    # Second segment words should now sit right after first segment duration (~0.9s), not 2.1s
    assert remapped[2].start_s < 1.3


def test_assemble_jump_cut_base_handles_silent_and_audio_clips(tmp_path: Path) -> None:
    c1 = generate_synthetic_clip(tmp_path / "c1.mp4", duration_s=1.5, color="navy", with_audio=True)
    c2 = generate_synthetic_clip(tmp_path / "c2.mp4", duration_s=1.2, color="maroon", with_audio=False)
    out = media.assemble_jump_cut_base(
        source_videos=[c1, c2],
        segments=[
            CutSegment(source_index=0, start_s=0.1, end_s=0.9, zoom_scale=1.0),
            CutSegment(source_index=1, start_s=0.1, end_s=0.8, zoom_scale=1.14),
        ],
        out_mp4=tmp_path / "base.mp4",
    )
    info = media.probe_video(out)
    assert info["width"] == 1080
    assert info["height"] == 1920
    assert info["has_audio"] is True
    assert 1.2 < float(info["duration"]) < 1.8
