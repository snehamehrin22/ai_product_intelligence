"""Unit tests for pilot selection and dissection batch logic (offline fakes)."""

from typing import Callable, List, Optional, Sequence, Tuple, Type, TypeVar

from pydantic import BaseModel

from script_intelligence.dissect import (
    filter_dissectable_reels,
    run_dissection_batch,
    select_pilot_reels,
)
from script_intelligence.schemas import (
    DiscoveredPattern,
    DissectionLLMOutput,
    PatternRun,
    RawBeat,
    ReelDissection,
    SourceReel,
    TranscriptSegment,
)

T = TypeVar("T", bound=BaseModel)


def _make_reel(sc: str, handle: str, outlier: float, lang: str = "english") -> SourceReel:
    segs = [
        TranscriptSegment(start=0.0, end=2.0, text="Here is a surprising thing nobody notices about coffee shops."),
        TranscriptSegment(start=2.1, end=5.0, text="They move the pastries left of the line for a specific reason."),
        TranscriptSegment(start=5.1, end=8.0, text="It slows decisions down right when people feel generous."),
        TranscriptSegment(start=8.2, end=11.0, text="So average order value jumps without discounting anything at all."),
    ]
    return SourceReel(
        shortcode=sc,
        creator_handle=handle,
        views=int(outlier * 1000),
        duration_seconds=11.0,
        outlier_ratio=outlier,
        script=" ".join(s.text for s in segs),
        transcript_segments=segs,
        transcript_language=lang,
    )


class FakeRepo:
    def __init__(self):
        self.dissections = {}

    def list_transcribed_reels(self, min_words: int = 25) -> List[SourceReel]:
        return []

    def list_dissections(self, analysis_version: str = "v1") -> List[ReelDissection]:
        return [d for d in self.dissections.values() if d.analysis_version == analysis_version]

    def upsert_dissection(self, dissection: ReelDissection) -> ReelDissection:
        self.dissections[dissection.shortcode] = dissection
        return dissection

    def upsert_creator_profiles(self, profiles) -> int:
        return len(profiles)

    def list_creator_profiles(self):
        return []

    def save_pattern_run(
        self, run: PatternRun, patterns: Sequence[DiscoveredPattern]
    ) -> Tuple[PatternRun, List[DiscoveredPattern]]:
        return run, list(patterns)

    def get_latest_pattern_run(self):
        return None


class FakeDissectLLM:
    def __init__(self, fail_for: Optional[set] = None):
        self.calls = 0
        self.fail_for = fail_for or set()

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
        validator: Optional[Callable[[T], None]] = None,
    ) -> T:
        self.calls += 1
        for bad in self.fail_for:
            if bad in user_prompt:
                raise RuntimeError("boom")
        out = DissectionLLMOutput(
            hook_text="Here is a surprising thing nobody notices about coffee shops.",
            hook_move="Teases an overlooked detail in an everyday physical space",
            hook_formula="Here is a surprising thing nobody notices about [everyday place].",
            hook_open_loop="What is the hidden detail?",
            narrative_shape="Odd observation -> behavioral mechanism -> business outcome",
            beats=[
                RawBeat(role_label="curiosity_open", first_segment=0, last_segment=0, job="Opens curiosity loop"),
                RawBeat(role_label="observation", first_segment=1, last_segment=1, job="Names concrete detail"),
                RawBeat(role_label="mechanism_turn", first_segment=2, last_segment=2, job="Explains why it works"),
                RawBeat(role_label="payoff", first_segment=3, last_segment=3, job="Quantifies outcome"),
            ],
            transition_mechanics=["reveals cause immediately after odd behavior"],
            storytelling_devices=["in_person_observation", "hidden_growth_lesson"],
            thesis="Layout friction boosts cafe add-on sales.",
            hidden_takeaway="Small physical nudges beat discounts.",
            cta_text="So average order value jumps without discounting anything at all.",
            cta_move="Hard cut on business insight with no explicit CTA",
            cta_formula="",
            has_explicit_cta=False,
            primary_pillar="business_audit",
            secondary_pillar="growth_in_the_wild",
            delivery_style="voiceover_breakdown",
            tone_notes="Crisp, curious, punchy sentences",
        )
        if validator:
            validator(out)  # type: ignore[arg-type]
        return out  # type: ignore[return-value]

    def complete_text(self, system_prompt: str, user_prompt: str) -> str:
        return "insights"


def test_select_pilot_reels_distinct_creators_and_prefers_deep_creators():
    reels = []
    # Creator A has 5 valid reels (should rank ahead of Creator C with only 1 reel)
    for i in range(5):
        reels.append(_make_reel(f"A{i}", "creator_a", outlier=2.0 + i))
    # Creator B has 6 valid reels with lower top outlier than A
    for i in range(6):
        reels.append(_make_reel(f"B{i}", "creator_b", outlier=1.0 + i * 0.5))
    # Creator C has only 1 reel even with huge outlier
    reels.append(_make_reel("C0", "creator_c", outlier=99.0))
    # Non-English reel should be ignored
    reels.append(_make_reel("FR0", "creator_fr", outlier=500.0, lang="french"))

    selected = select_pilot_reels(reels, limit=3)
    handles = [r.creator_handle for r in selected]
    assert handles == ["creator_a", "creator_b", "creator_c"]
    assert selected[0].shortcode == "A4"
    assert selected[1].shortcode == "B5"


def test_run_dissection_batch_skips_existing_and_records_failures():
    r1 = _make_reel("S1", "c1", 5.0)
    r2 = _make_reel("S2", "c2", 4.0)
    r3 = _make_reel("S3", "c3", 3.0)
    repo = FakeRepo()
    llm = FakeDissectLLM(fail_for={"S2"})

    first = run_dissection_batch([r1, r2, r3], repo, llm, model_used="fake:m1", concurrency=2)
    assert [d.shortcode for d in first.succeeded] == ["S1", "S3"]
    assert len(first.failed) == 1 and first.failed[0][0] == "S2"
    assert first.skipped == []

    second = run_dissection_batch([r1, r3], repo, llm, model_used="fake:m1", concurrency=2)
    assert second.succeeded == []
    assert set(second.skipped) == {"S1", "S3"}


def test_filter_dissectable_and_progress_callback():
    en = _make_reel("E1", "c1", 5.0, lang="english")
    fr = _make_reel("F1", "c2", 5.0, lang="french")
    short_seg = SourceReel(
        shortcode="X1",
        creator_handle="c3",
        script=" ".join(["word"] * 40),
        transcript_segments=[TranscriptSegment(start=0.0, end=5.0, text="only one segment")],
        transcript_language="english",
    )
    filtered = filter_dissectable_reels([en, fr, short_seg], min_words=25)
    assert [r.shortcode for r in filtered] == ["E1"]

    events = []
    repo = FakeRepo()
    llm = FakeDissectLLM()
    run_dissection_batch(
        filtered,
        repo,
        llm,
        model_used="fake:m1",
        concurrency=1,
        on_progress=lambda done, total, ok, bad: events.append((done, total, ok, bad)),
    )
    assert events == [(1, 1, 1, 0)]
