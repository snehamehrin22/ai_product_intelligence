"""Apify scraper client with budget checks and strict Pydantic parsing."""

from typing import Any, Dict, List, Optional, Protocol

import httpx
from apify_client import ApifyClient
from pydantic import ValidationError

from .schemas import ReelMetadata, canonical_reel_url, normalize_handle

APIFY_API_BASE = "https://api.apify.com/v2"
REEL_SCRAPER_ACTOR = "apify/instagram-reel-scraper"
POST_SCRAPER_ACTOR = "apify/instagram-scraper"
PROFILE_SCRAPER_ACTOR = "apify/instagram-profile-scraper"


class BudgetError(RuntimeError):
    """Raised when remaining Apify credit is below the required safety floor."""


class ScraperError(RuntimeError):
    """Raised when Apify fails or returns no usable data."""


class ScraperClient(Protocol):
    """Protocol for Instagram scraping so tests can inject a fake."""

    def check_budget(self, min_usd: float) -> float: ...
    def fetch_single_reel(self, url: str) -> ReelMetadata: ...
    def fetch_creator_reels(self, handle: str, limit: int) -> List[ReelMetadata]: ...
    def fetch_creator_profile(self, handle: str) -> Dict[str, Any]: ...


def parse_apify_reel(item: Dict[str, Any]) -> ReelMetadata:
    """Validate one raw Apify Instagram item into ReelMetadata.

    Always reads ``videoPlayCount`` (Apify leaves ``videoViewCount`` null).
    """
    shortcode = item.get("shortCode") or item.get("code") or ""
    if not shortcode:
        raise ValueError("missing shortCode")

    views = item.get("videoPlayCount")
    if views is None:
        raise ValueError("missing videoPlayCount")

    return ReelMetadata(
        shortcode=shortcode,
        url=item.get("url") or canonical_reel_url(shortcode),
        handle=item.get("ownerUsername") or "",
        views=int(views),
        likes=item.get("likesCount"),
        comments=item.get("commentsCount"),
        duration_seconds=item.get("videoDuration"),
        posted_at=str(item.get("timestamp") or ""),
        caption=item.get("caption") or "",
        video_url=item.get("videoUrl"),
        audio_url=item.get("audioUrl"),
    )


class ApifyScraperClient:
    """Live Apify scraper client backed by ``apify-client`` and ``httpx``."""

    def __init__(self, api_key: str) -> None:
        if not api_key:
            raise ScraperError("APIFY_API_KEY is not configured")
        self._api_key = api_key
        self._client = ApifyClient(api_key)

    def check_budget(self, min_usd: float) -> float:
        """Verify remaining Apify monthly credit meets ``min_usd``."""
        resp = httpx.get(
            f"{APIFY_API_BASE}/users/me/limits",
            headers={"Authorization": f"Bearer {self._api_key}"},
            timeout=20.0,
        )
        if resp.status_code != 200:
            raise ScraperError(f"Apify limits check failed with HTTP {resp.status_code}")

        data = resp.json().get("data", {})
        max_usd = float(data.get("limits", {}).get("maxMonthlyUsageUsd", 0.0))
        used_usd = float(data.get("current", {}).get("monthlyUsageUsd", 0.0))
        remaining = round(max_usd - used_usd, 4)
        if remaining < min_usd:
            raise BudgetError(
                f"Apify remaining monthly budget ${remaining:.2f} is below floor ${min_usd:.2f}"
            )
        return remaining

    def _run_dataset_items(self, actor_id: str, run_input: Dict[str, Any]) -> List[Dict[str, Any]]:
        run = self._client.actor(actor_id).call(run_input=run_input)
        dataset_id = (
            run.get("defaultDatasetId") or run.get("default_dataset_id")
            if isinstance(run, dict)
            else getattr(run, "default_dataset_id", None) or getattr(run, "defaultDatasetId", None)
        )
        if not dataset_id:
            raise ScraperError(f"Apify actor {actor_id} returned no datasetId")
        return list(self._client.dataset(dataset_id).iterate_items())

    def fetch_single_reel(self, url: str) -> ReelMetadata:
        """Fetch metadata and download URLs for one Instagram reel URL."""
        items = self._run_dataset_items(
            POST_SCRAPER_ACTOR,
            {"directUrls": [url], "resultsType": "posts", "resultsLimit": 1},
        )
        if not items:
            raise ScraperError(f"Apify returned no data for reel {url}")
        try:
            return parse_apify_reel(items[0])
        except (ValidationError, ValueError) as exc:
            raise ScraperError(f"Invalid reel payload from Apify for {url}: {exc}") from exc

    def fetch_creator_reels(self, handle: str, limit: int) -> List[ReelMetadata]:
        """Fetch recent reels for one creator, skipping malformed/non-reel items."""
        clean = normalize_handle(handle)
        items = self._run_dataset_items(
            REEL_SCRAPER_ACTOR,
            {
                "username": [clean],
                "resultsLimit": limit,
                "skipPinnedPosts": True,
                "skipTrialReels": True,
            },
        )
        parsed: List[ReelMetadata] = []
        for item in items:
            try:
                parsed.append(parse_apify_reel(item))
            except (ValidationError, ValueError):
                continue
        if not parsed:
            raise ScraperError(f"Apify returned no valid reels for @{clean}")
        return parsed

    def fetch_creator_profile(self, handle: str) -> Dict[str, Any]:
        """Fetch profile summary (e.g., ``followersCount``) for a creator."""
        clean = normalize_handle(handle)
        items = self._run_dataset_items(PROFILE_SCRAPER_ACTOR, {"usernames": [clean]})
        return items[0] if items else {}
