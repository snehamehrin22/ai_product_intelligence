"""Stage 1: pilot selection and open-ended per-reel dissection."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .llm import JSONLLMClient
from .pacing import compute_base_pacing, count_words, validate_and_align_beats
from .prompts import DISSECT_SYSTEM_PROMPT, format_reel_for_dissection
from .repository import ScriptIntelRepository
from .schemas import DissectionLLMOutput, ReelDissection, SourceReel

_ENGLISH_LANGS = {None, "", "en", "english", "eng"}


@dataclass
class DissectionBatchSummary:
    succeeded: List[ReelDissection] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)
    failed: List[Tuple[str, str]] = field(default_factory=list)


def _is_dissectable(reel: SourceReel, min_words: int = 25) -> bool:
    lang = (reel.transcript_language or "").strip().lower() or None
    if lang not in _ENGLISH_LANGS:
        return False
    if len(reel.transcript_segments) < 2:
        return False
    return count_words(reel.script) >= min_words


def _reel_rank_key(reel: SourceReel) -> Tuple[int, float, int]:
    has_outlier = 1 if reel.outlier_ratio is not None else 0
    outlier = float(reel.outlier_ratio) if reel.outlier_ratio is not None else -1.0
    return (has_outlier, outlier, int(reel.views or 0))


def filter_dissectable_reels(
    reels: Sequence[SourceReel],
    min_words: int = 25,
) -> List[SourceReel]:
    """Keep only English/null-language reels with >=2 segments and >=min_words."""
    return [r for r in reels if _is_dissectable(r, min_words=min_words)]


def select_pilot_reels(
    reels: Sequence[SourceReel],
    limit: int = 30,
    min_words: int = 25,
) -> List[SourceReel]:
    """Select up to `limit` high-outlier reels from DISTINCT creators (prefer >=5 valid reels)."""
    by_creator: Dict[str, List[SourceReel]] = defaultdict(list)
    for reel in filter_dissectable_reels(reels, min_words=min_words):
        by_creator[reel.creator_handle].append(reel)

    candidates: List[Tuple[int, Tuple[int, float, int], SourceReel]] = []
    for creator, items in by_creator.items():
        best = max(items, key=_reel_rank_key)
        has_enough = 1 if len(items) >= 5 else 0
        candidates.append((has_enough, _reel_rank_key(best), best))

    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [item[2] for item in candidates[:limit]]


def dissect_single_reel(
    reel: SourceReel,
    llm: JSONLLMClient,
    model_used: str,
    analysis_version: str = "v1",
) -> ReelDissection:
    """Run open-ended dissection for one reel with deterministic pacing & beat validation."""
    if len(reel.transcript_segments) < 2:
        raise ValueError(f"Reel {reel.shortcode} has fewer than 2 transcript segments")

    user_prompt = format_reel_for_dissection(reel)
    alignment_cache: Dict[str, tuple] = {}

    def _validate(output: DissectionLLMOutput) -> None:
        alignment_cache["res"] = validate_and_align_beats(output.beats, reel.transcript_segments)

    llm_out = llm.complete_json(
        system_prompt=DISSECT_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        response_model=DissectionLLMOutput,
        validator=_validate,
    )

    aligned_beats, hook_seconds, hook_word_count, first_turn_seconds = alignment_cache["res"]
    pacing = compute_base_pacing(reel.script, reel.transcript_segments, reel.duration_seconds)

    return ReelDissection(
        shortcode=reel.shortcode,
        creator_handle=reel.creator_handle,
        analysis_version=analysis_version,
        model_used=model_used,
        word_count=pacing.word_count,
        duration_seconds=pacing.duration_seconds,
        wpm=pacing.wpm,
        avg_sentence_words=pacing.avg_sentence_words,
        pause_ratio=pacing.pause_ratio,
        hook_seconds=hook_seconds,
        hook_word_count=hook_word_count,
        first_turn_seconds=first_turn_seconds,
        hook_text=llm_out.hook_text.strip(),
        hook_move=llm_out.hook_move.strip(),
        hook_formula=llm_out.hook_formula.strip(),
        hook_open_loop=llm_out.hook_open_loop.strip(),
        narrative_shape=llm_out.narrative_shape.strip(),
        beats=aligned_beats,
        transition_mechanics=[t.strip() for t in llm_out.transition_mechanics if t.strip()],
        storytelling_devices=[d.strip() for d in llm_out.storytelling_devices if d.strip()],
        thesis=llm_out.thesis.strip(),
        hidden_takeaway=llm_out.hidden_takeaway.strip(),
        cta_text=llm_out.cta_text.strip(),
        cta_move=llm_out.cta_move.strip(),
        cta_formula=llm_out.cta_formula.strip(),
        has_explicit_cta=llm_out.has_explicit_cta,
        primary_pillar=llm_out.primary_pillar,
        secondary_pillar=llm_out.secondary_pillar,
        delivery_style=llm_out.delivery_style,
        tone_mode=llm_out.tone_mode,
        goal=llm_out.goal,
        tone_notes=llm_out.tone_notes.strip(),
        raw_llm_output=llm_out.model_dump(mode="json"),
    )


def run_dissection_batch(
    reels: Sequence[SourceReel],
    repo: ScriptIntelRepository,
    llm: JSONLLMClient,
    model_used: str,
    analysis_version: str = "v1",
    concurrency: int = 6,
    force: bool = False,
    on_progress: Optional[Callable[[int, int, int, int], None]] = None,
) -> DissectionBatchSummary:
    """Dissect reels concurrently, skipping already-analyzed shortcodes unless `force=True`."""
    summary = DissectionBatchSummary()
    existing_shortcodes = set()
    if not force:
        existing_shortcodes = {d.shortcode for d in repo.list_dissections(analysis_version=analysis_version)}

    todo: List[SourceReel] = []
    for reel in reels:
        if reel.shortcode in existing_shortcodes:
            summary.skipped.append(reel.shortcode)
        else:
            todo.append(reel)

    if not todo:
        return summary

    def _process(reel: SourceReel) -> ReelDissection:
        dissection = dissect_single_reel(
            reel=reel, llm=llm, model_used=model_used, analysis_version=analysis_version
        )
        return repo.upsert_dissection(dissection)

    total = len(todo)
    completed = 0
    workers = max(1, min(concurrency, total))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        future_map = {pool.submit(_process, reel): reel.shortcode for reel in todo}
        for future in as_completed(future_map):
            sc = future_map[future]
            try:
                summary.succeeded.append(future.result())
            except Exception as exc:
                summary.failed.append((sc, str(exc)))
            completed += 1
            if on_progress is not None and (completed % 25 == 0 or completed == total):
                on_progress(completed, total, len(summary.succeeded), len(summary.failed))

    summary.succeeded.sort(key=lambda d: d.shortcode)
    summary.failed.sort(key=lambda item: item[0])
    return summary
