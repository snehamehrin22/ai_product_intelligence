"""FastMCP server exposing app_growth_tracking + UX psychology tools to Claude / Antigravity."""
from typing import Any, Callable, Dict, List, Optional

from mcp.server.mcpserver import MCPServer

from .config import get_settings
from .rpc_repository import GrowthRpcRepository, SupabaseRpcRepository
from .web_runner import parse_capture_jsonl, run_web_audit

_SERVER_INSTRUCTIONS = (
    "Use `app-growth-tracking` to audit websites, retrieve stored cross-platform audits "
    "(web, webapp, Android, iOS), search the 106 Growth.Design UX psychology principles, "
    "and link Mobbin flows/screens to tracked events and psychology principles in Supabase."
)


def _build_repo() -> GrowthRpcRepository:
    cfg = get_settings()
    return SupabaseRpcRepository(
        url=cfg.supabase_url,
        service_role_key=cfg.supabase_service_role_key,
    )


def create_mcp_server(
    repo_factory: Callable[[], GrowthRpcRepository] = _build_repo,
    web_auditor: Callable[..., Dict[str, Any]] = run_web_audit,
) -> MCPServer:
    """Create an MCPServer instance wired to injected repo/auditor factories."""
    server = MCPServer("app-growth-tracking", instructions=_SERVER_INSTRUCTIONS)

    @server.tool()
    def list_audited_apps() -> List[Dict[str, Any]]:
        """List all apps stored in Supabase `app_growth` with tool, event, screen, and psychology counts."""
        return repo_factory().list_apps()

    @server.tool()
    def get_app_audit(app_slug: str) -> Dict[str, Any]:
        """Return the full cross-platform audit bundle for an app (tools, events, Mobbin screens, psychology links, insights)."""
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
    def save_mobbin_and_psychology(
        app_slug: str,
        app_name: Optional[str] = None,
        flows: Optional[List[Dict[str, Any]]] = None,
        screens: Optional[List[Dict[str, Any]]] = None,
        screen_event_links: Optional[List[Dict[str, Any]]] = None,
        screen_psychology_links: Optional[List[Dict[str, Any]]] = None,
        growth_insights: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Persist Mobbin flows/screens, screen<->event links, screen<->psychology links, and insights into Supabase `app_growth`."""
        payload = {
            "app": {"slug": app_slug, "name": app_name or app_slug},
            "mobbin_flows": flows or [],
            "mobbin_screens": screens or [],
            "screen_event_links": screen_event_links or [],
            "screen_psychology_links": screen_psychology_links or [],
            "growth_insights": growth_insights or [],
        }
        return repo_factory().save_audit_bundle(payload)

    @server.tool()
    def ingest_mobile_capture(
        app_slug: str,
        surface: str,
        events_jsonl: str,
        hosts_jsonl: Optional[str] = None,
        app_name: Optional[str] = None,
        app_version: Optional[str] = None,
        auth_state: str = "logged_out",
    ) -> Dict[str, Any]:
        """Ingest redacted Android, iOS, or webapp capture JSONL into Supabase `app_growth`."""
        if surface not in ("web", "webapp", "android", "ios"):
            raise ValueError("surface must be one of: web, webapp, android, ios")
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

    return server
