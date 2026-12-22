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
            "growth_insights",
        ):
            items = payload.get(key) or []
            existing[key].extend(items)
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
                )
            },
        }
