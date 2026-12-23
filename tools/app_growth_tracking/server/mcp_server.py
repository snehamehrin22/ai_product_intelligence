"""FastMCP server exposing app_growth_tracking + UX psychology tools to Claude / Antigravity."""
from typing import Any, Callable, Dict, List, Literal, Optional

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel, Field

from .analyzer import analyze_app_growth, analyze_app_psychology
from .config import get_settings
from .rpc_repository import GrowthRpcRepository, SupabaseRpcRepository
from .web_runner import inspect_web_page as run_web_inspect
from .web_runner import parse_capture_jsonl, run_web_audit

_SERVER_INSTRUCTIONS = (
    "Use `app-growth-tracking` to run end-to-end cross-platform growth audits and query the pattern library:\n"
    "1. Research the product (positioning, pricing, acquisition loops, public stack) and save initial "
    "metadata/findings with `save_growth_research`.\n"
    "2. Inspect the live website's links, buttons, and overlays with `inspect_web_page`, then walk key "
    "public pages with `audit_website` to capture SDKs, 1P proxies, cookies, feature flags, and events.\n"
    "3. Pull real app flows/screens from Mobbin MCP (when connected) and ground tactics in the 106 "
    "Growth.Design cognitive biases via `search_ux_psychology`.\n"
    "4. Read any uploaded Android emulator or iOS captures via `get_app_audit` (or upload new JSONL "
    "with `ingest_mobile_capture`, which auto-links full events to Mobbin screens when `step_label == screen_slug`).\n"
    "5. Save joined Mobbin flows/screens, screen<->event links, screen<->psychology links, and "
    "flow/screen-linked strategies (`growth`, `ux`, `analytics`, `smb_steal`) via `save_mobbin_and_psychology` "
    "(check `skipped` counts).\n"
    "6. Persist the synthesized markdown teardown report (with sources) via `save_growth_research`.\n"
    "7. Or run the automated 7-part Growth Strategy Reverse-Engineering LLM skill (`run_growth_analysis`) "
    "and/or the Behavioral Design & Psychology Extraction LLM skill (`run_psychology_analysis`) on any app "
    "with stored screens/flows — both persist directly into the existing Supabase tables.\n"
    "8. Answer cross-app questions (which apps, tools, psychology biases, UX/growth strategies, tracked "
    "screens, or full event payloads) using `query_pattern_library`."
)


class DetectedToolInput(BaseModel):
    surface: Literal["web", "webapp", "android", "ios"] = "web"
    vendor_key: str = Field(..., min_length=1, description="Snake-case key, e.g. 'statsig', 'segment', 'braze'")
    vendor_name: str = Field(..., min_length=1, description="Display name, e.g. 'Statsig'")
    category: str = Field("analytics", description="analytics | experimentation | messaging | replay | error | consent | payments | support")
    confidence: Literal["confirmed", "inferred"] = "confirmed"
    evidence: str = Field("", description="Observed host, SDK artifact, or public source URL")
    tls_status: Literal["ok", "tls_failed", "ignored", "websocket", "privacy_report"] = "ok"
    purpose: str = Field("", description="What the tool is used for in this product")


class MobbinFlowInput(BaseModel):
    mobbin_flow_id: str = Field(..., min_length=1, description="Canonical Mobbin flow ID")
    flow_name: str = Field(..., min_length=1, description="Flow title, e.g. 'Onboarding'")
    mobbin_url: str = Field(..., min_length=8, description="Canonical Mobbin URL for this flow")
    platform: Literal["ios", "web"] = "ios"
    screen_count: int = Field(0, ge=0)
    growth_notes: str = ""


class MobbinScreenInput(BaseModel):
    mobbin_screen_id: str = Field(..., min_length=1, description="Canonical Mobbin screen ID")
    screen_slug: str = Field(..., min_length=1, description="Short slug matching capture step labels, e.g. 'paywall_annual'")
    screen_title: str = Field(..., min_length=1)
    mobbin_url: str = Field(..., min_length=8, description="Canonical Mobbin URL for this screen")
    mobbin_flow_id: Optional[str] = Field(None, description="Parent flow ID if part of a flow")
    platform: Literal["ios", "web"] = "ios"
    step_order: int = Field(0, ge=0)
    ui_elements: List[str] = Field(default_factory=list)
    growth_tactics: List[str] = Field(default_factory=list)
    notes: str = ""


class ScreenEventLinkInput(BaseModel):
    mobbin_screen_id: str = Field(..., min_length=1)
    tracked_event_id: Optional[str] = Field(None, description="Optional UUID of the full tracked_events row (auto-matched if omitted)")
    surface: Literal["web", "webapp", "android", "ios"]
    step_label: str = ""
    vendor_key: str = Field(..., min_length=1)
    event_name: str = Field(..., min_length=1)
    match_method: Literal["exact_step_label", "screen_name_match", "manual"] = "manual"
    confidence: float = Field(0.9, ge=0.0, le=1.0)
    growth_takeaway: str = ""


class ScreenPsychologyLinkInput(BaseModel):
    mobbin_screen_id: str = Field(..., min_length=1)
    principle_slug: Optional[str] = Field(None, description="Slug from search_ux_psychology, e.g. 'anchoring-bias'")
    principle_number: Optional[int] = Field(None, ge=1, le=106, description="Alternative 1..106 number if slug omitted")
    evidence: str = Field(..., min_length=1, description="Concrete UI element or copy demonstrating the principle")
    confidence: float = Field(0.9, ge=0.0, le=1.0)


class GrowthInsightInput(BaseModel):
    surface: Literal["web", "webapp", "android", "ios", "cross_platform"] = "cross_platform"
    strategy_type: Literal["growth", "ux", "analytics", "smb_steal"] = Field(
        "growth",
        description="growth | ux | analytics | smb_steal",
    )
    category: str = Field("growth", description="acquisition | activation | monetization | retention | analytics | experimentation | privacy")
    title: str = Field(..., min_length=1, description="Short unique title per app+surface (used for idempotent upsert)")
    evidence: str = Field(..., min_length=1, description="Supporting facts, event names, URLs, or Mobbin screen refs")
    mobbin_flow_id: Optional[str] = Field(None, description="Optional canonical Mobbin flow ID this strategy applies to")
    mobbin_screen_id: Optional[str] = Field(None, description="Optional canonical Mobbin screen ID this strategy applies to")
    smb_steal: str = Field("", description="Actionable way a small business can copy this tactic")
    fact_status: Literal["fact", "inferred"] = "fact"


class AuditReportInput(BaseModel):
    report_type: Literal["full_teardown", "growth_research", "web_audit", "mobile_audit", "mobbin_psychology"] = "full_teardown"
    title: str = Field(..., min_length=1)
    markdown: str = Field(..., min_length=1, description="Full markdown report")
    sources: List[str] = Field(default_factory=list, description="URLs and Mobbin links cited in the report")


def _build_repo() -> GrowthRpcRepository:
    cfg = get_settings()
    return SupabaseRpcRepository(
        url=cfg.supabase_url,
        service_role_key=cfg.supabase_service_role_key,
    )


def create_mcp_server(
    repo_factory: Callable[[], GrowthRpcRepository] = _build_repo,
    web_auditor: Callable[..., Dict[str, Any]] = run_web_audit,
    web_inspector: Callable[..., Dict[str, Any]] = run_web_inspect,
    growth_analyzer: Callable[..., Dict[str, Any]] = analyze_app_growth,
    psychology_analyzer: Callable[..., Dict[str, Any]] = analyze_app_psychology,
) -> MCPServer:
    """Create an MCPServer instance wired to injected repo/auditor/inspector/analyzer factories."""
    server = MCPServer("app-growth-tracking", instructions=_SERVER_INSTRUCTIONS)

    @server.prompt()
    def audit_app_playbook(app_name: str, web_url: str = "") -> str:
        """Reusable end-to-end growth audit workflow prompt for any app."""
        target = web_url or f"the official website for {app_name}"
        return (
            f"Run a full cross-platform growth audit for **{app_name}** ({target}):\n"
            f"1. **Check existing data**: call `get_app_audit` for the slug of {app_name} to see any "
            "prior web, Android emulator, or iOS captures already uploaded.\n"
            "2. **Growth research**: research positioning, pricing, membership/paywall model, growth loops, "
            "and acquisition channels using web search (if available). Save early notes via `save_growth_research`.\n"
            f"3. **Web inspection & capture**: call `inspect_web_page` on {target} to discover pricing/signup/"
            "membership paths and overlays, then call `audit_website` with those `extra_paths` to capture "
            "SDKs, 1P proxies, cookies, feature flags, and tracked events.\n"
            "4. **Mobbin + UX Psychology**: fetch onboarding, paywall, and core loop flows/screens from Mobbin MCP "
            "(if connected), inspect previews, and map concrete UI evidence to Growth.Design principles via "
            "`search_ux_psychology`.\n"
            "5. **Mobile telemetry comparison**: analyze any Android emulator or iOS capture data inside "
            "`get_app_audit` (flagging missing mobile capture if none exists yet and telling the user how to run "
            "`android/proxy.sh <slug> --upload`).\n"
            "6. **Save everything to Supabase**: call `save_mobbin_and_psychology` (linking `growth`/`ux`/`smb_steal` "
            "strategies to `mobbin_flow_id` and `mobbin_screen_id`, and verifying `skipped` counts are 0) "
            "and `save_growth_research` with categorized `growth_insights` (fact vs inferred) and a complete "
            "`full_teardown` markdown `report` citing all URLs and Mobbin links.\n"
            "7. **Cross-app pattern queries**: use `query_pattern_library` to find matching screens, full events, "
            "tools, UX psychology biases, and reusable small-business steals across all audited apps."
        )

    @server.tool()
    def list_audited_apps() -> List[Dict[str, Any]]:
        """List all apps stored in Supabase `app_growth` with tool, event, screen, psychology, insight, and report counts."""
        return repo_factory().list_apps()

    @server.tool()
    def get_app_audit(app_slug: str) -> Dict[str, Any]:
        """Return the full cross-platform audit bundle for an app (tools, events, Mobbin screens, psychology links, insights, reports)."""
        bundle = repo_factory().get_app_audit(app_slug)
        if not bundle:
            return {"error": f"App {app_slug!r} not found in app_growth."}
        return bundle

    @server.tool()
    def search_ux_psychology(
        query: Optional[str] = None,
        category: Optional[str] = None,
        limit: int = 15,
    ) -> List[Dict[str, Any]]:
        """Search the 106 Growth.Design UX psychology principles & cognitive biases stored in Supabase.

        Valid categories: Information, Meaning, Time, Memory.
        """
        return repo_factory().search_psychology(query=query, category=category, limit=limit)

    @server.tool()
    def query_pattern_library(
        query: Optional[str] = None,
        app_slug: Optional[str] = None,
        tool: Optional[str] = None,
        psychology: Optional[str] = None,
        strategy_type: Optional[Literal["growth", "ux", "analytics", "smb_steal"]] = None,
        event_name: Optional[str] = None,
        surface: Optional[Literal["web", "webapp", "android", "ios", "cross_platform"]] = None,
        limit: int = 25,
    ) -> Dict[str, Any]:
        """Query across ALL audited apps, detected tools, UX/growth/SMB strategies, psychology biases, tracked screens, and full event payloads."""
        return repo_factory().query_patterns(
            query=query,
            app_slug=app_slug,
            tool=tool,
            psychology=psychology,
            strategy_type=strategy_type,
            event_name=event_name,
            surface=surface,
            limit=limit,
        )

    @server.tool()
    def inspect_web_page(
        url: str,
        steps: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Inspect visible headings, clickable buttons/links, overlays, and form field names on a web page before running `audit_website`."""
        return web_inspector(url=url, steps=steps)

    @server.tool()
    def audit_website(
        app_slug: str,
        app_name: str,
        url: str,
        extra_paths: Optional[List[str]] = None,
        steps: Optional[List[str]] = None,
        save_to_supabase: bool = True,
    ) -> Dict[str, Any]:
        """Run a headless Playwright web audit (stack, cookies, 1P proxies, feature flags, events) and optionally save to Supabase."""
        result = web_auditor(url=url, extra_paths=extra_paths, steps=steps)
        payload = {
            "app": {"slug": app_slug, "name": app_name, "web_url": url},
            "audit_run": result["audit_run"],
            "detected_tools": result["detected_tools"],
            "tracked_events": result["tracked_events"],
        }
        saved = repo_factory().save_audit_bundle(payload) if save_to_supabase else None
        return {
            "saved": saved,
            "summary": result["audit_run"]["summary_markdown"],
            "globals": result.get("globals", []),
            "detected_tools": result["detected_tools"],
            "tracked_events_count": len(result["tracked_events"]),
            "unknown_hosts": result.get("unknown_hosts", []),
            "storage_audit": result["audit_run"].get("storage_audit", {}),
        }

    @server.tool()
    def save_growth_research(
        app_slug: str,
        app_name: str,
        category: Optional[str] = None,
        web_url: Optional[str] = None,
        webapp_url: Optional[str] = None,
        ios_bundle_id: Optional[str] = None,
        android_package: Optional[str] = None,
        notes: Optional[str] = None,
        detected_tools: Optional[List[DetectedToolInput]] = None,
        growth_insights: Optional[List[GrowthInsightInput]] = None,
        report: Optional[AuditReportInput] = None,
    ) -> Dict[str, Any]:
        """Upsert app metadata, researched tools, categorized growth insights, and a markdown audit report into Supabase `app_growth`."""
        app_payload: Dict[str, Any] = {"slug": app_slug, "name": app_name}
        for key, val in (
            ("category", category),
            ("web_url", web_url),
            ("webapp_url", webapp_url),
            ("ios_bundle_id", ios_bundle_id),
            ("android_package", android_package),
            ("notes", notes),
        ):
            if val is not None:
                app_payload[key] = val

        payload: Dict[str, Any] = {
            "app": app_payload,
            "detected_tools": [t.model_dump(exclude_none=True) for t in (detected_tools or [])],
            "growth_insights": [g.model_dump(exclude_none=True) for g in (growth_insights or [])],
            "audit_reports": [report.model_dump(exclude_none=True)] if report else [],
        }
        return repo_factory().save_audit_bundle(payload)

    @server.tool()
    def save_mobbin_and_psychology(
        app_slug: str,
        app_name: Optional[str] = None,
        flows: Optional[List[MobbinFlowInput]] = None,
        screens: Optional[List[MobbinScreenInput]] = None,
        screen_event_links: Optional[List[ScreenEventLinkInput]] = None,
        screen_psychology_links: Optional[List[ScreenPsychologyLinkInput]] = None,
        growth_insights: Optional[List[GrowthInsightInput]] = None,
    ) -> Dict[str, Any]:
        """Persist typed Mobbin flows/screens, screen<->event links, screen<->psychology links, and insights into Supabase `app_growth`."""
        payload = {
            "app": {"slug": app_slug, "name": app_name or app_slug},
            "mobbin_flows": [f.model_dump(exclude_none=True) for f in (flows or [])],
            "mobbin_screens": [s.model_dump(exclude_none=True) for s in (screens or [])],
            "screen_event_links": [l.model_dump(exclude_none=True) for l in (screen_event_links or [])],
            "screen_psychology_links": [p.model_dump(exclude_none=True) for p in (screen_psychology_links or [])],
            "growth_insights": [g.model_dump(exclude_none=True) for g in (growth_insights or [])],
        }
        return repo_factory().save_audit_bundle(payload)

    @server.tool()
    def ingest_mobile_capture(
        app_slug: str,
        surface: Literal["web", "webapp", "android", "ios"],
        events_jsonl: str,
        hosts_jsonl: Optional[str] = None,
        app_name: Optional[str] = None,
        app_version: Optional[str] = None,
        auth_state: Literal["logged_out", "logged_in", "mixed"] = "logged_out",
    ) -> Dict[str, Any]:
        """Ingest redacted Android, iOS, or webapp capture JSONL into Supabase `app_growth`."""
        parsed = parse_capture_jsonl(
            events_jsonl=events_jsonl,
            hosts_jsonl=hosts_jsonl,
            surface=surface,
            auth_state=auth_state,
            app_version=app_version,
        )
        payload = {
            "app": {"slug": app_slug, "name": app_name or app_slug},
            **parsed,
        }
        return repo_factory().save_audit_bundle(payload)

    @server.tool()
    def run_growth_analysis(
        app_slug: str,
        flow_ids: Optional[List[str]] = None,
        extra_context: Optional[str] = None,
        image_urls: Optional[List[str]] = None,
        model: Optional[str] = None,
        save_to_supabase: bool = True,
    ) -> Dict[str, Any]:
        """Run the 7-part Growth Strategy Reverse-Engineering LLM skill on an app's stored Mobbin flows/screens + telemetry and persist strategies, loops, SMB playbooks, psychology links, and markdown teardown to Supabase."""
        return growth_analyzer(
            repo_factory(),
            app_slug,
            settings=get_settings(),
            model=model,
            flow_ids=flow_ids,
            extra_context=extra_context,
            image_urls=image_urls,
            save_to_supabase=save_to_supabase,
        )

    @server.tool()
    def run_psychology_analysis(
        app_slug: str,
        flow_ids: Optional[List[str]] = None,
        extra_context: Optional[str] = None,
        image_urls: Optional[List[str]] = None,
        model: Optional[str] = None,
        save_to_supabase: bool = True,
    ) -> Dict[str, Any]:
        """Run the Behavioral Design & Psychology Extraction LLM skill (grounded in the 106 UX psychology principles) and store mechanisms, synthesis, screen psychology links, UX insights, and markdown report into existing Supabase tables."""
        return psychology_analyzer(
            repo_factory(),
            app_slug,
            settings=get_settings(),
            model=model,
            flow_ids=flow_ids,
            extra_context=extra_context,
            image_urls=image_urls,
            save_to_supabase=save_to_supabase,
        )

    return server
