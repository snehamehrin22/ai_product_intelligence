"""Vision + text classifier producing 3-layer visual, editing-pattern, and topic tags."""

import base64
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Protocol

from openai import OpenAI

from .media import build_contact_sheet_jpeg, detect_video_telemetry
from .schemas import (
    VALID_AUDIO_FORMATS,
    VALID_CAPTION_STYLES,
    VALID_EDITING_PATTERNS,
    VALID_PRIMARY_PILLARS,
    VALID_SETTINGS,
    VALID_VISUAL_FORMATS,
    ReelRecord,
    ReelVisualTagsRecord,
    VideoTelemetry,
    VisionClassificationOutput,
)


class ReelVisualClassifier(Protocol):
    """Protocol for classifying a reel's format, editing patterns, and topic."""

    def classify(
        self,
        reel: ReelRecord,
        video_bytes: bytes,
        existing_pillar: Optional[str] = None,
    ) -> ReelVisualTagsRecord: ...


_SYSTEM_PROMPT = f"""You are a senior short-form video analyst indexing Instagram Reels for a creator's reference library.
You are given ONE 3x3 contact sheet (9 chronological tiles across the reel), objective ffmpeg shot pacing metrics, script_word_count, and the transcript/caption.
Be STRICT, conservative, and count tiles explicitly before picking labels. Return ONLY valid JSON.

Layer 1 - High-level format (count how many of the 9 tiles show the speaker on camera):
- visual_format (ONE of {list(VALID_VISUAL_FORMATS)}):
  * talking_head: speaker is on camera in 7-9 of the 9 tiles (even when small overlays, captions, or brief cards appear over them).
  * talking_head_with_broll: speaker appears in 2-6 of the 9 tiles AND full-frame B-roll/clips/cutaways fill the remaining tiles.
  * voiceover_broll: speaker appears in 0-1 tiles AND there is meaningful spoken narration (script_word_count >= 15) over B-roll, motion graphics, photos, or archival clips.
  * text_on_broll: ONLY when there is NO meaningful spoken narration (empty/music-only script or script_word_count < 15) and the reel communicates via on-screen text over B-roll. NEVER choose text_on_broll when audio_format is voiceover with a real spoken script.
  * green_screen: speaker is keyed/cut out in front of an article, webpage, tweet, or app screenshot in >= 4 tiles.
  * screen_recording: app/browser/code UI fills >= 5 tiles (even with a small face bubble).
  * walkthrough_vlog: handheld/in-person camera moving through a physical location (cafe, store, street, event).
  * interview_or_clip: podcast studio, 2+ people in conversation, or street/stage interview.
- audio_format (ONE of {list(VALID_AUDIO_FORMATS)}):
  * direct_to_camera, voiceover, music_text_only, dialogue, or mixed.

Layer 2 - Nuanced editing patterns (BE CONSERVATIVE — anti-spam rules):
- editing_patterns (array of applicable values from {list(VALID_EDITING_PATTERNS)}):
  * Do NOT include text_callouts for ordinary spoken subtitles/captions — ONLY for separate editorial titles, hook banners, numbered headings, or highlighted callout boxes.
  * Do NOT include jump_cuts unless ffmpeg cuts_per_minute >= 6 OR you clearly see distinct rapid framing jumps across tiles.
  * Do NOT include cutaway_cards unless you explicitly see card/photo/article/solid-color graphic inserts (not plain filmed B-roll).
  * Do NOT include broll_inserts if visual_format == 'talking_head' with no full-frame B-roll tiles.
  * Return an empty array [] if none of the specific editing patterns clearly apply.
  * Other valid tags: screenshot_receipts (tweets/headlines/reviews/dashboards/DMs as proof), zoom_punch_ins, split_screen, picture_in_picture, motion_graphics (animated arrows/charts/diagrams), props_or_whiteboard, multi_angle, archival_or_movie_clips, screen_overlays.
- caption_style (ONE of {list(VALID_CAPTION_STYLES)})
- setting (ONE of {list(VALID_SETTINGS)})
- editing_notes: 1-2 concrete sentences capturing the visual hook (tile 1) and the repeatable editing tricks so an editor can recreate it.

Layer 3 - Topic (strict boundaries):
- primary_pillar (ONE of {list(VALID_PRIMARY_PILLARS)}):
  * ai: AI models, LLMs, ChatGPT/Claude workflows, AI agents, AI automation (even when demoing an AI tool/workflow).
  * app_audit: ONLY teardowns/UX/onboarding/growth analyses of software apps, websites, or digital platforms — NEVER physical consumer products (bags, shoes, clothes) or AI model explainers.
  * business_audit: business models, pricing, unit economics, restaurant/retail/startup strategy, brand case studies.
  * growth_in_the_wild: marketing, content/storytelling craft, creative ads, cultural/consumer trends, distribution.
  * personal: mindset, relationships, lifestyle, fashion, career/founder reflections.
  * data: statistics, studies, charts, market research.
  * other: physical product reviews/unboxings or anything outside the above.
  Treat existing_pillar_hint as a WEAK hint only — override it when the reel clearly belongs to a better pillar (e.g., an AI workflow reel previously tagged app_audit MUST be ai).
- topic_tags: 3-6 concise lowercase snake_case tags (e.g. ["ai_agents", "pricing_strategy", "saas_onboarding"]).
- topic_summary: 1 crisp sentence saying what the reel is about.

Return JSON with exact keys:
visual_format, audio_format, editing_patterns, caption_style, setting, editing_notes, primary_pillar, topic_tags, topic_summary."""


def apply_consistency_guardrails(
    parsed: VisionClassificationOutput,
    telemetry: VideoTelemetry,
    script: Optional[str],
) -> VisionClassificationOutput:
    """Apply deterministic cross-field sanity fixes on top of LLM output."""
    word_count = len((script or "").split())
    updates: dict = {}

    # Rule 1: spoken voiceover/narration over visuals is voiceover_broll, never text_on_broll
    if (
        parsed.visual_format == "text_on_broll"
        and parsed.audio_format in ("voiceover", "direct_to_camera", "mixed")
        and word_count >= 20
    ):
        updates["visual_format"] = "voiceover_broll"
        if parsed.audio_format in ("voiceover", "mixed"):
            updates["audio_format"] = "voiceover"

    patterns = list(parsed.editing_patterns)

    # Rule 2: no phantom jump_cuts on virtually uncut reels
    if (
        "jump_cuts" in patterns
        and telemetry.cuts_per_minute < 4.0
        and telemetry.shot_count <= 2
    ):
        patterns = [p for p in patterns if p != "jump_cuts"]

    # Rule 3: no broll_inserts on single-shot talking_head reels
    if (
        updates.get("visual_format", parsed.visual_format) == "talking_head"
        and telemetry.shot_count <= 2
        and "broll_inserts" in patterns
    ):
        patterns = [p for p in patterns if p != "broll_inserts"]

    if patterns != parsed.editing_patterns:
        updates["editing_patterns"] = patterns

    return parsed.model_copy(update=updates) if updates else parsed


class OpenAIReelVisualClassifier:
    """OpenAI Vision implementation using one 3x3 contact sheet per reel."""

    def __init__(self, client: OpenAI, model: str = "gpt-4o") -> None:
        self._client = client
        self.model = model

    def classify(
        self,
        reel: ReelRecord,
        video_bytes: bytes,
        existing_pillar: Optional[str] = None,
    ) -> ReelVisualTagsRecord:
        with tempfile.TemporaryDirectory() as tmpdir:
            video_path = Path(tmpdir) / f"{reel.shortcode}.mp4"
            video_path.write_bytes(video_bytes)
            telemetry = detect_video_telemetry(video_path)
            sheet_bytes = build_contact_sheet_jpeg(video_path, cols=3, rows=3, tile_width=280)

        script_text = reel.script or ""
        b64_sheet = base64.b64encode(sheet_bytes).decode("ascii")
        meta_payload = {
            "shortcode": reel.shortcode,
            "creator_handle": reel.creator_handle,
            "duration_seconds": reel.duration_seconds or telemetry.duration_seconds,
            "script_word_count": len(script_text.split()),
            "ffmpeg_telemetry": telemetry.model_dump(),
            "existing_pillar_hint": existing_pillar,
            "caption": (reel.caption or "")[:400],
            "script": script_text[:1500],
        }

        resp = self._client.chat.completions.create(  # type: ignore[attr-defined]
            model=self.model,
            response_format={"type": "json_object"},
            temperature=0.1,
            max_tokens=900,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": json.dumps(meta_payload)},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{b64_sheet}",
                                "detail": "high",
                            },
                        },
                    ],
                },
            ],
        )
        raw_content = resp.choices[0].message.content or "{}"
        parsed = VisionClassificationOutput.model_validate(json.loads(raw_content))
        parsed = apply_consistency_guardrails(parsed, telemetry, reel.script)

        now = datetime.now(timezone.utc)
        return ReelVisualTagsRecord(
            shortcode=reel.shortcode,
            visual_format=parsed.visual_format,
            audio_format=parsed.audio_format,
            editing_patterns=parsed.editing_patterns,
            caption_style=parsed.caption_style,
            setting=parsed.setting,
            avg_shot_seconds=telemetry.avg_shot_seconds,
            cuts_per_minute=telemetry.cuts_per_minute,
            shot_count=telemetry.shot_count,
            editing_notes=parsed.editing_notes.strip(),
            primary_pillar=parsed.primary_pillar,
            topic_tags=parsed.topic_tags,
            topic_summary=parsed.topic_summary.strip(),
            classification_source="vision_auto",
            model_used=self.model,
            classified_at=now,
            updated_at=now,
        )
