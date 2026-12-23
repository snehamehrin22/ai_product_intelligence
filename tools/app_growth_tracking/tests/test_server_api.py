"""Offline tests for FastAPI HTTP API, auth middleware, MCP tools/prompts, and capture uploader."""
import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.upload_capture import build_ingest_payload  # noqa: E402
from server.analyzer import (  # noqa: E402
    BehavioralAnalysisOutput,
    BehavioralMechanismItem,
    BehavioralSynthesis,
    GrowthAnalysisOutput,
    GrowthLoopItem,
    GrowthMechanismsSummary,
    ExtractedStrategy,
    JourneyMapItem,
    MissedOpportunity,
    ScreenPsychologyTag,
    TransferablePlaybook,
    analyze_app_growth,
    analyze_app_psychology,
    load_behavioral_skill_system_prompt,
    load_skill_system_prompt,
)
from server.api import create_app  # noqa: E402
from server.config import Settings  # noqa: E402
from server.rpc_repository import InMemoryRpcRepository, normalize_supabase_url  # noqa: E402


def _make_client() -> tuple[TestClient, InMemoryRpcRepository]:
    repo = InMemoryRpcRepository(
        apps={
            "oura": {
                "app": {"slug": "oura", "name": "Oura Ring", "category": "Health"},
                "audit_runs": [],
                "detected_tools": [{"vendor_key": "segment", "vendor_name": "Segment", "surface": "ios"}],
                "tracked_events": [],
                "mobbin_flows": [],
                "mobbin_screens": [
                    {
                        "mobbin_screen_id": "scr-paywall-1",
                        "mobbin_flow_id": "flow-onboarding",
                        "screen_slug": "paywall_annual",
                        "screen_title": "Select a membership",
                        "platform": "ios",
                    }
                ],
                "screen_event_links": [
                    {
                        "mobbin_screen_id": "scr-paywall-1",
                        "surface": "ios",
                        "vendor_key": "segment",
                        "event_name": "Paywall Viewed",
                    }
                ],
                "screen_psychology_links": [
                    {
                        "mobbin_screen_id": "scr-paywall-1",
                        "principle_slug": "default-bias",
                        "principle_name": "Default Bias",
                    }
                ],
                "growth_insights": [
                    {
                        "surface": "cross_platform",
                        "strategy_type": "growth",
                        "category": "monetization",
                        "title": "Pre-selected annual plan",
                        "evidence": "Annual checked by default",
                        "mobbin_screen_id": "scr-paywall-1",
                        "smb_steal": "Default to your annual/retainer option",
                    }
                ],
                "audit_reports": [],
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

    def fake_inspector(url: str, steps=None, timeout_ms: int = 60000):
        return {
            "url": url,
            "final_url": url,
            "title": "Fake App",
            "headings": ["Welcome"],
            "frames": [
                {
                    "frame_url": url,
                    "overlays": [],
                    "clicks": [{"text": "Pricing", "href": "/pricing"}],
                    "forms": [],
                }
            ],
        }

    class FakeGrowthLLMClient:
        def complete_json(self, system_prompt: str, user_prompt: str, response_model, image_urls=None):
            if response_model is BehavioralAnalysisOutput:
                assert "Behavioral Design & Psychology Extraction Prompt" in system_prompt
                assert "Oura Ring" in user_prompt
                return BehavioralAnalysisOutput(
                    mechanisms=[
                        BehavioralMechanismItem(
                            mechanism_name="Defaulted Annual Anchor",
                            lens="cognitive_biases",
                            mobbin_flow_id="flow-onboarding",
                            mobbin_screen_id="scr-paywall-1",
                            principle_slug="default-bias",
                            observation="Annual plan pre-selected by default on paywall.",
                            target_behavior="Commit to annual billing.",
                            psychological_mechanism="Default Bias",
                            why_it_works="People stick with pre-selected options to minimize cognitive effort.",
                            design_implementation="Pre-checked radio card with total annual savings badge.",
                            context="Works when trust is already high; fails when users feel tricked.",
                            transferability="Pre-select your best-value retainer or membership package.",
                            evidence_level="established_science",
                            ethics="user_beneficial",
                            confidence=0.92,
                        ),
                        BehavioralMechanismItem(
                            mechanism_name="Subtle Renewal Hesitation Framing",
                            lens="temporal_psychology",
                            mobbin_flow_id="flow-onboarding",
                            mobbin_screen_id="scr-paywall-1",
                            principle_slug="bogus-slug",
                            observation="Trial renewal copy frames forgetting as unlikely.",
                            target_behavior="Start trial immediately.",
                            psychological_mechanism="Present Bias",
                            why_it_works="Future costs feel smaller than immediate benefits.",
                            design_implementation="Small muted renewal date text.",
                            context="Risks backlash if cancellation feels hard.",
                            transferability="Send clear reminders 48h before renewal to stay ethical.",
                            evidence_level="speculative",
                            ethics="potentially_manipulative",
                            confidence=0.7,
                        ),
                    ],
                    psychology_links=[
                        ScreenPsychologyTag(
                            mobbin_screen_id="scr-paywall-1",
                            principle_slug="default-bias",
                            evidence="Annual plan checked by default (lower dup confidence)",
                            confidence=0.8,
                        ),
                        ScreenPsychologyTag(
                            mobbin_screen_id="scr-paywall-1",
                            principle_slug="anchoring-bias",
                            evidence="High monthly price shown beside annual savings",
                            confidence=0.88,
                        ),
                        ScreenPsychologyTag(
                            mobbin_screen_id="scr-paywall-1",
                            principle_slug="not-a-real-slug",
                            evidence="Should be filtered out",
                            confidence=0.5,
                        ),
                    ],
                    synthesis=BehavioralSynthesis(
                        behavioral_thesis="Oura pairs effort-reducing defaults with future-uncertainty removal.",
                        behavioral_patterns=["Pre-selected defaults", "Clear temporal reassurance"],
                        non_obvious_insights=["Webview checkout preserves framing control"],
                        transferable_principles=["Reduce commitment anxiety with dated next steps"],
                    ),
                    report_markdown="# Oura Behavioral Psychology\n\nDeep behavioral breakdown.",
                )
            return self.complete_analysis(system_prompt, user_prompt, image_urls=image_urls)

        def complete_analysis(self, system_prompt: str, user_prompt: str, image_urls=None):
            assert "senior growth product strategist" in system_prompt
            assert "Oura Ring" in user_prompt
            return GrowthAnalysisOutput(
                growth_system_summary="Hardware-to-membership funnel anchored on Default Bias.",
                journey_maps=[
                    JourneyMapItem(
                        flow_name="Membership Paywall",
                        mobbin_flow_id="flow-onboarding",
                        user_intent="Activate tracking membership",
                        entry_trigger="Ring paired",
                        actions_decisions="Choose annual vs monthly",
                        friction_changes="3-step billing timeline removes uncertainty",
                        moments_of_value="Exact renewal date clarity",
                        next_behaviour="Start trial",
                        business_outcome="Higher annual conversion",
                    )
                ],
                growth_mechanisms=GrowthMechanismsSummary(
                    conversion="Default annual selection + risk reversal",
                    monetization="Webview checkout avoids App Store fee",
                ),
                strategies=[
                    ExtractedStrategy(
                        strategy_name="Default Annual Timeline",
                        strategy_type="growth",
                        ux_evidence="Annual plan pre-selected with 3-step timeline",
                        mobbin_flow_id="flow-onboarding",
                        mobbin_screen_id="scr-paywall-1",
                        target_behaviour="Select annual plan",
                        trigger="Onboarding paywall",
                        mechanism="Default Bias + Feedforward",
                        customer_value="Clear renewal dates",
                        business_value="Higher LTV & upfront cashflow",
                        growth_lever="monetization",
                        success_metrics="Annual share, trial start rate",
                        confidence="observed",
                        smb_steal="Pre-select annual retainer with 3-step timeline",
                    )
                ],
                unconventional_mechanisms=["Webview checkout inside native iOS app"],
                growth_loops=[
                    GrowthLoopItem(
                        name="Daily check-in habit loop",
                        trigger="Morning readiness notification",
                        customer_action="Open Home / Today",
                        value_delivered="Single readiness score",
                        reason_to_return="Track score change",
                        repeated_action="Daily open",
                        compounding_business_value="Retention + Labs upsell",
                    )
                ],
                psychology_links=[
                    ScreenPsychologyTag(
                        mobbin_screen_id="scr-paywall-1",
                        principle_slug="default-bias",
                        evidence="Annual plan checked by default",
                        confidence=0.95,
                    ),
                    ScreenPsychologyTag(
                        mobbin_screen_id="scr-paywall-1",
                        principle_slug="not-a-real-slug",
                        evidence="Should be filtered out",
                        confidence=0.5,
                    ),
                ],
                transferable_playbooks=[
                    TransferablePlaybook(
                        playbook_name="Anxiety-Free Checkout Timeline",
                        underlying_principle="Feedforward reduces perceived risk",
                        conditions_required="Recurring billing or free trial",
                        applicable_industries=["wellness studios", "memberships", "SaaS"],
                        smb_implementation="Add 3 dated steps above your booking/checkout CTA",
                        customer_data_signals="High checkout bounce rate",
                        low_cost_experiment="A/B test timeline copy for 14 days",
                    )
                ],
                missed_opportunities=[
                    MissedOpportunity(
                        title="Post-onboarding referral prompt",
                        opportunity_type="referral",
                        where_observed="After first readiness score",
                        hypothesis="Peak-end moment boosts friend invites",
                        recommended_test="Prompt invite after 7-day streak",
                    )
                ],
                report_markdown="# Oura Growth Teardown\n\nComplete 7-part analysis.",
            )

    def fake_analyzer(repo_arg, app_slug, *, settings, model=None, flow_ids=None, extra_context=None, image_urls=None, save_to_supabase=True):
        return analyze_app_growth(
            repo_arg,
            app_slug,
            settings=settings,
            llm_client=FakeGrowthLLMClient(),
            model=model or "fake:growth-v1",
            flow_ids=flow_ids,
            extra_context=extra_context,
            image_urls=image_urls,
            save_to_supabase=save_to_supabase,
        )

    def fake_psych_analyzer(repo_arg, app_slug, *, settings, model=None, flow_ids=None, extra_context=None, image_urls=None, save_to_supabase=True):
        return analyze_app_psychology(
            repo_arg,
            app_slug,
            settings=settings,
            llm_client=FakeGrowthLLMClient(),
            model=model or "fake:psych-v1",
            flow_ids=flow_ids,
            extra_context=extra_context,
            image_urls=image_urls,
            save_to_supabase=save_to_supabase,
        )

    cfg = Settings(
        service_api_key="test-bearer-secret",
        mcp_path_token="test-mcp-path-secret",
    )
    app = create_app(
        repo_factory=lambda: repo,
        web_auditor=fake_auditor,
        web_inspector=fake_inspector,
        growth_analyzer=fake_analyzer,
        psychology_analyzer=fake_psych_analyzer,
        settings=cfg,
    )
    return TestClient(app), repo


def _parse_sse_json(text: str) -> dict:
    for line in text.splitlines():
        if line.startswith("data: "):
            return json.loads(line[6:])
    return json.loads(text)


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


def test_endpoints_research_inspect_and_capture_ingest():
    client, repo = _make_client()
    auth = {"Authorization": "Bearer test-bearer-secret"}
    with client:
        apps = client.get("/v1/apps", headers=auth).json()
        assert apps[0]["slug"] == "oura"
        assert apps[0]["report_count"] == 0
        assert client.get("/v1/apps/oura", headers=auth).json()["app"]["name"] == "Oura Ring"
        assert client.get("/v1/apps/missing", headers=auth).status_code == 404

        psych = client.get("/v1/psychology?query=anchoring", headers=auth).json()
        assert len(psych) == 1
        assert psych[0]["slug"] == "anchoring-bias"

        pat = client.get(
            "/v1/patterns?tool=segment&psychology=default-bias&strategy_type=growth&event_name=Paywall",
            headers=auth,
        ).json()
        assert len(pat["screens"]) == 1
        assert pat["screens"][0]["screen_slug"] == "paywall_annual"
        assert pat["strategies"][0]["smb_steal"] == "Default to your annual/retainer option"

        insp = client.post(
            "/v1/inspect/web",
            headers=auth,
            json={"url": "https://calm.com"},
        )
        assert insp.status_code == 200
        assert insp.json()["frames"][0]["clicks"][0]["href"] == "/pricing"

        research_payload = {
            "app_slug": "calm",
            "app_name": "Calm",
            "category": "Wellness",
            "web_url": "https://calm.com",
            "growth_insights": [
                {
                    "surface": "cross_platform",
                    "category": "monetization",
                    "title": "Annual default paywall",
                    "evidence": "Pre-selected annual plan",
                    "fact_status": "fact",
                }
            ],
            "report": {
                "report_type": "full_teardown",
                "title": "Calm Teardown v1",
                "markdown": "# Calm\nInitial draft.",
                "sources": ["https://calm.com"],
            },
        }
        r1 = client.post("/v1/research", headers=auth, json=research_payload)
        assert r1.status_code == 200
        assert r1.json()["counts"]["growth_insights"] == 1
        assert r1.json()["counts"]["audit_reports"] == 1

        # Re-posting same insight title + report_type must upsert idempotently
        research_payload["growth_insights"][0]["evidence"] = "Updated evidence"
        research_payload["report"]["title"] = "Calm Teardown v2"
        r2 = client.post("/v1/research", headers=auth, json=research_payload)
        assert r2.status_code == 200
        assert len(repo.audits["calm"]["growth_insights"]) == 1
        assert repo.audits["calm"]["growth_insights"][0]["evidence"] == "Updated evidence"
        assert len(repo.audits["calm"]["audit_reports"]) == 1
        assert repo.audits["calm"]["audit_reports"][0]["title"] == "Calm Teardown v2"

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


def test_mcp_tools_schemas_calls_and_prompt():
    client, repo = _make_client()
    headers = {"Accept": "application/json, text/event-stream"}
    with client:
        init = client.post(
            "/mcp/test-mcp-path-secret",
            headers=headers,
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
        assert init.status_code == 200
        assert "app-growth-tracking" in init.text

        tl = client.post(
            "/mcp/test-mcp-path-secret",
            headers=headers,
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        )
        assert tl.status_code == 200
        tools = {t["name"]: t for t in _parse_sse_json(tl.text)["result"]["tools"]}
        assert set(tools.keys()) == {
            "list_audited_apps",
            "get_app_audit",
            "search_ux_psychology",
            "query_pattern_library",
            "inspect_web_page",
            "audit_website",
            "save_growth_research",
            "save_mobbin_and_psychology",
            "ingest_mobile_capture",
            "run_growth_analysis",
            "run_psychology_analysis",
        }
        assert "$defs" in tools["save_mobbin_and_psychology"]["inputSchema"]
        assert "$defs" in tools["save_growth_research"]["inputSchema"]

        rga = client.post(
            "/mcp/test-mcp-path-secret",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 100,
                "method": "tools/call",
                "params": {
                    "name": "run_growth_analysis",
                    "arguments": {"app_slug": "oura", "save_to_supabase": True},
                },
            },
        )
        assert rga.status_code == 200
        assert "Anxiety-Free Checkout Timeline" in rga.text
        # Confirm invalid principle slug was filtered out before saving
        assert repo.saved_payloads[-1]["screen_psychology_links"] == [
            {
                "mobbin_screen_id": "scr-paywall-1",
                "principle_slug": "default-bias",
                "evidence": "Annual plan checked by default",
                "confidence": 0.95,
            }
        ]
        assert repo.audits["oura"]["audit_reports"][0]["report_type"] == "full_teardown"

        rpa = client.post(
            "/mcp/test-mcp-path-secret",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 101,
                "method": "tools/call",
                "params": {
                    "name": "run_psychology_analysis",
                    "arguments": {"app_slug": "oura", "save_to_supabase": True},
                },
            },
        )
        assert rpa.status_code == 200
        assert "Defaulted Annual Anchor" in rpa.text
        psych_saved = repo.saved_payloads[-1]["screen_psychology_links"]
        assert len(psych_saved) == 2
        by_slug = {p["principle_slug"]: p for p in psych_saved}
        assert set(by_slug.keys()) == {"default-bias", "anchoring-bias"}
        assert by_slug["default-bias"]["confidence"] == 0.92
        report_types = {r["report_type"] for r in repo.audits["oura"]["audit_reports"]}
        assert "mobbin_psychology" in report_types
        insights_by_title = {i["title"]: i for i in repo.audits["oura"]["growth_insights"]}
        assert insights_by_title["Defaulted Annual Anchor"]["strategy_type"] == "ux"
        assert insights_by_title["Defaulted Annual Anchor"]["fact_status"] == "fact"
        assert insights_by_title["Subtle Renewal Hesitation Framing"]["fact_status"] == "inferred"

        qpl = client.post(
            "/mcp/test-mcp-path-secret",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 99,
                "method": "tools/call",
                "params": {
                    "name": "query_pattern_library",
                    "arguments": {"psychology": "default-bias", "strategy_type": "growth"},
                },
            },
        )
        assert qpl.status_code == 200
        assert "paywall_annual" in qpl.text

        pl = client.post(
            "/mcp/test-mcp-path-secret",
            headers=headers,
            json={"jsonrpc": "2.0", "id": 3, "method": "prompts/list", "params": {}},
        )
        assert pl.status_code == 200
        prompt_names = {p["name"] for p in _parse_sse_json(pl.text)["result"]["prompts"]}
        assert "audit_app_playbook" in prompt_names

        insp_call = client.post(
            "/mcp/test-mcp-path-secret",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "inspect_web_page",
                    "arguments": {"url": "https://oura.example"},
                },
            },
        )
        assert insp_call.status_code == 200
        assert "Pricing" in insp_call.text

        research_call = client.post(
            "/mcp/test-mcp-path-secret",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "save_growth_research",
                    "arguments": {
                        "app_slug": "whoop",
                        "app_name": "WHOOP",
                        "web_url": "https://whoop.com",
                        "detected_tools": [
                            {
                                "surface": "web",
                                "vendor_key": "amplitude",
                                "vendor_name": "Amplitude",
                                "category": "analytics",
                            }
                        ],
                        "growth_insights": [
                            {
                                "surface": "web",
                                "strategy_type": "ux",
                                "category": "activation",
                                "title": "Quiz-led funnel",
                                "evidence": "Landing CTA routes to goal quiz",
                                "mobbin_screen_id": "scr-quiz-1",
                                "smb_steal": "Replace generic contact forms with a 3-question quiz",
                                "fact_status": "fact",
                            }
                        ],
                        "report": {
                            "report_type": "growth_research",
                            "title": "WHOOP Growth Research",
                            "markdown": "# WHOOP\nHardware + subscription.",
                            "sources": ["https://whoop.com"],
                        },
                    },
                },
            },
        )
        assert research_call.status_code == 200
        assert "whoop" in repo.audits
        assert repo.audits["whoop"]["audit_reports"][0]["report_type"] == "growth_research"
        assert repo.audits["whoop"]["detected_tools"][0]["vendor_key"] == "amplitude"


def test_build_ingest_payload(tmp_path: Path):
    ev = tmp_path / "events.jsonl"
    hosts = tmp_path / "hosts.jsonl"
    ev.write_text('{"ts":1,"step":"home","vendor":"segment","method":"POST","url":"https://api.segment.io/v1/t","frame_url":"android-app"}\n')
    hosts.write_text('{"host":"api.segment.io","vendor":"Segment","category":"analytics","status":"ok","count":1}\n')

    payload = build_ingest_payload(
        app_slug="oura",
        surface="android",
        events_path=ev,
        hosts_path=hosts,
        app_version="7.36.0",
        auth_state="logged_in",
    )
    assert payload["app_slug"] == "oura"
    assert payload["surface"] == "android"
    assert payload["auth_state"] == "logged_in"
    assert payload["app_version"] == "7.36.0"
    assert "api.segment.io" in payload["events_jsonl"]
    assert "api.segment.io" in payload["hosts_jsonl"]


def test_normalize_supabase_url():
    expected = "https://ubfnnvywdqfglizeccql.supabase.co"
    assert normalize_supabase_url("https://ubfnnvywdqfglizeccql.supabase.co/rest/v1/") == expected
    assert normalize_supabase_url("https://ubfnnvywdqfglizeccql.supabase.co/rest/v1") == expected
    assert normalize_supabase_url("  https://ubfnnvywdqfglizeccql.supabase.co/  ") == expected
    assert (
        normalize_supabase_url("https://supabase.com/dashboard/project/ubfnnvywdqfglizeccql/editor")
        == expected
    )


def test_analyze_growth_http_endpoint_and_skill_prompt():
    prompt = load_skill_system_prompt()
    assert "Analysis Framework" in prompt
    assert "Transferable playbooks" in prompt or "transferable growth playbooks" in prompt.lower()

    client, _ = _make_client()
    auth = {"Authorization": "Bearer test-bearer-secret"}
    with client:
        ok = client.post(
            "/v1/analyze/growth",
            headers=auth,
            json={"app_slug": "oura", "save_to_supabase": True},
        )
        assert ok.status_code == 200
        assert ok.json()["counts_extracted"]["strategies"] == 1
        assert ok.json()["counts_extracted"]["transferable_playbooks"] == 1
        assert ok.json()["counts_extracted"]["psychology_links"] == 1

        missing = client.post(
            "/v1/analyze/growth",
            headers=auth,
            json={"app_slug": "does-not-exist"},
        )
        assert missing.status_code == 404


def test_analyze_psychology_http_endpoint_and_skill_prompt():
    prompt = load_behavioral_skill_system_prompt()
    assert "Behavioral Design & Psychology Extraction Prompt" in prompt
    assert "Behavioral thesis" in prompt
    assert "Output Format Contract" in prompt

    client, _ = _make_client()
    auth = {"Authorization": "Bearer test-bearer-secret"}
    with client:
        ok = client.post(
            "/v1/analyze/psychology",
            headers=auth,
            json={"app_slug": "oura", "save_to_supabase": True},
        )
        assert ok.status_code == 200
        counts = ok.json()["counts_extracted"]
        assert counts["mechanisms"] == 2
        assert counts["psychology_links"] == 2
        assert counts["behavioral_patterns"] == 2
        assert counts["non_obvious_insights"] == 1
        assert counts["transferable_principles"] == 1

        missing = client.post(
            "/v1/analyze/psychology",
            headers=auth,
            json={"app_slug": "does-not-exist"},
        )
        assert missing.status_code == 404
