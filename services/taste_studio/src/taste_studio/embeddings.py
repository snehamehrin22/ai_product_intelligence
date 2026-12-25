"""Embedders (Gemini multimodal + OpenAI text), Whisper transcriber, and Vision/Taste LLM analyzer."""

import base64
import io
import json
from typing import Any, Dict, List, Optional, Protocol, Sequence, Tuple

import httpx
from openai import OpenAI

from .schemas import (
    ASPECT_CHOICES,
    TasteProfileLLM,
    TasteRule,
    TranscriptSegment,
    VisualBreakdown,
    VoiceTranscribeResponse,
)


class TextEmbedder(Protocol):
    def embed_text(self, text: str) -> List[float]: ...


class VisualEmbedder(Protocol):
    def embed_image(
        self, image_bytes: bytes, mime_type: str = "image/jpeg", hint_text: Optional[str] = None
    ) -> List[float]: ...
    def embed_text_for_visual(self, text: str) -> List[float]: ...


class AudioTranscriber(Protocol):
    def transcribe(self, audio_bytes: bytes, filename: str = "audio.webm") -> Tuple[List[TranscriptSegment], VoiceTranscribeResponse]: ...


class TasteAnalyzer(Protocol):
    def analyze_moment_visual(
        self,
        strip_jpeg: bytes,
        note_text: str,
        transcript_excerpt: str,
        user_aspects: Sequence[str],
    ) -> VisualBreakdown: ...
    def synthesize_taste_profile(
        self,
        moments_payload: Sequence[Dict[str, Any]],
        scope: str = "all",
    ) -> Tuple[str, List[TasteRule]]: ...


class OpenAITextEmbedder:
    """OpenAI text-embedding-3-small (1536 dims) matching services/script_intelligence."""

    def __init__(self, api_key: str, model: str = "text-embedding-3-small", client: Optional[OpenAI] = None) -> None:
        self._client = client or OpenAI(api_key=api_key)
        self.model = model

    def embed_text(self, text: str) -> List[float]:
        clean = (text or "").strip()
        if not clean:
            raise ValueError("Cannot embed empty text")
        resp = self._client.embeddings.create(model=self.model, input=clean)
        return [float(x) for x in resp.data[0].embedding]


class GeminiMultimodalEmbedder:
    """Gemini native multimodal embedder (gemini-embedding-2, outputDimensionality=1024)."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-embedding-2",
        output_dimensionality: int = 1024,
        timeout: float = 45.0,
    ) -> None:
        if not api_key:
            raise RuntimeError("GEMINI_API (or GEMINI_API_KEY) is required for visual embeddings")
        self.api_key = api_key
        self.model = model.removeprefix("models/")
        self.output_dimensionality = output_dimensionality
        self.timeout = timeout

    def _call(self, parts: List[Dict[str, Any]]) -> List[float]:
        url = f"{self.BASE_URL}/{self.model}:embedContent"
        body: Dict[str, Any] = {
            "content": {"parts": parts},
            "outputDimensionality": self.output_dimensionality,
        }
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(url, headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()
        values = (data.get("embedding") or {}).get("values")
        if not values:
            raise RuntimeError(f"Gemini embedContent returned no embedding values: {data}")
        return [float(x) for x in values]

    def embed_image(
        self, image_bytes: bytes, mime_type: str = "image/jpeg", hint_text: Optional[str] = None
    ) -> List[float]:
        encoded = base64.b64encode(image_bytes).decode("ascii")
        parts: List[Dict[str, Any]] = []
        if hint_text and hint_text.strip():
            parts.append({"text": hint_text.strip()})
        parts.append({"inlineData": {"mimeType": mime_type, "data": encoded}})
        return self._call(parts)

    def embed_text_for_visual(self, text: str) -> List[float]:
        clean = (text or "").strip()
        if not clean:
            raise ValueError("Cannot embed empty text for visual query")
        return self._call([{"text": clean}])


class OpenAIWhisperTranscriber:
    """OpenAI Whisper transcription returning segments + full text metadata."""

    def __init__(self, api_key: str, model: str = "whisper-1", client: Optional[OpenAI] = None) -> None:
        self._client = client or OpenAI(api_key=api_key)
        self.model = model

    def transcribe(
        self, audio_bytes: bytes, filename: str = "audio.webm"
    ) -> Tuple[List[TranscriptSegment], VoiceTranscribeResponse]:
        buf = io.BytesIO(audio_bytes)
        buf.name = filename or "audio.webm"
        resp = self._client.audio.transcriptions.create(
            model=self.model,
            file=buf,
            response_format="verbose_json",
        )
        raw_text = (getattr(resp, "text", None) or "").strip()
        language = getattr(resp, "language", None)
        duration = getattr(resp, "duration", None)
        segments: List[TranscriptSegment] = []
        for seg in getattr(resp, "segments", None) or []:
            start = float(getattr(seg, "start", seg.get("start", 0.0)) if not isinstance(seg, dict) else seg.get("start", 0.0))
            end = float(getattr(seg, "end", seg.get("end", start)) if not isinstance(seg, dict) else seg.get("end", start))
            text = (getattr(seg, "text", "") if not isinstance(seg, dict) else seg.get("text", "")).strip()
            if text:
                segments.append(TranscriptSegment(start=round(start, 2), end=round(max(start, end), 2), text=text))
        return (
            segments,
            VoiceTranscribeResponse(
                text=raw_text,
                language=str(language) if language else None,
                duration_seconds=round(float(duration), 2) if duration is not None else None,
            ),
        )


MOMENT_VISION_SYSTEM_PROMPT = f"""You are a sharp creative director dissecting one moment from a reference video or image that a creator paused and liked.
Analyze the supplied frame strip (or image), the user's note, and any spoken transcript excerpt.
Return STRICT JSON matching:
{{
  "visual_summary": "1-2 concise sentences describing what is visually happening and why it works.",
  "caption_style": "font style, placement, highlight treatment, or 'none' if no captions visible.",
  "framing": "shot type, camera distance, composition, aspect/subject placement.",
  "lighting_color": "color temperature, palette tones, contrast, lighting vibe.",
  "pacing_edit": "cut rhythm, zoom/punch-in, transition, overlay movement visible across the strip.",
  "audio_cue": "brief inference if note mentions music/SFX/ducking, otherwise empty string.",
  "suggested_aspects": ["subset of allowed aspects that clearly apply"]
}}
Allowed aspects: {", ".join(ASPECT_CHOICES)}
Be concrete, plain, and specific to what you see. Never fabricate unseen audio details."""

TASTE_PROFILE_SYSTEM_PROMPT = """You are synthesizing a creator's personal Taste Profile from their own pause-annotated moments across reference videos and images.
Look for recurring patterns in what they consistently save across editing, pacing, captions, song/audio cues, hooks, framing, color, transitions, and scripts.
Return STRICT JSON matching:
{
  "summary_md": "Concise markdown summary (headings + bullet points) of the creator's distinct taste fingerprint, what they gravitate toward, and concrete dos/don'ts.",
  "rules": [
    {
      "category": "edit|captions|song|hook|pacing|framing|color|transition|script|vibe",
      "rule": "Short actionable rule grounded in their saved notes.",
      "evidence": "Brief proof referencing patterns from their moments.",
      "example_moment_ids": ["exact moment id strings from the input"]
    }
  ]
}
Cite only patterns and moment IDs actually present in the supplied data."""


class OpenAITasteAnalyzer:
    """GPT-4o-mini Vision moment analyzer + GPT-4o Taste Profile synthesizer."""

    def __init__(
        self,
        api_key: str,
        vision_model: str = "gpt-4o-mini",
        profile_model: str = "gpt-4o",
        client: Optional[OpenAI] = None,
    ) -> None:
        self._client = client or OpenAI(api_key=api_key)
        self.vision_model = vision_model
        self.profile_model = profile_model

    def analyze_moment_visual(
        self,
        strip_jpeg: bytes,
        note_text: str,
        transcript_excerpt: str,
        user_aspects: Sequence[str],
    ) -> VisualBreakdown:
        b64 = base64.b64encode(strip_jpeg).decode("ascii")
        user_text = (
            f"User note: {note_text or '(no note)'}\n"
            f"User aspects: {', '.join(user_aspects) if user_aspects else '(none selected)'}\n"
            f"Transcript excerpt: {transcript_excerpt or '(none)'}"
        )
        resp = self._client.chat.completions.create(
            model=self.vision_model,
            response_format={"type": "json_object"},
            temperature=0.2,
            messages=[
                {"role": "system", "content": MOMENT_VISION_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_text},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "high"},
                        },
                    ],
                },
            ],
        )
        content = resp.choices[0].message.content or "{}"
        return VisualBreakdown.model_validate(json.loads(content))

    def synthesize_taste_profile(
        self,
        moments_payload: Sequence[Dict[str, Any]],
        scope: str = "all",
    ) -> Tuple[str, List[TasteRule]]:
        compact = json.dumps(list(moments_payload), indent=2)
        resp = self._client.chat.completions.create(
            model=self.profile_model,
            response_format={"type": "json_object"},
            temperature=0.3,
            messages=[
                {"role": "system", "content": TASTE_PROFILE_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": f"Scope: {scope}\nTotal moments: {len(moments_payload)}\n\n{compact}",
                },
            ],
        )
        parsed = TasteProfileLLM.model_validate(json.loads(resp.choices[0].message.content or "{}"))
        return parsed.summary_md, parsed.rules
