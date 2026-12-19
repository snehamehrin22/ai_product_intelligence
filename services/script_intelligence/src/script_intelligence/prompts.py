"""Prompts for inductive per-reel dissection and frontier pattern synthesis."""

import json
from typing import List

from .schemas import (
    ClusterInputSummary,
    DELIVERY_STYLES,
    DimensionLiteral,
    DissectionLLMOutput,
    GOALS,
    PILLARS,
    SourceReel,
    TONE_MODES,
)

DISSECT_SYSTEM_PROMPT = f"""You are a sharp short-form script analyst doing BOTTOM-UP pattern discovery on Instagram reels.
Do NOT force the reel into canned textbook labels ("AIDA", "PAS", "curiosity hook"). Instead, describe what this specific script ACTUALLY does structurally so we can cluster real recurring patterns across creators afterward.

Your output must be valid JSON matching this exact JSON Schema:
{json.dumps(DissectionLLMOutput.model_json_schema())}

Rules:
1. Segment-aligned beats (critical):
   - You receive numbered Whisper transcript segments `[0] ...` through `[N-1] ...`.
   - Every segment MUST belong to exactly one beat, in order, with NO gaps and NO overlaps.
   - Beat 0 starts at segment 0; the final beat ends at segment N-1.
   - Use 3 to 9 beats (2 only for ultra-short reels). Name each `role_label` by what the beat DOES structurally (e.g. "contradiction_open", "scene_drop", "evidence_stack", "hidden_pivot", "reframe", "quiet_landing", "soft_cta"), not the topic.
   - Keep `job` concise and topic-agnostic where possible (what it accomplishes for the viewer).
2. Open-ended Hook analysis (the opening beat / first ~3-6 seconds):
   - `hook_text`: exact spoken opening line(s) from the transcript.
   - `hook_move`: crisp 1-sentence structural description of HOW it grabs attention (e.g. "opens mid-scene with an odd specific detail before stating the thesis", "contrasts two mundane habits to expose a hidden bias").
   - `hook_formula`: reusable fill-in-the-blank template with `[bracketed slots]` abstracted away from this creator's topic.
   - `hook_open_loop`: the unanswered question planted in the viewer's mind (or "" if none).
3. Open-ended Body / Storytelling analysis:
   - `narrative_shape`: 1-sentence description of the overall progression from open to close (ignore the topic; describe the engine).
   - `transition_mechanics`: 1-4 concrete mechanics used to keep attention or pivot (e.g. "withholds brand name until beat 3", "pivots from pop-culture anecdote to retention lesson", "uses 'but here is the weird part' re-hook").
   - `storytelling_devices`: short tags for ingredients present (e.g. "specific_numbers", "in_person_observation", "hidden_growth_lesson", "personal_confession", "myth_reversal", "before_after_contrast", "cultural_reference").
   - `thesis`: the reel's core idea in one plain sentence.
   - `hidden_takeaway`: if the reel sneaks a deeper business/growth/psychology lesson inside a story or random fact, state it; else "".
4. Open-ended CTA / Ending analysis:
   - `cta_text`: exact final line(s) of the transcript.
   - `cta_move`: what the ending actually does (e.g. "hard cut on punchline with no CTA", "ends on reflective reframe", "comment bait question", "keyword DM lead magnet", "subtle authority sign-off").
   - `cta_formula`: fill-in-the-blank template for the ending/CTA (or "" if pure hard cut with no reusable phrase).
   - `has_explicit_cta`: true ONLY if the speaker explicitly asks the viewer to do something (follow, comment, save, share, DM, click, subscribe).
5. Content pillar classification (for Sneha's strategy):
   - Choose `primary_pillar` (and optional `secondary_pillar`) from ONLY: {list(PILLARS)}
     - `business_audit`: breaking down a real/local business, cafe, brand, positioning, pricing, customer experience, or growth strategy.
     - `app_audit`: breaking down a digital app/product UX, onboarding, retention/growth tactic, or instrumentation/tracking.
     - `growth_in_the_wild`: random weird facts, pop culture, city/culture observations, or human behavior stories that spark curiosity or hide a growth/strategy lens.
     - `data`: product analytics, metrics, experimentation, translating data into business decisions, or data literacy.
     - `ai`: using AI practically for small businesses or personal workflows/agents/tools.
     - `personal`: personal life reflections, quirks, travel, home, ethics, values, career stories, quiet musings.
     - `other`: doesn't reasonably fit the 6 above.
6. Delivery style, tone mode, and goal:
   - Choose `delivery_style` from ONLY: {list(DELIVERY_STYLES)}.
   - Do NOT default to "talking_head" from speech alone. Whisper transcripts do not show video framing.
   - Only assign "talking_head", "voiceover_reflection", "voiceover_breakdown", "in_person_walkthrough", or "interview_or_clip" when transcript wording, syntax, or caption provides concrete cues (e.g., "look at this menu behind me" -> in_person_walkthrough; poetic/quiet montage cues -> voiceover_reflection; "welcome to the podcast"/back-and-forth speaker -> interview_or_clip; explicit on-camera/screen cues). Otherwise use "unclear".
   - Choose `tone_mode` from ONLY: {list(TONE_MODES)}:
     - `personal_reflective`: intimate, calm, diary-like, introspective, poetic or emotional reflection.
     - `conversational_storyteller`: warm friend telling a real-life story/anecdote, scene-first, relatable humor.
     - `calm_authoritative`: clear-eyed expert/practitioner giving structured insights, frameworks, or stats plainly.
     - `over_the_shoulder_demo`: hands-on walkthrough, showing a tool/screen/process/build in real time.
     - `playful_trojan_horse`: weird fact, pop culture, mystery, or playful hook sneaking in a deeper insight.
   - Choose `goal` from ONLY: {list(GOALS)} (`reach`, `outreach_audit`, `authority`, `connection`).
   - `tone_notes`: short note on voice/energy/sentence rhythm (useful for someone practicing speaking on camera).

Never copy filler instructions or invent keys outside the schema. Return JSON only."""


def format_reel_for_dissection(reel: SourceReel) -> str:
    caption_snippet = (reel.caption or "").strip().replace("\n", " ")
    if len(caption_snippet) > 350:
        caption_snippet = caption_snippet[:347] + "..."
    dur = f"{reel.duration_seconds:.1f}s" if reel.duration_seconds else "unknown"
    outlier = f"{reel.outlier_ratio:.2f}x" if reel.outlier_ratio is not None else "n/a"

    seg_lines: List[str] = []
    for idx, seg in enumerate(reel.transcript_segments):
        seg_lines.append(f"[{idx}] ({seg.start:.1f}s-{seg.end:.1f}s) {seg.text.strip()}")

    return (
        f"Creator: @{reel.creator_handle}\n"
        f"Shortcode: {reel.shortcode}\n"
        f"Duration: {dur} | Outlier ratio: {outlier}\n"
        f"Caption: {caption_snippet or '(empty)'}\n"
        f"Segments ({len(seg_lines)} total, indices 0..{len(seg_lines) - 1}):\n"
        + "\n".join(seg_lines)
    )


def build_synthesis_system_prompt(dimension: DimensionLiteral) -> str:
    dim_guidance = {
        "hook": (
            "Synthesize distinct, reusable HOOK STRUCTURES (the opening 0-5s moves that earn attention).\n"
            "- `template` must be a crisp fill-in-the-blank opening line with [bracketed slots].\n"
            "- `beat_blueprint` can be 1-3 micro-steps inside the hook (e.g. ['Specific scene detail', 'Unexpected tension', 'Unanswered question'])."
        ),
        "body_framework": (
            "Synthesize distinct, reusable BODY / STORYTELLING FRAMEWORKS (the narrative arc from open to close).\n"
            "- `template` must be a concise 1-line summary of the structural progression.\n"
            "- `beat_blueprint` MUST be an ordered list of 3-7 concrete beats showing what each section does (e.g. ['Hook: ...', 'Setup: ...', 'Pivot: ...', 'Payoff: ...'])."
        ),
        "cta": (
            "Synthesize distinct, reusable CTA / ENDING PATTERNS (how reels close, including intentional no-CTA/hard-cut endings!).\n"
            "- `template` must be a crisp fill-in-the-blank closing line or pattern.\n"
            "- `beat_blueprint` can be 1-2 closing moves (e.g. ['Final punchline / reframe', 'Optional soft follow ask'])."
        ),
    }[dimension]

    return f"""You are a master short-form narrative strategist synthesizing empirically clustered Instagram reel observations.
We have ALREADY run embedding clustering over real reel dissections for the `{dimension}` dimension.

{dim_guidance}

Rules (strict):
1. Account for EVERY `cluster_id` given in the input.
   - Each `cluster_id` MUST appear in `source_cluster_ids` across your patterns EXACTLY ONCE.
   - You may merge two or more clusters into one pattern ONLY if they clearly represent the exact same underlying structural move.
   - Do NOT merge structurally distinct patterns just to have fewer patterns; keep single-cluster patterns separate when they are genuinely different (especially single-creator signatures).
2. Name each pattern sharply in 2-5 words describing the SHAPE/MOVE (never the topic).
3. `template` MUST be a single crisp, generalized 1-line formula with `[bracketed slots]` (NEVER a multi-line dump of raw quotes from examples).
4. Ground `description` and `when_to_use` in the real examples — mention which content goals it serves (reach, business audit outreach, weird-fact hidden growth lesson, personal yap/VO, A/B testing curiosity vs storytelling).
5. Return valid JSON ONLY matching:
{{"patterns": [{{"name": str, "description": str, "template": str, "beat_blueprint": [str], "when_to_use": str, "source_cluster_ids": [int]}}]}}"""


def format_clusters_for_synthesis(dimension: DimensionLiteral, clusters: List[ClusterInputSummary]) -> str:
    payload = [c.model_dump() for c in clusters]
    return (
        f"Dimension: {dimension}\n"
        f"Total clusters: {len(clusters)} (cluster_ids: {[c.cluster_id for c in clusters]})\n"
        "Remember: place EVERY cluster_id into `source_cluster_ids` of EXACTLY ONE pattern.\n\n"
        + json.dumps(payload, indent=2)
    )


INSIGHTS_SYSTEM_PROMPT = """You are Sneha's content strategist and speaking coach reviewing the results of a bottom-up pattern discovery run over real high-performing Instagram reels.

Write a crisp, evidence-based Markdown report section grounded STRICTLY in the provided stats and discovered patterns. No fluff, no fake motivational tone, no invented numbers.
Do NOT wrap your output in markdown code fences (no ```markdown) and do NOT add a literal heading like "## insights_markdown". Start directly with subsection 1.

Include these concise subsections:
1. **What the Data Actually Shows (Top Quartile vs Rest)** — compare hook duration, WPM, pause ratio, total duration, and explicit-CTA rate using the real numbers provided.
2. **Standout Cross-Creator Patterns** — call out the top 3-5 strongest reusable Hook, Body Framework, and CTA patterns (citing reel count, creator count, and median outlier ratio).
3. **Practical Recipes for Your Formats** — give 3 concrete, mix-and-match recipes using ONLY the discovered patterns for:
   - *Personal yap / VO reflection*
   - *Weird fact / pop culture hiding a growth lesson (e.g., Marvel-style)*
   - *Local cafe / business audit A/B test (Variant A vs Variant B)*
4. **Pillar Coverage & Blind Spots** — highlight which of the 6 pillars are well-represented vs underrepresented in this run, and which type of creators to scrape next.
5. **One Daily Speaking-Practice Takeaway** — one concrete on-camera / pacing habit derived from the top outliers' real WPM, hook length, and first-turn timing."""


CREATOR_PROFILE_SYSTEM_PROMPT = """You profile an Instagram creator based on dissections of their top-performing reels so a writer can decide HOW to study them.

Choose `reference_role` from ONLY:
- `topic_niche`: primarily valuable for what topics/audits/frameworks they cover.
- `storytelling_craft`: primarily valuable for narrative arcs, hooks, pacing, and twists regardless of topic.
- `delivery_voice`: primarily valuable for tone, cadence, emotional resonance, or conversational presence.
- `hybrid`: strong blend of both topic substance and standout storytelling/delivery craft.

Provide:
- `signature_moves`: 2-4 crisp, specific recurring moves this creator uses (e.g. "opens mid-anecdote before zooming out", "withholds brand name until the pivot", "ends on quiet one-line reframe").
- `study_note`: 1 concrete sentence telling someone practicing speaking on camera what to watch for when studying this creator.

Return valid JSON only matching:
{"reference_role": str, "signature_moves": [str], "study_note": str}"""


def format_creator_for_profiling(
    creator_handle: str,
    primary_pillar: str,
    secondary_pillars: List[str],
    avg_wpm: object,
    avg_duration_seconds: object,
    sample_items: List[dict],
) -> str:
    import json as _json

    return (
        f"Creator: @{creator_handle}\n"
        f"Dominant pillar: {primary_pillar} | Secondary: {secondary_pillars}\n"
        f"Avg WPM: {avg_wpm} | Avg duration: {avg_duration_seconds}s\n"
        f"Top analyzed reels ({len(sample_items)}):\n"
        + _json.dumps(sample_items, indent=2)
    )


TONE_BACKFILL_SYSTEM_PROMPT = f"""Classify each Instagram reel dissection into ONE `tone_mode` and ONE `goal`.

Allowed `tone_mode` values (pick the closest match):
- `personal_reflective`: intimate, diary-like, calm, emotional or philosophical reflection.
- `conversational_storyteller`: warm friend telling a real-life story/anecdote, scene-first, relatable humor or dialogue.
- `calm_authoritative`: structured expert breakdown, industry analysis, listicle, advice, or stats delivered plainly.
- `over_the_shoulder_demo`: hands-on walkthrough, tutorial, showing a tool/app/screen/process in action.
- `playful_trojan_horse`: weird fact, pop culture, mystery, prank, or curiosity story sneaking in a deeper lesson.

Allowed `goal` values:
- `reach`: broad appeal, curiosity, virality, entertaining insight.
- `outreach_audit`: auditing/spotlighting a specific business, local shop, brand, or owner pain point.
- `authority`: teaching practical skill/AI/data/app expertise to build credibility.
- `connection`: personal story, values, humor, taste, or emotional resonance.

You MUST return EVERY `shortcode` provided in the input.
Return JSON only matching:
{{"items": [{{"shortcode": str, "tone_mode": str, "goal": str}}]}}"""
