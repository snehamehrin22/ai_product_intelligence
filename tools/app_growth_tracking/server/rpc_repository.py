"""RPC repository protocol + Supabase client + offline in-memory fake."""
from typing import Any, Dict, List, Optional, Protocol


class GrowthRpcRepository(Protocol):
    """Calls service_role-only SECURITY INVOKER RPCs in `public` backed by `app_growth`."""

    def list_apps(self) -> List[Dict[str, Any]]: ...
    def get_app_audit(self, slug: str) -> Optional[Dict[str, Any]]: ...
    def search_psychology(
        self,
        query: Optional[str] = None,
        category: Optional[str] = None,
        limit: int = 20,
    ) -> List[Dict[str, Any]]: ...
    def query_patterns(
        self,
        query: Optional[str] = None,
        app_slug: Optional[str] = None,
        tool: Optional[str] = None,
        psychology: Optional[str] = None,
        strategy_type: Optional[str] = None,
        event_name: Optional[str] = None,
        surface: Optional[str] = None,
        limit: int = 25,
    ) -> Dict[str, Any]: ...
    def save_audit_bundle(self, payload: Dict[str, Any]) -> Dict[str, Any]: ...


def normalize_supabase_url(url: str) -> str:
    cleaned = url.strip().rstrip("/")
    if "dashboard/project/" in cleaned:
        project_id = cleaned.split("dashboard/project/")[-1].split("/")[0]
        return f"https://{project_id}.supabase.co"
    if cleaned.lower().endswith("/rest/v1"):
        cleaned = cleaned[:-8].rstrip("/")
    return cleaned


class SupabaseRpcRepository:
    """Supabase HTTPS RPC adapter (no PostgREST exposure of private `app_growth` schema needed)."""

    def __init__(self, url: str, service_role_key: str) -> None:
        if not (url and service_role_key):
            raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required")
        from supabase import create_client

        self._client = create_client(normalize_supabase_url(url), service_role_key.strip())

    def list_apps(self) -> List[Dict[str, Any]]:
        res = self._client.rpc("ag_list_apps", {}).execute()
        return list(res.data or [])

    def get_app_audit(self, slug: str) -> Optional[Dict[str, Any]]:
        res = self._client.rpc("ag_get_app_audit", {"p_slug": slug}).execute()
        return res.data if isinstance(res.data, dict) else None

    def search_psychology(
        self,
        query: Optional[str] = None,
        category: Optional[str] = None,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        res = self._client.rpc(
            "ag_search_psychology",
            {"p_query": query, "p_category": category, "p_limit": limit},
        ).execute()
        return list(res.data or [])

    def query_patterns(
        self,
        query: Optional[str] = None,
        app_slug: Optional[str] = None,
        tool: Optional[str] = None,
        psychology: Optional[str] = None,
        strategy_type: Optional[str] = None,
        event_name: Optional[str] = None,
        surface: Optional[str] = None,
        limit: int = 25,
    ) -> Dict[str, Any]:
        res = self._client.rpc(
            "ag_query_patterns",
            {
                "p_query": query,
                "p_app_slug": app_slug,
                "p_tool": tool,
                "p_psychology": psychology,
                "p_strategy_type": strategy_type,
                "p_event_name": event_name,
                "p_surface": surface,
                "p_limit": limit,
            },
        ).execute()
        return dict(res.data or {"apps": [], "screens": [], "strategies": [], "tools": []})

    def save_audit_bundle(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        res = self._client.rpc("ag_save_audit_bundle", {"p_payload": payload}).execute()
        return dict(res.data or {})


class InMemoryRpcRepository:
    """Fast offline fake repository for unit testing FastAPI + MCP endpoints."""

    def __init__(
        self,
        apps: Optional[Dict[str, Dict[str, Any]]] = None,
        psychology: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        self.audits: Dict[str, Dict[str, Any]] = dict(apps or {})
        self.psychology: List[Dict[str, Any]] = list(psychology or [])
        self.saved_payloads: List[Dict[str, Any]] = []

    def list_apps(self) -> List[Dict[str, Any]]:
        return [
            {
                "slug": slug,
                "name": bundle.get("app", {}).get("name", slug),
                "category": bundle.get("app", {}).get("category", ""),
                "tool_count": len(bundle.get("detected_tools", [])),
                "event_count": len(bundle.get("tracked_events", [])),
                "screen_count": len(bundle.get("mobbin_screens", [])),
                "insight_count": len(bundle.get("growth_insights", [])),
                "report_count": len(bundle.get("audit_reports", [])),
            }
            for slug, bundle in self.audits.items()
        ]

    def get_app_audit(self, slug: str) -> Optional[Dict[str, Any]]:
        return self.audits.get(slug)

    def search_psychology(
        self,
        query: Optional[str] = None,
        category: Optional[str] = None,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        rows = self.psychology
        if category:
            rows = [r for r in rows if r.get("category", "").lower() == category.lower()]
        if query:
            q = query.lower()
            rows = [
                r
                for r in rows
                if q in r.get("name", "").lower()
                or q in r.get("one_liner", "").lower()
                or q in r.get("slug", "").lower()
            ]
        return rows[:limit]

    def query_patterns(
        self,
        query: Optional[str] = None,
        app_slug: Optional[str] = None,
        tool: Optional[str] = None,
        psychology: Optional[str] = None,
        strategy_type: Optional[str] = None,
        event_name: Optional[str] = None,
        surface: Optional[str] = None,
        limit: int = 25,
    ) -> Dict[str, Any]:
        q = (query or "").strip().lower() or None
        app_f = (app_slug or "").strip().lower() or None
        tool_f = (tool or "").strip().lower() or None
        psych_f = (psychology or "").strip().lower() or None
        stype_f = (strategy_type or "").strip().lower() or None
        ev_f = (event_name or "").strip().lower() or None
        surf_f = (surface or "").strip().lower() or None

        screens: List[Dict[str, Any]] = []
        strategies: List[Dict[str, Any]] = []
        tools: List[Dict[str, Any]] = []
        apps_seen: Dict[str, str] = {}

        for slug, bundle in self.audits.items():
            if app_f and slug.lower() != app_f:
                continue
            app_name = bundle.get("app", {}).get("name", slug)
            app_tools = bundle.get("detected_tools", [])
            ev_links = bundle.get("screen_event_links", [])
            psych_links = bundle.get("screen_psychology_links", [])
            insights = bundle.get("growth_insights", [])

            for t in app_tools:
                if surf_f and t.get("surface", "").lower() != surf_f:
                    continue
                if tool_f and tool_f not in t.get("vendor_key", "").lower() and tool_f not in t.get("vendor_name", "").lower():
                    continue
                if q and q not in str(t).lower():
                    continue
                tools.append({"app_slug": slug, "app_name": app_name, **t})
                apps_seen[slug] = app_name

            for g in insights:
                if surf_f and g.get("surface", "").lower() != surf_f:
                    continue
                if stype_f and g.get("strategy_type", "growth").lower() != stype_f:
                    continue
                if q and q not in str(g).lower():
                    continue
                strategies.append({"app_slug": slug, "app_name": app_name, **g})
                apps_seen[slug] = app_name

            for s in bundle.get("mobbin_screens", []):
                sid = s.get("mobbin_screen_id")
                s_evs = [l for l in ev_links if l.get("mobbin_screen_id") == sid]
                s_psych = [p for p in psych_links if p.get("mobbin_screen_id") == sid]
                s_strats = [
                    g for g in insights
                    if g.get("mobbin_screen_id") == sid
                    or (not g.get("mobbin_screen_id") and s.get("mobbin_flow_id") and g.get("mobbin_flow_id") == s.get("mobbin_flow_id"))
                ]
                row = {
                    "app_slug": slug,
                    "app_name": app_name,
                    **s,
                    "linked_events": s_evs,
                    "psychology_principles": s_psych,
                    "linked_strategies": s_strats,
                    "app_tools": app_tools,
                }
                if tool_f and not any(tool_f in str(t.get("vendor_key", "")).lower() or tool_f in str(t.get("vendor_name", "")).lower() for t in app_tools):
                    continue
                if psych_f and not any(psych_f in str(p.get("principle_slug", "")).lower() or psych_f in str(p.get("principle_name", "")).lower() for p in s_psych):
                    continue
                if ev_f and not any(ev_f in str(e.get("event_name", "")).lower() for e in s_evs):
                    continue
                if stype_f and not any(stype_f == str(g.get("strategy_type", "growth")).lower() for g in s_strats):
                    continue
                if surf_f and s.get("platform", "").lower() != surf_f and not any(e.get("surface", "").lower() == surf_f for e in s_evs):
                    continue
                if q and q not in str(row).lower():
                    continue
                screens.append(row)
                apps_seen[slug] = app_name

        return {
            "apps": [{"slug": k, "name": v} for k, v in apps_seen.items()],
            "screens": screens[:limit],
            "strategies": strategies[:limit],
            "tools": tools[:limit],
        }

    def save_audit_bundle(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        self.saved_payloads.append(payload)
        app = payload.get("app", {})
        slug = app["slug"]
        existing = self.audits.setdefault(
            slug,
            {
                "app": app,
                "audit_runs": [],
                "detected_tools": [],
                "tracked_events": [],
                "mobbin_flows": [],
                "mobbin_screens": [],
                "screen_event_links": [],
                "screen_psychology_links": [],
                "growth_insights": [],
                "audit_reports": [],
            },
        )
        existing["app"] = {**existing["app"], **app}
        if payload.get("audit_run"):
            existing["audit_runs"].append(payload["audit_run"])
        for key in (
            "detected_tools",
            "tracked_events",
            "mobbin_flows",
            "mobbin_screens",
            "screen_event_links",
            "screen_psychology_links",
        ):
            items = payload.get(key) or []
            existing[key].extend(items)

        insights_in = payload.get("growth_insights") or []
        insight_map = {
            (row.get("surface", "cross_platform"), row.get("title", "")): row
            for row in existing.setdefault("growth_insights", [])
        }
        for item in insights_in:
            k = (item.get("surface", "cross_platform"), item.get("title", ""))
            insight_map[k] = {**insight_map.get(k, {}), **item}
        existing["growth_insights"] = list(insight_map.values())

        reports_in = payload.get("audit_reports") or []
        report_map = {
            row.get("report_type", "full_teardown"): row
            for row in existing.setdefault("audit_reports", [])
        }
        for item in reports_in:
            rt = item.get("report_type", "full_teardown")
            report_map[rt] = {**report_map.get(rt, {}), **item}
        existing["audit_reports"] = list(report_map.values())

        return {
            "app_id": f"fake-{slug}",
            "audit_run_id": f"fake-run-{len(existing['audit_runs'])}",
            "counts": {
                k: len(payload.get(k) or [])
                for k in (
                    "detected_tools",
                    "tracked_events",
                    "mobbin_flows",
                    "mobbin_screens",
                    "screen_event_links",
                    "screen_psychology_links",
                    "growth_insights",
                    "audit_reports",
                )
            },
            "skipped": {
                "screen_event_links": 0,
                "screen_psychology_links": 0,
            },
        }
