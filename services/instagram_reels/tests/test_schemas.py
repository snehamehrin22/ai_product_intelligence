"""Tests for schemas, URL extraction, and Apify item parsing."""

import pytest
from pydantic import ValidationError

from instagram_reels.apify_client import parse_apify_reel
from instagram_reels.repository import normalize_supabase_url
from instagram_reels.schemas import extract_shortcode, normalize_handle


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("@Sneha.Mehrin", "sneha.mehrin"),
        ("  CREATOR_1  ", "creator_1"),
        ("https://www.instagram.com/some.creator/?hl=en", "some.creator"),
        ("instagram.com/another_one/", "another_one"),
    ],
)
def test_normalize_handle(raw: str, expected: str) -> None:
    assert normalize_handle(raw) == expected


@pytest.mark.parametrize("bad", ["", "@", "bad handle!", "https://instagram.com/"])
def test_normalize_handle_rejects_invalid(bad: str) -> None:
    with pytest.raises(ValueError):
        normalize_handle(bad)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://www.instagram.com/reel/CxYz12345/?igsh=abc", "CxYz12345"),
        ("https://instagram.com/reels/DR98765ab/", "DR98765ab"),
        ("https://www.instagram.com/someuser/reel/PQ112233/", "PQ112233"),
        ("https://www.instagram.com/p/AB123456/", "AB123456"),
        ("CxYz12345", "CxYz12345"),
    ],
)
def test_extract_shortcode(url: str, expected: str) -> None:
    assert extract_shortcode(url) == expected


def test_parse_apify_reel_requires_video_play_count() -> None:
    with pytest.raises(ValueError, match="videoPlayCount"):
        parse_apify_reel(
            {
                "shortCode": "REEL001",
                "ownerUsername": "Creator",
                "videoViewCount": 5000,  # wrong field; must not fall back
                "videoPlayCount": None,
            }
        )


def test_parse_apify_reel_rejects_negative_views() -> None:
    with pytest.raises((ValueError, ValidationError)):
        parse_apify_reel(
            {
                "shortCode": "REEL001",
                "ownerUsername": "Creator",
                "videoPlayCount": -1,
            }
        )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://abc123.supabase.co", "https://abc123.supabase.co"),
        ("https://abc123.supabase.co/rest/v1/", "https://abc123.supabase.co"),
        ("https://supabase.com/dashboard/project/abc123", "https://abc123.supabase.co"),
    ],
)
def test_normalize_supabase_url(raw: str, expected: str) -> None:
    assert normalize_supabase_url(raw) == expected


def test_apify_run_dataset_id_handles_pydantic_run_model() -> None:
    from types import SimpleNamespace
    from instagram_reels.apify_client import ApifyScraperClient

    class FakeActor:
        def call(self, run_input):
            return SimpleNamespace(default_dataset_id="ds_123")

    class FakeDataset:
        def iterate_items(self):
            return [{"shortCode": "X1"}]

    client = ApifyScraperClient("fake-key")
    client._client = SimpleNamespace(
        actor=lambda _id: FakeActor(),
        dataset=lambda ds_id: FakeDataset() if ds_id == "ds_123" else None,
    )
    assert client._run_dataset_items("apify/instagram-scraper", {}) == [{"shortCode": "X1"}]
