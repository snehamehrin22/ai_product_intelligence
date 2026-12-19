"""Offline tests for read-only Notion `Instagram Reference` sync."""

import json
from typing import Any, Dict, List

import httpx
import pytest

from conftest import FakeNotionSource, FakeScraper, FakeTranscriber, InMemoryReelRepository, make_reel
from instagram_reels.notion_client import NotionAPIClient, normalize_notion_database_id
from instagram_reels.schemas import NotionReferenceRow


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("ce3543c8-bf3e-4c49-9c13-ec3d336edb41", "ce3543c8-bf3e-4c49-9c13-ec3d336edb41"),
        ("ce3543c8bf3e4c499c13ec3d336edb41", "ce3543c8-bf3e-4c49-9c13-ec3d336edb41"),
        (
            "https://app.notion.com/p/ce3543c8bf3e4c499c13ec3d336edb41?v=cf86b517ca8b467eaf239dcbc51d3aa2",
            "ce3543c8-bf3e-4c49-9c13-ec3d336edb41",
        ),
    ],
)
def test_normalize_notion_database_id(raw: str, expected: str) -> None:
    assert normalize_notion_database_id(raw) == expected


def test_normalize_notion_database_id_rejects_invalid() -> None:
    with pytest.raises(ValueError):
        normalize_notion_database_id("not-a-notion-id")


def test_notion_api_client_paginates_filters_and_never_writes() -> None:
    requests_seen: List[Dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/v1/databases/ce3543c8-bf3e-4c49-9c13-ec3d336edb41/query"
        assert request.headers["Authorization"] == "Bearer ntn_test"
        body = json.loads(request.content.decode("utf-8"))
        requests_seen.append(body)

        if "start_cursor" not in body:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "page-1",
                            "properties": {
                                "Title": {"title": [{"plain_text": "Playground"}]},
                                "Link": {"url": "https://www.instagram.com/reel/DfHw_d7hKsC/"},
                                "Creator": {"rich_text": [{"plain_text": "@aevytvdaily"}]},
                                "Category": {"select": {"name": "Business Audit Styles"}},
                                "Summary": {"rich_text": [{"plain_text": "Brain Candy"}]},
                            },
                        }
                    ],
                    "has_more": True,
                    "next_cursor": "cur-2",
                },
            )
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": "page-2",
                        "properties": {
                            "Title": {"title": [{"plain_text": "Saved reel"}]},
                            "Link": {"url": None},
                            "Creator": {"rich_text": [{"plain_text": "@deathtostock"}]},
                            "Category": {"select": {"name": "Business Audit Styles"}},
                            "Summary": {"rich_text": []},
                        },
                    }
                ],
                "has_more": False,
                "next_cursor": None,
            },
        )

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as http_client:
        client = NotionAPIClient(api_key="ntn_test", http_client=http_client)
        rows = client.fetch_reference_rows(
            "https://app.notion.com/p/ce3543c8bf3e4c499c13ec3d336edb41?v=cf86",
            category="Business Audit Styles",
        )

    assert len(requests_seen) == 2
    assert requests_seen[0]["filter"] == {
        "property": "Category",
        "select": {"equals": "Business Audit Styles"},
    }
    assert requests_seen[1]["start_cursor"] == "cur-2"
    assert len(rows) == 2
    assert rows[0].link == "https://www.instagram.com/reel/DfHw_d7hKsC/"
    assert rows[0].creator == "@aevytvdaily"
    assert rows[1].link is None


def test_sync_from_notion_reels_creators_and_both(make_service) -> None:
    rows = [
        NotionReferenceRow(
            page_id="p1",
            title="Aevy",
            link="https://www.instagram.com/reel/R0011/",
            creator="@aevytvdaily",
            category="Business Audit Styles",
        ),
        NotionReferenceRow(
            page_id="p2",
            title="Duplicate R0011",
            link="https://www.instagram.com/reel/R0011/?igsh=abc",
            creator="@aevytvdaily",
            category="Business Audit Styles",
        ),
        NotionReferenceRow(
            page_id="p3",
            title="Empty Link Row",
            link=None,
            creator="@deathtostock",
            category="Business Audit Styles",
        ),
        NotionReferenceRow(
            page_id="p4",
            title="Post /p/ Row",
            link="https://www.instagram.com/p/P0022/",
            creator="@eugbrandstrat",
            category="Business Audit Styles",
        ),
        NotionReferenceRow(
            page_id="p5",
            title="Other Category",
            link="https://www.instagram.com/reel/R9999/",
            creator="@other",
            category="AI Teaching",
        ),
    ]

    repo = InMemoryReelRepository()

    class MultiScraper(FakeScraper):
        def fetch_single_reel(self, url: str):
            code = "R0011" if "R0011" in url else "P0022"
            return make_reel(code, handle="aevytvdaily" if code == "R0011" else "eugbrandstrat")

    scraper = MultiScraper(
        creator_reels=[
            make_reel("C1000", handle="aevytvdaily", views=1000, days_ago=15),
            make_reel("C1100", handle="aevytvdaily", views=8000, days_ago=12),
        ]
    )
    notion = FakeNotionSource(rows=rows)
    svc = make_service(scraper=scraper, transcriber=FakeTranscriber(), repo=repo, notion=notion)

    # Mode: reels with Category filter
    res_reels = svc.sync_from_notion(mode="reels", category="Business Audit Styles", limit=10)
    assert res_reels.scanned_rows == 4
    assert [r.shortcode for r in res_reels.reels_ingested] == ["R0011", "P0022"]
    assert res_reels.reels_skipped == []
    assert any("Empty Link Row" in msg for msg in res_reels.skipped_rows)

    # Re-running skips already ingested reels (zero extra Apify calls)
    res_again = svc.sync_from_notion(mode="reels", category="Business Audit Styles", limit=10)
    assert [r.shortcode for r in res_again.reels_skipped] == ["R0011", "P0022"]
    assert res_again.reels_ingested == []

    # Mode: both (respects limit across unique creators)
    res_both = svc.sync_from_notion(mode="both", category="Business Audit Styles", limit=2, top_n=1)
    assert len(res_both.creators) == 2
    assert [c.handle for c in res_both.creators] == ["aevytvdaily", "deathtostock"]
