"""Tests for FastAPI HTTP endpoints, Bearer auth, and MCP tool registration."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from instagram_reels.config import Settings
from instagram_reels.mcp_server import create_mcp_server
from conftest import FakeNotionSource, FakeScraper, FakeTranscriber, InMemoryReelRepository, make_reel
from instagram_reels.schemas import NotionReferenceRow


def test_api_auth_ingest_jobs_and_search(make_service) -> None:
    from instagram_reels.api import create_app

    repo = InMemoryReelRepository()
    scraper = FakeScraper(
        single_reel=make_reel("HTTP1", handle="muse_creator", views=8000),
        creator_reels=[
            make_reel("C1", handle="muse_creator", views=1000, days_ago=20),
            make_reel("C2", handle="muse_creator", views=5000, days_ago=15),
        ],
    )
    svc = make_service(scraper=scraper, transcriber=FakeTranscriber(), repo=repo)
    settings = Settings(service_api_key="secret-token", dropbox_mode="local")
    app = create_app(service_factory=lambda: svc, settings=settings)

    with TestClient(app) as client:
        # Health is unauthenticated
        h = client.get("/health")
        assert h.status_code == 200
        assert h.json()["status"] == "ok"

        # Protected endpoints reject missing/bad bearer token
        assert client.get("/v1/reels").status_code == 401
        assert client.get("/v1/reels", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert client.post("/mcp", headers={"Authorization": "Bearer wrong"}).status_code == 401

        headers = {"Authorization": "Bearer secret-token"}

        # Single reel ingest (sync)
        r = client.post(
            "/v1/reels/ingest",
            headers=headers,
            json={"url": "https://www.instagram.com/reel/HTTP1/"},
        )
        assert r.status_code == 200
        assert r.json()["status"] == "ingested"
        assert r.json()["shortcode"] == "HTTP1"

        # Creator ingest (async default -> TestClient runs BackgroundTasks before returning)
        c = client.post(
            "/v1/creators/ingest",
            headers=headers,
            json={"handle": "muse_creator", "top_n": 1, "scan_limit": 10},
        )
        assert c.status_code == 202
        job_id = c.json()["id"]

        job = client.get(f"/v1/jobs/{job_id}", headers=headers)
        assert job.status_code == 200
        assert job.json()["status"] == "completed"
        assert job.json()["result"]["ingested"][0]["shortcode"] == "C2"

        # Search saved scripts
        search = client.get("/v1/reels?q=C2&min_outlier_ratio=1.5", headers=headers)
        assert search.status_code == 200
        rows = search.json()
        assert len(rows) == 1
        assert rows[0]["shortcode"] == "C2"


async def test_mcp_tools_execute_cleanly(make_service) -> None:
    repo = InMemoryReelRepository()
    scraper = FakeScraper(single_reel=make_reel("MCP01", handle="mcp_user", views=4500))
    svc = make_service(scraper=scraper, transcriber=FakeTranscriber(), repo=repo)
    mcp = create_mcp_server(service_factory=lambda: svc)

    tools = await mcp.list_tools()
    names = {t.name for t in tools}
    assert {"ingest_reel", "ingest_creator", "search_reels", "get_job_status"} <= names

    await mcp.call_tool("ingest_reel", {"url": "https://www.instagram.com/reel/MCP01/"})
    saved = repo.get_reel("MCP01")
    assert saved is not None
    assert saved.script == "Hook script for MCP01"

    res = await mcp.call_tool("search_reels", {"query": "MCP01"})
    payload_text = res.content[0].text
    items = json.loads(payload_text)
    assert len(items) == 1
    assert items[0]["shortcode"] == "MCP01"


async def test_api_and_mcp_notion_sync(make_service) -> None:
    from instagram_reels.api import create_app

    repo = InMemoryReelRepository()
    notion = FakeNotionSource(
        rows=[
            NotionReferenceRow(
                page_id="n1",
                title="Sample Notion Reel",
                link="https://www.instagram.com/reel/NTN01/",
                creator="@aevytvdaily",
                category="Business Audit Styles",
            )
        ]
    )
    scraper = FakeScraper(single_reel=make_reel("NTN01", handle="aevytvdaily", views=9500))
    svc = make_service(scraper=scraper, transcriber=FakeTranscriber(), repo=repo, notion=notion)

    app = create_app(service_factory=lambda: svc, settings=Settings(service_api_key="k1"))
    with TestClient(app) as client:
        assert client.post("/v1/notion/sync", json={"mode": "reels"}).status_code == 401
        r = client.post(
            "/v1/notion/sync",
            headers={"Authorization": "Bearer k1"},
            json={"mode": "reels", "category": "Business Audit Styles", "limit": 5},
        )
        assert r.status_code == 202
        job = client.get(f"/v1/jobs/{r.json()['id']}", headers={"Authorization": "Bearer k1"}).json()
        assert job["status"] == "completed"
        assert job["result"]["reels_ingested"][0]["shortcode"] == "NTN01"

    mcp = create_mcp_server(service_factory=lambda: svc)
    tools = {t.name for t in await mcp.list_tools()}
    assert "sync_notion_references" in tools
    mcp_res = await mcp.call_tool(
        "sync_notion_references",
        {"mode": "reels", "category": "Business Audit Styles", "limit": 5},
    )
    parsed = json.loads(mcp_res.content[0].text)
    assert parsed["reels_skipped"][0]["shortcode"] == "NTN01"
