"""Speech-to-text transcription via OpenAI Whisper with word timestamps."""

from pathlib import Path
from typing import Protocol

from openai import OpenAI

from . import media
from .schemas import AudioInfo, WordTimestamp


class Transcriber(Protocol):
    """Protocol for transcribing a video/audio file with word-level timestamps."""

    def transcribe(self, video_path: Path, work_dir: Path) -> AudioInfo: ...


class OpenAIWhisperTranscriber:
    """Whisper transcriber that extracts compressed 16kHz mono MP3 first."""

    def __init__(self, api_key: str, model: str = "whisper-1", client: object = None) -> None:
        if client is None and not api_key:
            raise RuntimeError("OPENAI_API_KEY is required for OpenAIWhisperTranscriber")
        self._client = client or OpenAI(api_key=api_key)
        self.model = model

    def transcribe(self, video_path: Path, work_dir: Path) -> AudioInfo:
        probe = media.probe_video(video_path)
        levels = media.detect_audio_levels_and_silences(video_path) if probe["has_audio"] else {}
        if not probe["has_audio"]:
            return AudioInfo(
                transcript="",
                language=None,
                words=[],
                mean_volume_db=None,
                max_volume_db=None,
                silent_segments=[],
            )

        mp3_path = media.extract_audio_mp3(video_path, work_dir / f"{video_path.stem}_audio.mp3")
        with mp3_path.open("rb") as f:
            resp = self._client.audio.transcriptions.create(  # type: ignore[attr-defined]
                model=self.model,
                file=f,
                response_format="verbose_json",
                timestamp_granularities=["word"],
            )

        words = [
            WordTimestamp(
                word=str(getattr(w, "word", "") or "").strip(),
                start=float(getattr(w, "start", 0.0) or 0.0),
                end=float(getattr(w, "end", 0.0) or 0.0),
            )
            for w in (getattr(resp, "words", None) or [])
            if str(getattr(w, "word", "") or "").strip()
        ]
        return AudioInfo(
            transcript=str(getattr(resp, "text", "") or "").strip(),
            language=getattr(resp, "language", None),
            words=words,
            mean_volume_db=levels.get("mean_volume_db"),  # type: ignore[arg-type]
            max_volume_db=levels.get("max_volume_db"),  # type: ignore[arg-type]
            silent_segments=levels.get("silent_segments", []),  # type: ignore[arg-type]
        )
