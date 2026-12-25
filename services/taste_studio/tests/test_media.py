from pathlib import Path

from taste_studio.media import (
    detect_scene_cuts,
    extract_clip_mp3,
    extract_frame_webp,
    extract_full_frame_jpg,
    extract_strip_jpeg,
    probe_media,
    trim_clip_mp4,
)


def test_probe_and_scene_cuts(sample_video_path: Path):
    dur, w, h = probe_media(sample_video_path)
    assert 2.5 <= dur <= 3.5
    assert (w, h) == (360, 640)
    cuts = detect_scene_cuts(sample_video_path, threshold=0.2)
    assert any(1.2 <= c <= 1.8 for c in cuts)


def test_extract_frame_and_strip(sample_video_path: Path):
    webp = extract_frame_webp(sample_video_path, 0.5, width=320)
    assert webp[:4] == b"RIFF"
    strip = extract_strip_jpeg(sample_video_path, 0.2, 2.5, frames=3, tile_width=180)
    assert strip[:2] == b"\xff\xd8"


def test_export_formats(sample_video_path: Path, tmp_path: Path):
    mp4 = trim_clip_mp4(sample_video_path, 0.5, 2.0, tmp_path / "clip.mp4")
    assert mp4.exists() and mp4.stat().st_size > 1000
    mp3 = extract_clip_mp3(sample_video_path, 0.5, 2.0, tmp_path / "clip.mp3")
    assert mp3.exists() and mp3.stat().st_size > 500
    jpg = extract_full_frame_jpg(sample_video_path, 1.8, tmp_path / "frame.jpg")
    assert jpg.exists() and jpg.read_bytes()[:2] == b"\xff\xd8"
