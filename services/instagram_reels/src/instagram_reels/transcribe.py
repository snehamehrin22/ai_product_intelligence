"""Whisper audio transcription with ffmpeg fallback."""

from typing import Any, Callable, Optional, Protocol

from .media import MAX_WHISPER_BYTES, download_bytes, extract_audio_mp3
from .schemas import Transcript, TranscriptSegment


class Transcriber(Protocol):
    """Protocol for transcription so tests can inject a fake."""

    def transcribe(
        self, shortcode: str, video_bytes: bytes, audio_url: Optional[str] = None
    ) -> Transcript: ...


def parse_whisper_response(model: str, response: Any) -> Transcript:
    """Validate an OpenAI Whisper ``verbose_json`` response into Transcript."""
    if hasattr(response, "model_dump"):
        data = response.model_dump()
    elif isinstance(response, dict):
        data = response
    else:
        data = vars(response)

    def _seg_dict(seg: Any) -> dict:
        if hasattr(seg, "model_dump"):
            return seg.model_dump()
        return seg if isinstance(seg, dict) else vars(seg)

    segments = [
        TranscriptSegment(
            start=float(s["start"]),
            end=float(s["end"]),
            text=(s.get("text") or "").strip(),
            no_speech_prob=s.get("no_speech_prob"),
            avg_logprob=s.get("avg_logprob"),
        )
        for raw_seg in (data.get("segments") or [])
        for s in [_seg_dict(raw_seg)]
    ]
    return Transcript(
        model=model,
        language=data.get("language"),
        audio_duration_seconds=data.get("duration"),
        text=(data.get("text") or "").strip(),
        segments=segments,
    )


class WhisperTranscriber:
    """Transcribe reels using OpenAI Whisper, falling back to ffmpeg MP3 extraction."""

    def __init__(
        self,
        client: Any,
        model: str = "whisper-1",
        downloader: Callable[[str], bytes] = download_bytes,
        audio_extractor: Callable[[bytes], bytes] = extract_audio_mp3,
    ) -> None:
        self._client = client
        self._model = model
        self._downloader = downloader
        self._audio_extractor = audio_extractor

    def _prepare_audio(
        self, shortcode: str, video_bytes: bytes, audio_url: Optional[str]
    ) -> tuple[str, bytes]:
        if audio_url:
            try:
                audio_bytes = self._downloader(audio_url)
                if 0 < len(audio_bytes) <= MAX_WHISPER_BYTES:
                    return f"{shortcode}.mp4", audio_bytes
            except Exception:  # noqa: BLE001 - fall back to ffmpeg extraction
                pass

        if 0 < len(video_bytes) <= MAX_WHISPER_BYTES:
            # Prefer compact MP3 via ffmpeg when available, else send mp4 directly.
            try:
                mp3 = self._audio_extractor(video_bytes)
                if mp3:
                    return f"{shortcode}.mp3", mp3
            except Exception:  # noqa: BLE001
                return f"{shortcode}.mp4", video_bytes

        mp3 = self._audio_extractor(video_bytes)
        if len(mp3) > MAX_WHISPER_BYTES:
            raise ValueError(
                f"Extracted audio for {shortcode} ({len(mp3)} bytes) exceeds Whisper limit"
            )
        return f"{shortcode}.mp3", mp3

    def transcribe(
        self, shortcode: str, video_bytes: bytes, audio_url: Optional[str] = None
    ) -> Transcript:
        filename, payload = self._prepare_audio(shortcode, video_bytes, audio_url)
        try:
            response = self._client.audio.transcriptions.create(
                model=self._model,
                file=(filename, payload),
                response_format="verbose_json",
            )
        except Exception:  # noqa: BLE001 - retry once using ffmpeg-extracted MP3
            if not (audio_url and video_bytes):
                raise
            filename, payload = self._prepare_audio(shortcode, video_bytes, audio_url=None)
            response = self._client.audio.transcriptions.create(
                model=self._model,
                file=(filename, payload),
                response_format="verbose_json",
            )
        return parse_whisper_response(self._model, response)
