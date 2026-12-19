"""Media download and ffmpeg audio extraction helpers."""

import subprocess
import tempfile
import time
from pathlib import Path

import httpx

MAX_WHISPER_BYTES = 24 * 1024 * 1024  # stay safely under OpenAI Whisper's 25 MB limit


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
