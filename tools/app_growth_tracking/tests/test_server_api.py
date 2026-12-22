"""Offline tests for FastAPI HTTP API, auth middleware, MCP path token, and ingest."""
import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from server.api import create_app  # noqa: E402
from server.config import Settings  # noqa: E402
from server.rpc_repository import InMemoryRpcRepository, normalize_supabase_url  # noqa: E402


def _make_client() -> tuple[TestClient, InMemoryRpcRepository]:
    repo = InMemoryRpcRepository(
        apps={
            "oura": {
                "app": {"slug": "oura", "name": "Oura Ring", "category": "Health"},
                "audit_runs": [],
                "detected_tools": [{"vendor_key": "segment"}],
                "tracked_events": [],
                "mobbin_flows": [],
                "mobbin_screens": [],
                "screen_event_links": [],
                "screen_psychology_links": [],
                "growth_insights": [],
            }
        },
        psychology=[
            {
                "number": 5,
                "slug": "anchoring-bias",
                "name": "Anchoring Bias",
                "one_liner": "Users rely heavily on the first piece of information they see",
                "category": "Information",
            },
            {
                "number": 63,
                "slug": "default-bias",
                "name": "Default Bias",
                "one_liner": "Users tend not to change an established behavior",
                "category": "Time",
            },
        ],
    )

    def fake_auditor(url: str, extra_paths=None, steps=None, timeout_ms: int = 60000):
        return {
            "audit_run": {
                "surface": "web",
                "auth_state": "logged_out",
                "consent_state": "declined",
                "device_profile": "fake",
                "summary_markdown": f"Audited {url}",
                "storage_audit": {"cookies": []},
            },
            "detected_tools": [
                {
                    "surface": "web",
                    "vendor_key": "statsig",
                    "vendor_name": "Statsig",
                    "category": "experimentation",
                    "confidence": "confirmed",
                    "evidence": "prodregistryv2.org",
                    "tls_status": "ok",
                    "purpose": "flags",
                }
            ],
            "tracked_events": [
                {
                    "surface": "web",
                    "step_label": "load",
                    "vendor_key": "statsig",
                    "event_name": "(request)",
                    "properties": {},
                    "http_method": "POST",
                    "http_status": 200,
                    "endpoint_url": "https://prodregistryv2.org/v1/rgstr",
                    "is_first_party_proxy": False,
                }
            ],
            "unknown_hosts": [],
            "globals": ["analytics"],
        }

    cfg = Settings(
        service_api_key="test-bearer-secret",
        mcp_path_token="test-mcp-path-secret",
    )
    app = create_app(repo_factory=lambda: repo, web_auditor=fake_auditor, settings=cfg)
    return TestClient(app), repo


def test_health_and_auth_guards():
    client, _ = _make_client()
    with client:
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["service"] == "app-growth-tracking"
        assert r.json()["auth_enabled"] is True

        assert client.get("/v1/apps").status_code == 401
        assert client.get("/v1/apps", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert client.post("/mcp/wrong-token", json={}).status_code == 401


def test_endpoints_and_capture_ingest():
    client, repo = _make_client()
    auth = {"Authorization": "Bearer test-bearer-secret"}
    with client:
        assert client.get("/v1/apps", headers=auth).json()[0]["slug"] == "oura"
        assert client.get("/v1/apps/oura", headers=auth).json()["app"]["name"] == "Oura Ring"
        assert client.get("/v1/apps/missing", headers=auth).status_code == 404

        psych = client.get("/v1/psychology?query=anchoring", headers=auth).json()
        assert len(psych) == 1
        assert psych[0]["slug"] == "anchoring-bias"

        audit = client.post(
            "/v1/audit/web",
            headers=auth,
            json={"app_slug": "calm", "app_name": "Calm", "url": "https://calm.com"},
        )
        assert audit.status_code == 200
        assert audit.json()["saved"]["counts"]["detected_tools"] == 1
        assert "calm" in repo.audits

        ev_line = json.dumps(
            {
                "ts": 1.0,
                "step": "onboarding_01",
                "vendor": "segment",
                "method": "POST",
                "url": "https://api.segment.io/v1/b?email=secret@example.com",
                "frame_url": "android-app",
                "status": 200,
                "event_names": ["App Opened"],
                "params": {"email": "secret@example.com", "isHipaa": False},
            }
        )
        ingest = client.post(
            "/v1/ingest/capture",
            headers=auth,
            json={"app_slug": "oura", "surface": "android", "events_jsonl": ev_line},
        )
        assert ingest.status_code == 200
        assert ingest.json()["counts"]["tracked_events"] == 1
        stored = repo.saved_payloads[-1]["tracked_events"][0]
        assert "secret@example.com" not in stored["endpoint_url"]
        assert stored["properties"]["email"] == "[REDACTED]"
        assert stored["properties"]["isHipaa"] is False


def test_mcp_path_token_initialize():
    client, _ = _make_client()
    with client:
        r = client.post(
            "/mcp/test-mcp-path-secret",
            headers={"Accept": "application/json, text/event-stream"},
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "pytest", "version": "0.1"},
                },
            },
        )
        assert r.status_code == 200
        assert "app-growth-tracking" in r.text


def test_normalize_supabase_url():
    expected = "https://ubfnnvywdqfglizeccql.supabase.co"
    assert normalize_supabase_url("https://ubfnnvywdqfglizeccql.supabase.co/rest/v1/") == expected
    assert normalize_supabase_url("https://ubfnnvywdqfglizeccql.supabase.co/rest/v1") == expected
    assert normalize_supabase_url("  https://ubfnnvywdqfglizeccql.supabase.co/  ") == expected
    assert (
        normalize_supabase_url("https://supabase.com/dashboard/project/ubfnnvywdqfglizeccql/editor")
        == expected
    )
