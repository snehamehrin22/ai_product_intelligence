"""Media download and ffmpeg audio/telemetry/contact-sheet helpers."""

import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import List

import httpx

from .schemas import VideoTelemetry

MAX_WHISPER_BYTES = 24 * 1024 * 1024  # stay safely under OpenAI Whisper's 25 MB limit
_PTS_TIME_RE = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")


def download_bytes(url: str, timeout: float = 90.0, retries: int = 3) -> bytes:
    """Download media bytes from a CDN URL, retrying transient transport errors."""
    last_exc: Exception | None = None
    for attempt in range(1, max(1, retries) + 1):
        try:
            with httpx.Client(follow_redirects=True, timeout=timeout) as client:
                resp = client.get(url)
                resp.raise_for_status()
                return resp.content
        except httpx.TransportError as exc:
            last_exc = exc
            if attempt >= max(1, retries):
                raise
            time.sleep(1.5 * attempt)
    assert last_exc is not None
    raise last_exc


def extract_audio_mp3(video_bytes: bytes) -> bytes:
    """Extract a compact mono 16kHz MP3 audio track from MP4 bytes using ffmpeg."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        in_path = tmp / "input.mp4"
        out_path = tmp / "audio.mp3"
        in_path.write_bytes(video_bytes)
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(in_path),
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


def probe_duration_seconds(video_path: Path) -> float:
    """Return video container duration in seconds using ffprobe."""
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    raw = (proc.stdout or "").strip()
    try:
        val = float(raw)
        return max(0.0, val)
    except ValueError:
        return 0.0


def detect_video_telemetry(
    video_path: Path,
    scene_threshold: float = 0.18,
    min_cut_gap_sec: float = 0.40,
) -> VideoTelemetry:
    """Detect scene changes and compute objective pacing metrics via ffmpeg."""
    duration = probe_duration_seconds(video_path)
    proc = subprocess.run(
        [
            "ffmpeg",
            "-i",
            str(video_path),
            "-vf",
            f"select='gt(scene,{scene_threshold})',showinfo",
            "-f",
            "null",
            "-",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    raw_cuts: List[float] = []
    for line in (proc.stderr or "").splitlines():
        match = _PTS_TIME_RE.search(line)
        if match:
            t = float(match.group(1))
            if t > 0.0:
                raw_cuts.append(t)

    deduped_cuts: List[float] = []
    for t in sorted(raw_cuts):
        if not deduped_cuts or (t - deduped_cuts[-1]) >= min_cut_gap_sec:
            deduped_cuts.append(t)

    shot_count = len(deduped_cuts) + 1
    avg_shot_seconds = round(duration / shot_count, 2) if duration > 0 else 0.0
    cuts_per_minute = round(len(deduped_cuts) / (duration / 60.0), 1) if duration > 0 else 0.0

    return VideoTelemetry(
        duration_seconds=round(duration, 2),
        shot_count=shot_count,
        avg_shot_seconds=avg_shot_seconds,
        cuts_per_minute=cuts_per_minute,
    )


def build_contact_sheet_jpeg(
    video_path: Path,
    cols: int = 3,
    rows: int = 3,
    tile_width: int = 280,
) -> bytes:
    """Render an evenly spaced cols x rows contact sheet JPEG using ffmpeg only."""
    duration = max(probe_duration_seconds(video_path), 1.0)
    total_frames = max(1, cols * rows)
    fps_val = total_frames / duration

    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = Path(tmpdir) / "contact_sheet.jpg"
        vf = (
            f"fps={fps_val:.4f},"
            f"scale={tile_width}:-2:force_original_aspect_ratio=decrease,"
            f"tile={cols}x{rows}:padding=6:color=black"
        )
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(video_path),
                "-vf",
                vf,
                "-frames:v",
                "1",
                "-q:v",
                "4",
                str(out_path),
            ],
            check=False,
            capture_output=True,
        )
        if out_path.exists() and out_path.stat().st_size > 0:
            return out_path.read_bytes()

        # Fallback for ultra-short / single-frame clips
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                "-vf",
                f"scale={tile_width}:-2",
                "-q:v",
                "4",
                str(out_path),
            ],
            check=True,
            capture_output=True,
        )
        return out_path.read_bytes()
