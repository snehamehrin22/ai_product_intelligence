"""FFmpeg, FFprobe, and Pillow helpers for thumbnails, scene cuts, strips, and clip exports."""

import io
import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional, Tuple

from PIL import Image

_PTS_TIME_RE = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")


def probe_media(path: Path) -> Tuple[float, Optional[int], Optional[int]]:
    """Return (duration_seconds, width, height) for a video or image file."""
    path = Path(path)
    if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
        with Image.open(path) as img:
            return 0.0, img.width, img.height

    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(proc.stdout or "{}")
    duration = 0.0
    fmt_dur = (payload.get("format") or {}).get("duration")
    if fmt_dur is not None:
        try:
            duration = max(0.0, float(fmt_dur))
        except ValueError:
            duration = 0.0

    width: Optional[int] = None
    height: Optional[int] = None
    for stream in payload.get("streams") or []:
        if stream.get("codec_type") == "video":
            w = stream.get("width")
            h = stream.get("height")
            if w and h:
                width = int(w)
                height = int(h)
                # Respect rotation side-data / tag for portrait reels
                tags = stream.get("tags") or {}
                rotate = str(tags.get("rotate") or "").strip()
                side_data = stream.get("side_data_list") or []
                for sd in side_data:
                    if sd.get("rotation") in (-90, 90, 270, -270):
                        rotate = "90"
                if rotate in {"90", "270", "-90"}:
                    width, height = height, width
                break
    return round(duration, 3), width, height


def detect_scene_cuts(
    video_path: Path,
    threshold: float = 0.22,
    min_gap_seconds: float = 0.40,
) -> List[float]:
    """Detect scene cut timestamps (in seconds) via FFmpeg scene-score filter."""
    proc = subprocess.run(
        [
            "ffmpeg",
            "-i",
            str(video_path),
            "-vf",
            f"select='gt(scene,{threshold})',showinfo",
            "-f",
            "null",
            "-",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    raw: List[float] = []
    for line in (proc.stderr or "").splitlines():
        m = _PTS_TIME_RE.search(line)
        if m:
            t = float(m.group(1))
            if t > 0.0:
                raw.append(t)

    deduped: List[float] = []
    for t in sorted(raw):
        if not deduped or (t - deduped[-1]) >= min_gap_seconds:
            deduped.append(round(t, 2))
    return deduped


def extract_audio_mp3(video_path: Path) -> bytes:
    """Extract compact mono 16kHz MP3 audio track from a video file for Whisper."""
    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = Path(tmpdir) / "audio.mp3"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(video_path),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-b:a",
                "48k",
                str(out_path),
            ],
            check=True,
            capture_output=True,
        )
        return out_path.read_bytes()


def _extract_raw_frame_png(video_path: Path, timestamp_seconds: float, max_width: Optional[int] = None) -> bytes:
    ts = max(0.0, float(timestamp_seconds))
    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{ts:.3f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
    ]
    if max_width:
        cmd.extend(["-vf", f"scale='min({max_width},iw)':-2"])
    cmd.extend(["-f", "image2pipe", "-vcodec", "png", "-"])
    proc = subprocess.run(cmd, check=False, capture_output=True)
    if proc.returncode == 0 and proc.stdout:
        return proc.stdout

    # Fallback: seek to 0 if timestamp was slightly past last frame
    fallback_cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
    ]
    if max_width:
        fallback_cmd.extend(["-vf", f"scale='min({max_width},iw)':-2"])
    fallback_cmd.extend(["-f", "image2pipe", "-vcodec", "png", "-"])
    fallback = subprocess.run(fallback_cmd, check=True, capture_output=True)
    return fallback.stdout


def extract_frame_webp(
    video_path: Path,
    timestamp_seconds: float,
    width: int = 640,
    quality: int = 82,
) -> bytes:
    """Extract a single frame and encode it as WebP using Pillow (no libwebp required in FFmpeg)."""
    png_bytes = _extract_raw_frame_png(video_path, timestamp_seconds, max_width=width)
    with Image.open(io.BytesIO(png_bytes)) as img:
        rgb = img.convert("RGB")
        buf = io.BytesIO()
        rgb.save(buf, format="WEBP", quality=quality)
        return buf.getvalue()


def make_image_thumbnail_webp(image_bytes: bytes, max_width: int = 640, quality: int = 82) -> bytes:
    """Resize an image to a WebP thumbnail using Pillow."""
    with Image.open(io.BytesIO(image_bytes)) as img:
        rgb = img.convert("RGB")
        if rgb.width > max_width:
            ratio = max_width / float(rgb.width)
            rgb = rgb.resize((max_width, max(1, int(round(rgb.height * ratio)))), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        rgb.save(buf, format="WEBP", quality=quality)
        return buf.getvalue()


def extract_strip_jpeg(
    video_path: Path,
    start_seconds: float,
    end_seconds: float,
    frames: int = 3,
    tile_width: int = 360,
    quality: int = 82,
) -> bytes:
    """Extract evenly spaced frames across [start, end] and stitch horizontally into a JPEG."""
    start = max(0.0, float(start_seconds))
    end = max(start, float(end_seconds))
    n = max(1, frames)
    if n == 1 or abs(end - start) < 0.05:
        timestamps = [start]
    else:
        step = (end - start) / float(n - 1)
        timestamps = [start + step * i for i in range(n)]

    tiles: List[Image.Image] = []
    for ts in timestamps:
        png_bytes = _extract_raw_frame_png(video_path, ts, max_width=tile_width)
        img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
        tiles.append(img)

    try:
        gap = 6
        target_h = max(t.height for t in tiles)
        total_w = sum(t.width for t in tiles) + gap * (len(tiles) - 1)
        canvas = Image.new("RGB", (total_w, target_h), color=(13, 14, 20))
        x = 0
        for t in tiles:
            y = (target_h - t.height) // 2
            canvas.paste(t, (x, y))
            x += t.width + gap
        buf = io.BytesIO()
        canvas.save(buf, format="JPEG", quality=quality)
        return buf.getvalue()
    finally:
        for t in tiles:
            t.close()


def trim_clip_mp4(
    video_path: Path,
    start_seconds: float,
    end_seconds: float,
    output_path: Path,
) -> Path:
    """Trim a frame-accurate H.264/AAC MP4 clip for [start_seconds, end_seconds]."""
    start = max(0.0, float(start_seconds))
    duration = max(0.25, float(end_seconds) - start)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-ss",
            f"{start:.3f}",
            "-i",
            str(video_path),
            "-t",
            f"{duration:.3f}",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-movflags",
            "+faststart",
            str(output_path),
        ],
        check=True,
        capture_output=True,
    )
    return output_path


def extract_clip_mp3(
    video_path: Path,
    start_seconds: float,
    end_seconds: float,
    output_path: Path,
) -> Path:
    """Extract an MP3 audio snippet for [start_seconds, end_seconds]."""
    start = max(0.0, float(start_seconds))
    duration = max(0.25, float(end_seconds) - start)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-ss",
            f"{start:.3f}",
            "-i",
            str(video_path),
            "-t",
            f"{duration:.3f}",
            "-vn",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "192k",
            str(output_path),
        ],
        check=True,
        capture_output=True,
    )
    return output_path


def extract_full_frame_jpg(
    video_path: Path,
    timestamp_seconds: float,
    output_path: Path,
    quality: int = 92,
) -> Path:
    """Extract a full-resolution JPEG keyframe at timestamp_seconds."""
    png_bytes = _extract_raw_frame_png(video_path, timestamp_seconds, max_width=None)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(io.BytesIO(png_bytes)) as img:
        img.convert("RGB").save(output_path, format="JPEG", quality=quality)
    return output_path
