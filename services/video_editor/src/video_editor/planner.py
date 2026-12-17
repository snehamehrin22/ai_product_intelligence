"""AI Edit Director: retake cleaner + StyleSpec/transcript -> EditPlan with animated cards & SFX."""

import json
from typing import List, Protocol, Sequence

from openai import OpenAI
from pydantic import BaseModel, Field

from . import audio, media
from .schemas import (
    AudioInfo,
    CaptionStyleSpec,
    CutawayCard,
    CutSegment,
    EditPlan,
    SfxCue,
    TitleOverlay,
    VideoBrollOverlay,
    VideoStyleSpec,
    WordTimestamp,
)


class CreativeOverlayPlan(BaseModel):
    """LLM-generated creative overlay choices layered onto deterministic jump cuts."""

    title: str = "Edited Reel"
    caption_style: CaptionStyleSpec = Field(default_factory=CaptionStyleSpec)
    cutaway_cards: List[CutawayCard] = Field(default_factory=list)
    broll_clips: List[VideoBrollOverlay] = Field(default_factory=list)
    title_overlays: List[TitleOverlay] = Field(default_factory=list)
    sfx_cues: List[SfxCue] = Field(default_factory=list)
    music_enabled: bool = True
    notes: str = ""


class RetakeFilterOutput(BaseModel):
    """Indices of repeated/false-start utterances to cut out before assembling timeline."""

    drop_indices: List[int] = Field(default_factory=list)


class EditPlanner(Protocol):
    """Protocol for generating and revising an EditPlan."""

    def plan_edit(
        self,
        style_spec: VideoStyleSpec,
        raw_durations_s: Sequence[float],
        audio_info: AudioInfo,
        instructions: str,
        broll_dropbox_paths: Sequence[str],
    ) -> EditPlan: ...

    def revise_plan(
        self,
        existing_plan: EditPlan,
        style_spec: VideoStyleSpec,
        feedback: str,
    ) -> EditPlan: ...


def _clamp_overlays(
    total_duration_s: float,
    cards: List[CutawayCard],
    broll: List[VideoBrollOverlay],
    titles: List[TitleOverlay],
) -> tuple[List[CutawayCard], List[VideoBrollOverlay], List[TitleOverlay]]:
    """Ensure every card, B-roll clip, and title fits inside `[0, total_duration_s]` cleanly."""
    clean_cards: List[CutawayCard] = []
    for idx, card in enumerate(cards):
        if card.start_s >= total_duration_s - 0.3:
            continue
        dur = min(card.duration_s, max(0.3, total_duration_s - card.start_s))
        # Only image-backed card types need image_prompt
        img_prompt = (
            card.image_prompt
            if card.card_type in ("photo_card", "photo_fullbleed")
            else None
        )
        clean_cards.append(
            card.model_copy(
                update={
                    "id": card.id or f"card_{idx + 1}",
                    "duration_s": round(dur, 3),
                    "image_prompt": img_prompt,
                }
            )
        )

    clean_broll: List[VideoBrollOverlay] = []
    for idx, br in enumerate(broll):
        if br.start_s >= total_duration_s - 0.4:
            continue
        dur = min(br.duration_s, max(0.4, total_duration_s - br.start_s))
        clean_broll.append(
            br.model_copy(
                update={
                    "id": br.id or f"broll_{idx + 1}",
                    "duration_s": round(dur, 3),
                }
            )
        )

    clean_titles: List[TitleOverlay] = []
    for t in titles:
        if t.start_s >= total_duration_s - 0.3:
            continue
        dur = min(t.duration_s, max(0.3, total_duration_s - t.start_s))
        clean_titles.append(t.model_copy(update={"duration_s": round(dur, 3)}))
    return clean_cards, clean_broll, clean_titles


def _split_utterances(words: Sequence[WordTimestamp], gap_s: float = 0.42) -> List[List[WordTimestamp]]:
    if not words:
        return []
    sorted_w = sorted(words, key=lambda w: w.start)
    groups: List[List[WordTimestamp]] = [[sorted_w[0]]]
    for w in sorted_w[1:]:
        if w.start - groups[-1][-1].end >= gap_s:
            groups.append([w])
        else:
            groups[-1].append(w)
    return groups


class OpenAIEditPlanner:
    """GPT-4o Edit Director producing validated `EditPlan` JSON with animated cards & SFX."""

    def __init__(self, api_key: str, model: str = "gpt-4o", client: object = None) -> None:
        if client is None and not api_key:
            raise RuntimeError("OPENAI_API_KEY is required for OpenAIEditPlanner")
        self._client = client or OpenAI(api_key=api_key)
        self.model = model

    def _filter_retake_words(self, words: Sequence[WordTimestamp]) -> List[WordTimestamp]:
        """Drop duplicate/false-start takes so retakes are edited out automatically."""
        groups = _split_utterances(words)
        if len(groups) < 3:
            return list(words)
        summary = [
            {
                "idx": idx,
                "start": round(g[0].start, 2),
                "end": round(g[-1].end, 2),
                "text": " ".join(w.word.strip() for w in g),
            }
            for idx, g in enumerate(groups)
        ]
        try:
            resp = self._client.chat.completions.create(  # type: ignore[attr-defined]
                model=self.model,
                response_format={"type": "json_object"},
                temperature=0.0,
                max_tokens=500,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Identify ONLY clear retakes / false starts / verbatim repeated sentences where the speaker\n"
                            "immediately re-delivered the same sentence better. Keep the final clean take and drop the earlier take.\n"
                            "Never drop unique points or intentional callbacks.\n"
                            'Return JSON: {"drop_indices": [int, ...]}'
                        ),
                    },
                    {"role": "user", "content": json.dumps(summary)},
                ],
            )
            parsed = RetakeFilterOutput.model_validate(
                json.loads(resp.choices[0].message.content or "{}")
            )
            drop_set = {i for i in parsed.drop_indices if 0 <= i < len(groups)}
            if len(drop_set) >= len(groups) - 1:
                return list(words)
            kept: List[WordTimestamp] = []
            for idx, g in enumerate(groups):
                if idx not in drop_set:
                    kept.extend(g)
            return kept if kept else list(words)
        except Exception:  # noqa: BLE001
            return list(words)

    def plan_edit(
        self,
        style_spec: VideoStyleSpec,
        raw_durations_s: Sequence[float],
        audio_info: AudioInfo,
        instructions: str,
        broll_dropbox_paths: Sequence[str],
    ) -> EditPlan:
        if not raw_durations_s:
            raise ValueError("raw_durations_s cannot be empty")

        clean_words = self._filter_retake_words(audio_info.words)
        min_pause = 0.36 if style_spec.pacing.median_shot_s <= 2.8 else 0.45

        segments: List[CutSegment] = media.compute_auto_cut_segments(
            duration_s=raw_durations_s[0],
            words=clean_words,
            min_pause_s=min_pause,
            source_index=0,
        )
        for extra_idx, extra_dur in enumerate(raw_durations_s[1:], start=1):
            segments.extend(
                media.compute_auto_cut_segments(
                    duration_s=extra_dur,
                    words=[],
                    source_index=extra_idx,
                )
            )

        captions = media.remap_word_timestamps(clean_words, segments, source_index=0)
        total_dur = round(sum(s.duration_s for s in segments), 3)

        schema_str = json.dumps(CreativeOverlayPlan.model_json_schema())
        system = (
            "You are an Aevy TV-caliber viral Instagram Reels editor creating an EditPlan overlay spec on top of a jump-cut timeline.\n"
            "Rules:\n"
            "1. Match the reference style_spec AND user instructions.\n"
            "2. Visual rhythm: place 7-11 visual beats (`cutaway_cards`) SPREAD EVENLY across the ENTIRE reel from 0s through the final CTA — never leave >10-12s of unbroken talking head.\n"
            "3. Mix `card_type` intelligently so the reel feels dynamically animated rather than repetitive:\n"
            "   - `photo_fullbleed`: cinematic full-screen Ken Burns B-roll photo (provide generic candid `image_prompt` with NO text, NO logos, NO brands). Ideal for real-world scenes & storytelling.\n"
            "   - `stat_card`: animated big headline/stat (`stat_value`, `badge_text`, `title`, `subtitle`, NO `image_prompt`).\n"
            "   - `comparison_card`: two animated stacked cards (`title`, `items: [\"Old: ...\", \"New: ...\"]`, NO `image_prompt`).\n"
            "   - `notification_card`: animated iOS notification banners (`title`, `items: [\"Sender | Message\", ...]`, NO `image_prompt`).\n"
            "   - `checklist_card`: animated green-checkmark list (`title`, `items: [\"Step 1\", ...]`, NO `image_prompt`).\n"
            "   - `photo_card`: framed photo + title (provide `image_prompt`).\n"
            "4. Keep captions in the safe lower area (`position_y` ~0.78-0.83). If user asks for pill captions or reference uses dark pill boxes, set `emphasis: \"pill\"`, `font_size_px: 42-48`.\n"
            "5. If `broll_dropbox_paths` includes video files (.mp4/.mov), you may place them in `broll_clips`; if image files (.jpg/.png), attach to `broll_dropbox_path` on a cutaway card.\n"
            "6. All timestamps must be strictly inside [0, total_duration_s] and cards must NOT overlap each other.\n"
            f"Return valid JSON strictly matching:\n{schema_str}"
        )
        payload = {
            "total_duration_s": total_dur,
            "user_instructions": instructions,
            "broll_dropbox_paths": list(broll_dropbox_paths),
            "reference_style_summary": style_spec.style_summary,
            "reference_pacing": style_spec.pacing.model_dump(),
            "reference_caption_style": style_spec.caption_style.model_dump(),
            "reference_cutaway_card_style": style_spec.cutaway_card_style.model_dump(),
            "post_cut_captions_timeline": [c.model_dump() for c in captions[:350]],
        }
        resp = self._client.chat.completions.create(  # type: ignore[attr-defined]
            model=self.model,
            response_format={"type": "json_object"},
            temperature=0.2,
            max_tokens=3800,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(payload)},
            ],
        )
        creative = CreativeOverlayPlan.model_validate(
            json.loads(resp.choices[0].message.content or "{}")
        )
        cards, broll, titles = _clamp_overlays(
            total_dur, creative.cutaway_cards, creative.broll_clips, creative.title_overlays
        )
        plan = EditPlan(
            title=creative.title,
            segments=segments,
            caption_style=creative.caption_style,
            captions=captions,
            cutaway_cards=cards,
            broll_clips=broll,
            title_overlays=titles,
            sfx_cues=creative.sfx_cues,
            music_enabled=creative.music_enabled,
            notes=creative.notes,
        )
        if not plan.sfx_cues:
            plan = plan.model_copy(update={"sfx_cues": audio.auto_generate_sfx_cues(plan)})
        return plan

    def revise_plan(
        self,
        existing_plan: EditPlan,
        style_spec: VideoStyleSpec,
        feedback: str,
    ) -> EditPlan:
        schema_str = json.dumps(EditPlan.model_json_schema())
        system = (
            "You are revising an existing EditPlan JSON based on user or QA feedback.\n"
            "Keep `segments` and `captions` intact unless the feedback explicitly asks to trim or change pacing/cuts.\n"
            "Preserve valid `start_s`/`end_s` bounds and Instagram safe margins.\n"
            f"Return the updated EditPlan JSON matching:\n{schema_str}"
        )
        payload = {
            "feedback": feedback,
            "style_summary": style_spec.style_summary,
            "existing_plan": existing_plan.model_dump(),
        }
        resp = self._client.chat.completions.create(  # type: ignore[attr-defined]
            model=self.model,
            response_format={"type": "json_object"},
            temperature=0.15,
            max_tokens=4000,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(payload)},
            ],
        )
        updated = EditPlan.model_validate(json.loads(resp.choices[0].message.content or "{}"))
        cards, broll, titles = _clamp_overlays(
            updated.total_duration_s,
            updated.cutaway_cards,
            updated.broll_clips,
            updated.title_overlays,
        )
        res = updated.model_copy(
            update={"cutaway_cards": cards, "broll_clips": broll, "title_overlays": titles}
        )
        if not res.sfx_cues:
            res = res.model_copy(update={"sfx_cues": audio.auto_generate_sfx_cues(res)})
        return res
