"""Deterministic pacing metrics and Whisper segment-aligned beat validation."""

import re
from typing import List, Optional, Sequence, Tuple

from .schemas import AlignedBeat, PacingMetrics, RawBeat, TranscriptSegment

_WORD_RE = re.compile(r"\b[\w']+\b")
_SENTENCE_SPLIT_RE = re.compile(r"[.!?]+")
_TURN_KEYWORDS = (
    "turn",
    "pivot",
    "twist",
    "reframe",
    "reveal",
    "lesson",
    "contrast",
    "shift",
    "reversal",
    "contrarian",
    "takeaway",
    "insight",
    "payoff",
    "surprise",
    "hidden",
    "reality",
)


def count_words(text: str) -> int:
    return len(_WORD_RE.findall(text or ""))


def _merge_intervals(intervals: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
    valid = sorted((max(0.0, s), max(0.0, e)) for s, e in intervals if e > s)
    if not valid:
        return []
    merged: List[Tuple[float, float]] = [valid[0]]
    for start, end in valid[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def compute_base_pacing(
    script: str,
    segments: Sequence[TranscriptSegment],
    duration_seconds: Optional[float] = None,
) -> PacingMetrics:
    """Compute deterministic speaking pacing metrics without calling an LLM."""
    full_text = (script or "").strip()
    if not full_text and segments:
        full_text = " ".join(s.text.strip() for s in segments if s.text.strip())

    words = count_words(full_text)
    max_seg_end = max((float(s.end) for s in segments), default=0.0)
    eff_duration: Optional[float] = None
    if duration_seconds is not None and duration_seconds > 0:
        eff_duration = float(duration_seconds)
    elif max_seg_end > 0:
        eff_duration = max_seg_end

    wpm: Optional[float] = None
    if eff_duration and eff_duration > 0 and words > 0:
        wpm = round(words / (eff_duration / 60.0), 1)

    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(full_text) if count_words(s) > 0]
    avg_sentence_words: Optional[float] = None
    if sentences:
        avg_sentence_words = round(sum(count_words(s) for s in sentences) / len(sentences), 1)

    pause_ratio: Optional[float] = None
    if eff_duration and eff_duration > 0 and segments:
        merged = _merge_intervals([(float(s.start), float(s.end)) for s in segments])
        covered = sum(end - start for start, end in merged)
        raw_pause = 1.0 - (covered / eff_duration)
        pause_ratio = round(max(0.0, min(1.0, raw_pause)), 3)

    return PacingMetrics(
        word_count=words,
        duration_seconds=round(eff_duration, 2) if eff_duration is not None else None,
        wpm=wpm,
        avg_sentence_words=avg_sentence_words,
        pause_ratio=pause_ratio,
        hook_seconds=None,
        hook_word_count=None,
        first_turn_seconds=None,
    )


def _is_turn_label(role_label: str) -> bool:
    lower = role_label.lower()
    return any(kw in lower for kw in _TURN_KEYWORDS)


def validate_and_align_beats(
    raw_beats: Sequence[RawBeat],
    segments: Sequence[TranscriptSegment],
) -> Tuple[List[AlignedBeat], Optional[float], Optional[int], Optional[float]]:
    """Validate contiguous segment coverage 0..N-1 and compute real timestamps & shares."""
    n = len(segments)
    if n == 0:
        raise ValueError("Cannot align beats against empty transcript_segments")
    if not raw_beats:
        raise ValueError("beats must contain at least one beat")

    expected_start = 0
    for idx, beat in enumerate(raw_beats):
        if beat.first_segment != expected_start:
            raise ValueError(
                f"Beat {idx} ({beat.role_label!r}) starts at segment {beat.first_segment}, "
                f"expected {expected_start} (must be contiguous with no gaps or overlaps)."
            )
        if beat.last_segment < beat.first_segment:
            raise ValueError(
                f"Beat {idx} ({beat.role_label!r}) has last_segment {beat.last_segment} "
                f"< first_segment {beat.first_segment}."
            )
        if beat.last_segment >= n:
            raise ValueError(
                f"Beat {idx} ({beat.role_label!r}) ends at segment {beat.last_segment}, "
                f"but final segment index is {n - 1}."
            )
        expected_start = beat.last_segment + 1

    if expected_start != n:
        raise ValueError(
            f"Final beat ended at segment {expected_start - 1}, expected final segment index {n - 1}."
        )

    seg_word_counts = [count_words(s.text) for s in segments]
    total_words = sum(seg_word_counts)

    aligned: List[AlignedBeat] = []
    for beat in raw_beats:
        slice_segs = segments[beat.first_segment : beat.last_segment + 1]
        start_sec = round(max(0.0, float(slice_segs[0].start)), 2)
        end_sec = round(max(start_sec, float(slice_segs[-1].end)), 2)
        beat_words = sum(seg_word_counts[beat.first_segment : beat.last_segment + 1])
        word_share = round(beat_words / total_words, 3) if total_words > 0 else 0.0
        joined = " ".join(s.text.strip() for s in slice_segs if s.text.strip())
        preview = joined if len(joined) <= 220 else joined[:217].rstrip() + "..."
        aligned.append(
            AlignedBeat(
                role_label=beat.role_label.strip(),
                first_segment=beat.first_segment,
                last_segment=beat.last_segment,
                start_sec=start_sec,
                end_sec=end_sec,
                word_share=word_share,
                job=beat.job.strip(),
                text_preview=preview,
            )
        )

    hook_beat = aligned[0]
    hook_seconds = round(max(0.0, hook_beat.end_sec - hook_beat.start_sec), 2)
    hook_word_count = sum(seg_word_counts[hook_beat.first_segment : hook_beat.last_segment + 1])

    first_turn_seconds: Optional[float] = None
    for beat in aligned[1:]:
        if _is_turn_label(beat.role_label):
            first_turn_seconds = beat.start_sec
            break

    return aligned, hook_seconds, hook_word_count, first_turn_seconds
