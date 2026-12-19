"""Unit tests for deterministic + LLM creator profiling."""

from typing import Callable, Optional, Type, TypeVar

import pytest
from pydantic import BaseModel

from script_intelligence.profiles import build_creator_profiles, render_creators_scorecard_markdown
from script_intelligence.schemas import (
    CreatorProfileLLMOutput,
    ReelDissection,
    SourceReel,
)

T = TypeVar("T", bound=BaseModel)


class FakeProfileLLM:
    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
        validator: Optional[Callable[[T], None]] = None,
    ) -> T:
        return CreatorProfileLLMOutput(
            reference_role="hybrid",
            signature_moves=["Opens mid-scene", "Ends on quiet reframe"],
            study_note="Watch how fast they drop into the tension before explaining anything.",
        )  # type: ignore[return-value]

    def complete_text(self, system_prompt: str, user_prompt: str) -> str:
        return ""


def _d(sc: str, handle: str, pillar: str, delivery: str, wpm: float, dur: float) -> ReelDissection:
    return ReelDissection(
        shortcode=sc,
        creator_handle=handle,
        model_used="fake:cheap",
        word_count=100,
        duration_seconds=dur,
        wpm=wpm,
        hook_text="Hook",
        hook_move="Hook move",
        hook_formula="[Hook]",
        narrative_shape="Arc",
        thesis="Thesis",
        cta_move="Hard cut",
        primary_pillar=pillar,  # type: ignore[arg-type]
        delivery_style=delivery,  # type: ignore[arg-type]
    )


def test_build_creator_profiles_aggregates_and_renders():
    dissections = [
        _d("R1", "alice", "business_audit", "in_person_walkthrough", 180.0, 40.0),
        _d("R2", "alice", "business_audit", "in_person_walkthrough", 200.0, 50.0),
        _d("R3", "alice", "growth_in_the_wild", "unclear", 220.0, 60.0),
        _d("R4", "bob", "personal", "unclear", 150.0, 30.0),
    ]
    reels = {
        "R1": SourceReel(shortcode="R1", creator_handle="alice", outlier_ratio=12.0),
        "R2": SourceReel(shortcode="R2", creator_handle="alice", outlier_ratio=4.0),
        "R3": SourceReel(shortcode="R3", creator_handle="alice", outlier_ratio=8.0),
        "R4": SourceReel(shortcode="R4", creator_handle="bob", outlier_ratio=6.0),
    }

    profiles, failures = build_creator_profiles(dissections, reels, FakeProfileLLM(), concurrency=2)
    assert failures == []
    by_handle = {p.creator_handle: p for p in profiles}

    alice = by_handle["alice"]
    assert alice.primary_pillar == "business_audit"
    assert alice.secondary_pillars == ["growth_in_the_wild"]
    assert alice.dominant_delivery_style == "in_person_walkthrough"
    assert alice.avg_wpm == pytest.approx(200.0)
    assert alice.avg_duration_seconds == pytest.approx(50.0)
    assert alice.top_outlier_ratio == 12.0
    assert alice.reference_role == "hybrid"

    bob = by_handle["bob"]
    assert bob.primary_pillar == "personal"
    assert bob.dominant_delivery_style == "unclear"

    md = render_creators_scorecard_markdown(profiles)
    assert "# Creator & 6-Pillar Coverage Scorecard" in md
    assert "@alice" in md
    assert "`data` | 0 | 0.0 | - | **GAP (add creators)**" in md
