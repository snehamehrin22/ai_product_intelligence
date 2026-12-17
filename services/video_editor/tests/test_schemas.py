"""Tests for Pydantic schema validation."""

import pytest
from pydantic import ValidationError

from video_editor.schemas import CutSegment, EditPlan


def test_cut_segment_rejects_invalid_range() -> None:
    with pytest.raises(ValidationError):
        CutSegment(source_index=0, start_s=2.0, end_s=1.5)


def test_edit_plan_computes_total_duration() -> None:
    plan = EditPlan(
        segments=[
            CutSegment(source_index=0, start_s=0.0, end_s=1.25),
            CutSegment(source_index=0, start_s=2.0, end_s=3.5, zoom_scale=1.14),
        ]
    )
    assert plan.total_duration_s == pytest.approx(2.75)
