"""Tests for creator outlier scoring."""

from datetime import datetime, timezone

from instagram_reels.scoring import score_reels
from conftest import make_reel


def test_score_reels_excludes_young_reels_from_median() -> None:
    now = datetime.now(timezone.utc)
    reels = [
        make_reel("MAT1", views=1000, days_ago=20),
        make_reel("MAT2", views=2000, days_ago=18),
        make_reel("MAT3", views=3000, days_ago=15),
        make_reel("MAT4", views=4000, days_ago=12),
        make_reel("MAT5", views=10000, days_ago=10),
        make_reel("NEW1", views=50000, days_ago=2),  # < 7 days old -> excluded from median & ranked after mature
    ]
    median, scored = score_reels(reels, as_of=now)

    assert median == 3000.0
    assert [s.reel.shortcode for s in scored] == ["MAT5", "MAT4", "MAT3", "MAT2", "MAT1", "NEW1"]
    assert scored[0].outlier_ratio == 3.333
    assert scored[0].eligible is True
    assert scored[-1].outlier_ratio is None
    assert scored[-1].eligible is False


def test_score_reels_falls_back_to_views_when_all_reels_too_new() -> None:
    now = datetime.now(timezone.utc)
    reels = [
        make_reel("YOUNG_LOW", views=500, days_ago=1),
        make_reel("YOUNG_HIGH", views=9000, days_ago=2),
    ]
    median, scored = score_reels(reels, as_of=now)

    assert median is None
    assert [s.reel.shortcode for s in scored] == ["YOUNG_HIGH", "YOUNG_LOW"]
