"""Unit tests for deterministic pacing metrics and beat alignment."""

import pytest

from script_intelligence.pacing import compute_base_pacing, validate_and_align_beats
from script_intelligence.schemas import RawBeat, TranscriptSegment


def _segs():
    return [
        TranscriptSegment(start=0.0, end=2.5, text="I walked into this cafe and saw something weird."),
        TranscriptSegment(start=2.8, end=5.0, text="Nobody was looking at the menu."),
        TranscriptSegment(start=6.0, end=10.0, text="Here is the twist: they put the best seller by the register."),
        TranscriptSegment(start=10.2, end=13.0, text="That one move doubled add-on orders."),
    ]


def test_compute_base_pacing_merges_overlaps_and_clamps():
    segs = [
        TranscriptSegment(start=0.0, end=4.0, text="One two three four."),
        TranscriptSegment(start=3.5, end=6.5, text="Five six seven eight."),
        TranscriptSegment(start=8.0, end=10.0, text="Nine ten."),
    ]
    pacing = compute_base_pacing(
        script="One two three four. Five six seven eight. Nine ten.",
        segments=segs,
        duration_seconds=10.0,
    )
    assert pacing.word_count == 10
    assert pacing.duration_seconds == 10.0
    assert pacing.wpm == 60.0
    assert pacing.avg_sentence_words == pytest.approx(3.3, abs=0.1)
    # Covered intervals: [0, 6.5] + [8, 10] = 8.5s -> pause_ratio = 0.15
    assert pacing.pause_ratio == pytest.approx(0.15, abs=0.005)


def test_validate_and_align_beats_happy_path():
    segs = _segs()
    raw = [
        RawBeat(role_label="scene_drop_hook", first_segment=0, last_segment=1, job="Sets curious scene"),
        RawBeat(role_label="hidden_twist", first_segment=2, last_segment=2, job="Reveals the mechanic"),
        RawBeat(role_label="payoff_landing", first_segment=3, last_segment=3, job="States business impact"),
    ]
    aligned, hook_sec, hook_words, first_turn_sec = validate_and_align_beats(raw, segs)
    assert len(aligned) == 3
    assert aligned[0].start_sec == 0.0
    assert aligned[0].end_sec == 5.0
    assert hook_sec == 5.0
    assert hook_words == 15
    assert first_turn_sec == 6.0
    assert pytest.approx(sum(b.word_share for b in aligned), abs=0.02) == 1.0


@pytest.mark.parametrize(
    "raw_beats,match",
    [
        (
            [RawBeat(role_label="hook", first_segment=1, last_segment=3, job="Starts wrong")],
            "starts at segment 1",
        ),
        (
            [
                RawBeat(role_label="hook", first_segment=0, last_segment=0, job="Gap next"),
                RawBeat(role_label="body", first_segment=2, last_segment=3, job="Skips seg 1"),
            ],
            "expected 1",
        ),
        (
            [
                RawBeat(role_label="hook", first_segment=0, last_segment=2, job="Too far"),
                RawBeat(role_label="end", first_segment=2, last_segment=3, job="Overlaps seg 2"),
            ],
            "expected 3",
        ),
        (
            [RawBeat(role_label="hook", first_segment=0, last_segment=2, job="Stops early")],
            "ended at segment 2",
        ),
    ],
)
def test_validate_and_align_beats_rejects_bad_coverage(raw_beats, match):
    with pytest.raises(ValueError, match=match):
        validate_and_align_beats(raw_beats, _segs())
