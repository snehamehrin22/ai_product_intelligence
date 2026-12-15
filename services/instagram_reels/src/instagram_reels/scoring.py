"""Outlier scoring against a creator's mature-reel median views."""

import statistics
from datetime import datetime, timezone
from typing import List, Optional, Tuple

from .schemas import ReelMetadata, ScoredReel

MIN_AGE_DAYS = 7.0
MIN_MATURE_REELS = 5


def age_in_days(posted_at: str, as_of: datetime) -> Optional[float]:
    """Compute reel age in days from ISO timestamp, or None if missing/invalid."""
    if not posted_at:
        return None
    try:
        posted = datetime.fromisoformat(posted_at.replace("Z", "+00:00"))
    except ValueError:
        return None
    if posted.tzinfo is None:
        posted = posted.replace(tzinfo=timezone.utc)
    return (as_of - posted).total_seconds() / 86400.0


def score_reels(
    reels: List[ReelMetadata],
    as_of: Optional[datetime] = None,
    min_age_days: float = MIN_AGE_DAYS,
    min_mature: int = MIN_MATURE_REELS,
) -> Tuple[Optional[float], List[ScoredReel]]:
    """Compute creator median views (mature reels only) and rank reels by outlier ratio.

    Mature reels (age >= ``min_age_days``) are ranked first by descending ``outlier_ratio``.
    Young reels (or reels missing timestamps) follow sorted by descending ``views``, so
    even brand-new creators still yield their best-performing recent clips.
    """
    ref_time = as_of or datetime.now(timezone.utc)
    ages = {r.shortcode: age_in_days(r.posted_at, ref_time) for r in reels}
    mature = [
        r for r in reels if ages[r.shortcode] is not None and ages[r.shortcode] >= min_age_days  # type: ignore[operator]
    ]
    median = float(statistics.median(r.views for r in mature)) if mature else None
    low_sample = len(mature) < min_mature

    scored: List[ScoredReel] = []
    for reel in reels:
        age = ages[reel.shortcode]
        is_mature = age is not None and age >= min_age_days
        ratio = round(reel.views / median, 3) if (is_mature and median) else None
        scored.append(
            ScoredReel(
                reel=reel,
                age_days=round(age, 2) if age is not None else None,
                creator_median_views=median,
                outlier_ratio=ratio,
                eligible=is_mature,
                creator_low_sample=low_sample,
            )
        )

    scored.sort(
        key=lambda s: (
            s.outlier_ratio is None,
            -(s.outlier_ratio or 0.0),
            -s.reel.views,
        )
    )
    return median, scored
