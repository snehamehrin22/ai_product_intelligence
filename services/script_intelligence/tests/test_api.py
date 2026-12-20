"""Offline tests for FastAPI HTTP endpoints, auth (Bearer + secret path), CORS, and Streamable HTTP /mcp."""

import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

from fastapi.testclient import TestClient

from script_intelligence.api import create_app
from script_intelligence.config import Settings
from script_intelligence.mcp_server import create_mcp_server
from script_intelligence.schemas import (
    DiscoveredPattern,
    MatchedPattern,
    MatchedReferenceReel,
    MatchedVoiceSample,
    PatternRun,
    SourceReel,
)
from script_intelligence.voice import default_sneha_voice_profile, default_sneha_voice_samples


class FakeEmbedder:
    def embed_texts(self, texts: Sequence[str]) -> List[List[float]]:
        return [[0.1, 0.2, 0.3] for _ in texts]


class InMemoryScriptIntelRepo:
    def __init__(self) -> None:
        self.run = PatternRun(
            id="run-123",
            scope="full",
            reel_count=2,
            creator_count=2,
            cheap_model="openai:gpt-4.1-mini",
            embedding_model="openai:text-embedding-3-small",
            frontier_model="openai:gpt-4.1",
        )
        self.patterns = [
            DiscoveredPattern(
                id="pat-hook-1",
                run_id="run-123",
                dimension="hook",
                name="Provocative Paradox",
                slug="provocative-paradox",
                description="Opens with a counterintuitive observation.",
                template="[Unexpected fact] yet [opposite result].",
                beat_blueprint=["Fact", "Twist"],
                pillars=["business_audit"],
                tone_modes=["conversational_storyteller"],
                delivery_styles=["voiceover_breakdown"],
                goals=["outreach_audit"],
                best_paired_with={"body_framework": [{"name": "Brand Evolution", "count": 5}]},
                reel_count=12,
                creator_count=6,
                median_outlier_ratio=2.4,
                example_shortcodes=["SC1"],
                member_shortcodes=["SC1"],
            )
        ]
        self.reels = [
            SourceReel(
                shortcode="SC1",
                creator_handle="sample_creator",
                url="https://www.instagram.com/reel/SC1/",
                views=50000,
                duration_seconds=62.0,
                outlier_ratio=4.2,
                script="A $27 sandwich and a 30-minute line shouldn't work.",
                dropbox_path="Instagram Reference/Reels/sample_creator/SC1.mp4",
            )
        ]
        self.profile = default_sneha_voice_profile()
        self.samples = default_sneha_voice_samples()

    def list_transcribed_reels(self, min_words: int = 25):
        return self.reels

    def list_dissections(self, analysis_version: str = "v1"):
        return []

    def upsert_dissection(self, dissection):
        return dissection

    def upsert_creator_profiles(self, profiles):
        return len(profiles)

    def list_creator_profiles(self):
        return []

    def upsert_voice_profile(self, profile):
        self.profile = profile
        return profile

    def get_voice_profile(self, slug: str = "sneha"):
        return self.profile if slug == "sneha" else None

    def upsert_voice_samples(self, samples):
        self.samples = list(samples)
        return len(samples)

    def list_voice_samples(self, profile_slug: str = "sneha", pillar: Optional[str] = None):
        if pillar:
            return [s for s in self.samples if s.pillar == pillar]
        return list(self.samples)

    def update_dissection_rag_fields(self, updates: Sequence[Tuple[str, Dict[str, Any]]]) -> int:
        return len(updates)

    def update_pattern_rag_fields(self, pattern_id: str, fields: Dict[str, Any]) -> None:
        return None

    def update_voice_sample_embedding(self, sample_key: str, embedding: Sequence[float]) -> None:
        return None

    def list_patterns_for_run(
        self,
        run_id: str,
        dimension: Optional[str] = None,
        pillar: Optional[str] = None,
        tone_mode: Optional[str] = None,
    ) -> List[DiscoveredPattern]:
        if run_id != self.run.id:
            return []
        rows = self.patterns
        if dimension:
            rows = [p for p in rows if p.dimension == dimension]
        if pillar:
            rows = [p for p in rows if pillar in p.pillars]
        if tone_mode:
            rows = [p for p in rows if tone_mode in p.tone_modes]
        return rows

    def match_script_patterns(
        self,
        query_embedding: Sequence[float],
        run_id: str,
        dimension: Optional[str] = None,
        pillar: Optional[str] = None,
        tone_mode: Optional[str] = None,
        match_count: int = 5,
    ) -> List[MatchedPattern]:
        if dimension and dimension != "hook":
            return []
        return [
            MatchedPattern(
                id="pat-hook-1",
                run_id=run_id,
                dimension="hook",
                name="Provocative Paradox",
                slug="provocative-paradox",
                description="Opens with a counterintuitive observation.",
                template="[Unexpected fact] yet [opposite result].",
                beat_blueprint=["Fact", "Twist"],
                pillars=["business_audit"],
                tone_modes=["conversational_storyteller"],
                delivery_styles=["voiceover_breakdown"],
                goals=["outreach_audit"],
                best_paired_with={"body_framework": [{"name": "Brand Evolution", "count": 5}]},
                reel_count=12,
                creator_count=6,
                median_outlier_ratio=2.4,
                example_shortcodes=["SC1"],
                similarity=0.88,
                hybrid_score=0.91,
            )
        ][:match_count]

    def match_reference_reels(
        self,
        query_embedding: Sequence[float],
        pillar: Optional[str] = None,
        tone_mode: Optional[str] = None,
        delivery_style: Optional[str] = None,
        min_outlier: Optional[float] = 1.5,
        match_count: int = 5,
    ) -> List[MatchedReferenceReel]:
        return [
            MatchedReferenceReel(
                shortcode="SC1",
                creator_handle="sample_creator",
                url="https://www.instagram.com/reel/SC1/",
                outlier_ratio=4.2,
                views=50000,
                duration_seconds=62.0,
                wpm=185.0,
                primary_pillar="business_audit",
                tone_mode="conversational_storyteller",
                delivery_style="voiceover_breakdown",
                hook_text="A $27 sandwich and a 30-minute line shouldn't work.",
                narrative_shape="Paradox -> craft proof -> takeaway",
                similarity=0.85,
                hybrid_score=0.89,
            )
        ][:match_count]

    def match_voice_samples(
        self,
        query_embedding: Sequence[float],
        profile_slug: str = "sneha",
        pillar: Optional[str] = None,
        tone_mode: Optional[str] = None,
        match_count: int = 3,
    ) -> List[MatchedVoiceSample]:
        s = self.samples[0]
        return [
            MatchedVoiceSample(
                sample_key=s.sample_key,
                title=s.title,
                pillar=s.pillar,
                tone_mode=s.tone_mode,
                delivery_style=s.delivery_style,
                voice_notes=s.voice_notes,
                approved_script=s.approved_script,
                similarity=0.82,
                hybrid_score=0.86,
            )
        ][:match_count]

    def get_reels_by_shortcodes(self, shortcodes: Sequence[str]) -> List[SourceReel]:
        wanted = set(shortcodes)
        return [r for r in self.reels if r.shortcode in wanted]

    def save_pattern_run(self, run, patterns):
        self.run = run
        self.patterns = list(patterns)
        return run, list(patterns)

    def get_latest_pattern_run(self):
        return self.run, list(self.patterns)


def _parse_mcp_response(resp) -> Dict[str, Any]:
    content_type = resp.headers.get("content-type", "")
    if "application/json" in content_type:
        return resp.json()
    for line in resp.text.splitlines():
        if line.startswith("data: "):
            return json.loads(line[len("data: ") :])
    raise AssertionError(f"Could not parse MCP response ({content_type}): {resp.text!r}")


def _make_test_app(
    service_api_key: str = "secret-bearer",
    mcp_path_token: str = "secret-path-token",
):
    repo = InMemoryScriptIntelRepo()
    embedder = FakeEmbedder()
    settings = Settings(
        service_api_key=service_api_key,
        mcp_path_token=mcp_path_token,
    )
    app = create_app(
        repo_factory=lambda: repo,
        embedder_factory=lambda: embedder,
        settings=settings,
    )
    return app, repo


def test_rest_endpoints_and_bearer_auth() -> None:
    app, _ = _make_test_app()
    with TestClient(app) as client:
        # Health is unauthenticated
        h = client.get("/health")
        assert h.status_code == 200
        assert h.json() == {
            "status": "ok",
            "service": "script-intelligence",
            "auth_enabled": True,
        }

        # Protected endpoints reject missing/wrong bearer token
        assert client.get("/v1/patterns").status_code == 401
        assert client.post("/v1/rag/query", json={"draft_or_idea": "sandwich line"}).status_code == 401
        assert client.get("/v1/voice").status_code == 401
        assert (
            client.get("/v1/patterns", headers={"Authorization": "Bearer wrong"}).status_code
            == 401
        )
        assert (
            client.post(
                "/mcp",
                headers={"Authorization": "Bearer wrong"},
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            ).status_code
            == 401
        )

        headers = {"Authorization": "Bearer secret-bearer"}

        # RAG query
        rag = client.post(
            "/v1/rag/query",
            headers=headers,
            json={
                "draft_or_idea": "A bakery famous for wholesale toast",
                "pillar": "business_audit",
                "tone_mode": "conversational_storyteller",
                "top_k": 3,
            },
        )
        assert rag.status_code == 200
        rag_body = rag.json()
        assert "Provocative Paradox" in rag_body["markdown"]
        assert rag_body["bundle"]["run_id"] == "run-123"

        # List patterns
        pats = client.get("/v1/patterns?dimension=hook&pillar=business_audit", headers=headers)
        assert pats.status_code == 200
        items = pats.json()
        assert len(items) == 1
        assert items[0]["slug"] == "provocative-paradox"

        # Pattern examples (found + 404)
        ex = client.get("/v1/patterns/provocative-paradox/examples?limit=2", headers=headers)
        assert ex.status_code == 200
        assert ex.json()[0]["shortcode"] == "SC1"

        missing = client.get("/v1/patterns/does-not-exist/examples", headers=headers)
        assert missing.status_code == 404

        # Voice OS
        voice = client.get(
            "/v1/voice?pillar=business_audit&tone_mode=conversational_storyteller",
            headers=headers,
        )
        assert voice.status_code == 200
        assert voice.json()["profile_slug"] == "sneha"
        assert "VOICE OS: Sneha Mehrin" in voice.json()["prompt_block"]


def test_mcp_streamable_http_roundtrip_remote_host() -> None:
    app, _ = _make_test_app()
    remote_headers = {
        "Authorization": "Bearer secret-bearer",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
        "Host": "script-intel.up.railway.app",
    }

    with TestClient(app) as client:
        # 1. initialize (no 307 redirect, remote Host accepted)
        init_resp = client.post(
            "/mcp",
            headers=remote_headers,
            follow_redirects=False,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "pytest-client", "version": "0.1.0"},
                },
            },
        )
        assert init_resp.status_code == 200
        init_data = _parse_mcp_response(init_resp)
        assert "result" in init_data
        assert "script-intelligence" in init_data["result"]["serverInfo"]["name"]

        # 2. tools/list
        list_resp = client.post(
            "/mcp",
            headers=remote_headers,
            follow_redirects=False,
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        )
        assert list_resp.status_code == 200
        tools = {t["name"] for t in _parse_mcp_response(list_resp)["result"]["tools"]}
        assert {
            "retrieve_script_context",
            "list_patterns",
            "get_pattern_examples",
            "get_voice_os",
        } <= tools

        # 3. tools/call: get_voice_os
        voice_resp = client.post(
            "/mcp",
            headers=remote_headers,
            follow_redirects=False,
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "get_voice_os",
                    "arguments": {
                        "pillar": "business_audit",
                        "tone_mode": "conversational_storyteller",
                    },
                },
            },
        )
        assert voice_resp.status_code == 200
        voice_payload = _parse_mcp_response(voice_resp)["result"]
        assert "VOICE OS: Sneha Mehrin" in voice_payload["content"][0]["text"]

        # 4. tools/call: retrieve_script_context
        rag_resp = client.post(
            "/mcp",
            headers=remote_headers,
            follow_redirects=False,
            json={
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "retrieve_script_context",
                    "arguments": {
                        "draft_or_idea": "Toronto sourdough bakery audit",
                        "pillar": "business_audit",
                        "top_k": 2,
                    },
                },
            },
        )
        assert rag_resp.status_code == 200
        rag_payload = _parse_mcp_response(rag_resp)["result"]
        assert "Provocative Paradox" in rag_payload["content"][0]["text"]


def test_mcp_secret_path_token_and_cors_preflight() -> None:
    app, _ = _make_test_app(
        service_api_key="secret-bearer",
        mcp_path_token="my-secret-connector-path",
    )
    base_headers = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
        "Host": "script-intel.up.railway.app",
    }

    with TestClient(app) as client:
        # CORS preflight bypasses auth
        opt = client.options(
            "/mcp",
            headers={
                "Origin": "https://claude.ai",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,authorization",
            },
        )
        assert opt.status_code == 200
        assert opt.headers.get("access-control-allow-origin") == "*"

        # Secret path works without Authorization header
        ok = client.post(
            "/mcp/my-secret-connector-path",
            headers=base_headers,
            follow_redirects=False,
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        )
        assert ok.status_code == 200
        tools = {t["name"] for t in _parse_mcp_response(ok)["result"]["tools"]}
        assert "retrieve_script_context" in tools

        # Wrong secret path returns 401
        bad = client.post(
            "/mcp/wrong-token",
            headers=base_headers,
            follow_redirects=False,
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        )
        assert bad.status_code == 401


async def test_mcp_server_direct_tool_calls() -> None:
    repo = InMemoryScriptIntelRepo()
    mcp = create_mcp_server(
        repo_factory=lambda: repo,
        embedder_factory=FakeEmbedder,
    )
    tools = await mcp.list_tools()
    names = {t.name for t in tools}
    assert {
        "retrieve_script_context",
        "list_patterns",
        "get_pattern_examples",
        "get_voice_os",
    } <= names

    res = await mcp.call_tool(
        "get_voice_os",
        {"pillar": "business_audit", "tone_mode": "conversational_storyteller"},
    )
    assert "VOICE OS: Sneha Mehrin" in res.content[0].text
