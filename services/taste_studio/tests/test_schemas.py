import pytest
from pydantic import ValidationError

from taste_studio.schemas import MomentDraftInput, normalize_aspects, slugify


def test_normalize_aspects_filters_and_dedupes():
    assert normalize_aspects(["Edit", "song", "EDIT", "unknown", "captions"]) == [
        "edit",
        "song",
        "captions",
    ]


def test_slugify_basic():
    assert slugify("Love the Beat Drop!! @ 0:11") == "love-the-beat-drop-0-11"
    assert slugify("!!!") == "clip"


def test_moment_draft_rejects_inverted_range():
    with pytest.raises(ValidationError):
        MomentDraftInput(start_seconds=5.0, end_seconds=2.0, pause_seconds=3.0)


def test_moment_draft_requires_both_pin_coords():
    with pytest.raises(ValidationError):
        MomentDraftInput(start_seconds=1.0, end_seconds=2.0, pause_seconds=1.5, pin_x=0.5)


def test_moment_draft_rejects_out_of_bounds_pin():
    with pytest.raises(ValidationError):
        MomentDraftInput(start_seconds=1.0, end_seconds=2.0, pause_seconds=1.5, pin_x=1.2, pin_y=0.3)
