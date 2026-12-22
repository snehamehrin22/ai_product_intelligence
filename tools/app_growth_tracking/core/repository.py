"""Persistence protocol + in-memory fake + Supabase repository for app_growth schema."""
from typing import Any, Dict, List, Optional, Protocol, Sequence
from uuid import uuid4

from .schemas import (
    AppRecord,
    AuditRunRecord,
    CapturedRequest,
    DetectedToolRecord,
    MobbinFlowRecord,
    MobbinScreenRecord,
    ScreenEventLinkRecord,
)


class GrowthTrackingRepository(Protocol):
    """Injectable persistence interface for offline tests and Supabase production writes."""

    def upsert_app(self, app: AppRecord) -> str: ...
    def create_audit_run(self, run: AuditRunRecord) -> str: ...
    def upsert_detected_tools(
        self, app_id: str, run_id: str, tools: Sequence[DetectedToolRecord]
    ) -> int: ...
    def insert_tracked_events(
        self, app_id: str, run_id: str, surface: str, events: Sequence[CapturedRequest]
    ) -> int: ...
    def upsert_mobbin_flows(
        self, app_id: str, flows: Sequence[MobbinFlowRecord]
    ) -> Dict[str, str]: ...
    def upsert_mobbin_screens(
        self, app_id: str, flow_id_map: Dict[str, str], screens: Sequence[MobbinScreenRecord]
    ) -> Dict[str, str]: ...
    def upsert_screen_event_links(
        self, app_id: str, screen_id_map: Dict[str, str], links: Sequence[ScreenEventLinkRecord]
    ) -> int: ...
    def insert_growth_insights(
        self, app_id: str, insights: Sequence[Dict[str, Any]]
    ) -> int: ...


class InMemoryGrowthRepository:
    """Offline fake repository for unit tests and local dry runs."""

    def __init__(self) -> None:
        self.apps: Dict[str, Dict[str, Any]] = {}
        self.audit_runs: Dict[str, Dict[str, Any]] = {}
        self.detected_tools: List[Dict[str, Any]] = []
        self.tracked_events: List[Dict[str, Any]] = []
        self.mobbin_flows: Dict[str, Dict[str, Any]] = {}
        self.mobbin_screens: Dict[str, Dict[str, Any]] = {}
        self.screen_event_links: List[Dict[str, Any]] = []
        self.growth_insights: List[Dict[str, Any]] = []

    def upsert_app(self, app: AppRecord) -> str:
        existing = self.apps.get(app.slug)
        app_id = existing["id"] if existing else str(uuid4())
        self.apps[app.slug] = {"id": app_id, **app.model_dump()}
        return app_id

    def create_audit_run(self, run: AuditRunRecord) -> str:
        run_id = str(uuid4())
        self.audit_runs[run_id] = {"id": run_id, **run.model_dump()}
        return run_id

    def upsert_detected_tools(
        self, app_id: str, run_id: str, tools: Sequence[DetectedToolRecord]
    ) -> int:
        for tool in tools:
            self.detected_tools.append({"app_id": app_id, "audit_run_id": run_id, **tool.model_dump()})
        return len(tools)

    def insert_tracked_events(
        self, app_id: str, run_id: str, surface: str, events: Sequence[CapturedRequest]
    ) -> int:
        for ev in events:
            self.tracked_events.append(
                {"app_id": app_id, "audit_run_id": run_id, "surface": surface, **ev.model_dump()}
            )
        return len(events)

    def upsert_mobbin_flows(
        self, app_id: str, flows: Sequence[MobbinFlowRecord]
    ) -> Dict[str, str]:
        id_map: Dict[str, str] = {}
        for flow in flows:
            existing = self.mobbin_flows.get(flow.mobbin_flow_id)
            fid = existing["id"] if existing else str(uuid4())
            self.mobbin_flows[flow.mobbin_flow_id] = {"id": fid, "app_id": app_id, **flow.model_dump()}
            id_map[flow.mobbin_flow_id] = fid
        return id_map

    def upsert_mobbin_screens(
        self, app_id: str, flow_id_map: Dict[str, str], screens: Sequence[MobbinScreenRecord]
    ) -> Dict[str, str]:
        id_map: Dict[str, str] = {}
        for scr in screens:
            existing = self.mobbin_screens.get(scr.mobbin_screen_id)
            sid = existing["id"] if existing else str(uuid4())
            self.mobbin_screens[scr.mobbin_screen_id] = {
                "id": sid,
                "app_id": app_id,
                "flow_id": flow_id_map.get(scr.mobbin_flow_id or ""),
                **scr.model_dump(),
            }
            id_map[scr.mobbin_screen_id] = sid
        return id_map

    def upsert_screen_event_links(
        self, app_id: str, screen_id_map: Dict[str, str], links: Sequence[ScreenEventLinkRecord]
    ) -> int:
        for link in links:
            self.screen_event_links.append(
                {
                    "app_id": app_id,
                    "mobbin_screen_uuid": screen_id_map.get(link.mobbin_screen_id),
                    **link.model_dump(),
                }
            )
        return len(links)

    def insert_growth_insights(
        self, app_id: str, insights: Sequence[Dict[str, Any]]
    ) -> int:
        for ins in insights:
            self.growth_insights.append({"app_id": app_id, **ins})
        return len(insights)


class SupabaseGrowthRepository:
    """Supabase adapter targeting the dedicated private `app_growth` schema.

    Note: `app_growth` is not exposed to anon/authenticated by default. Use the
    service_role key and expose `app_growth` in Supabase Data API settings (or
    load via direct Postgres/SQL) before calling PostgREST methods.
    """

    def __init__(self, url: str, service_role_key: str, schema: str = "app_growth") -> None:
        from supabase import create_client

        cleaned = url.strip().rstrip("/")
        if "dashboard/project/" in cleaned:
            project_id = cleaned.split("dashboard/project/")[-1].split("/")[0]
            cleaned = f"https://{project_id}.supabase.co"
        elif cleaned.lower().endswith("/rest/v1"):
            cleaned = cleaned[:-8].rstrip("/")

        self._client = create_client(cleaned, service_role_key.strip())
        self._schema = schema

    def _tbl(self, name: str) -> Any:
        return self._client.schema(self._schema).table(name)

    def upsert_app(self, app: AppRecord) -> str:
        res = self._tbl("apps").upsert(app.model_dump(), on_conflict="slug").execute()
        return str(res.data[0]["id"])

    def create_audit_run(self, run: AuditRunRecord) -> str:
        app_row = self._tbl("apps").select("id").eq("slug", run.app_slug).single().execute()
        payload = run.model_dump(exclude={"app_slug"})
        payload["app_id"] = app_row.data["id"]
        res = self._tbl("audit_runs").insert(payload).execute()
        return str(res.data[0]["id"])

    def upsert_detected_tools(
        self, app_id: str, run_id: str, tools: Sequence[DetectedToolRecord]
    ) -> int:
        if not tools:
            return 0
        rows = [{"app_id": app_id, "audit_run_id": run_id, **t.model_dump()} for t in tools]
        self._tbl("detected_tools").upsert(
            rows, on_conflict="app_id,surface,vendor_key"
        ).execute()
        return len(rows)

    def insert_tracked_events(
        self, app_id: str, run_id: str, surface: str, events: Sequence[CapturedRequest]
    ) -> int:
        rows: List[Dict[str, Any]] = []
        for ev in events:
            names = ev.event_names or ["(request)"]
            for name in names:
                rows.append(
                    {
                        "app_id": app_id,
                        "audit_run_id": run_id,
                        "surface": surface,
                        "step_label": ev.step,
                        "vendor_key": ev.vendor,
                        "event_name": name,
                        "properties": ev.params,
                        "http_method": ev.method,
                        "http_status": ev.status,
                        "endpoint_url": ev.url,
                        "is_first_party_proxy": ev.is_first_party_proxy,
                        "response_summary": ev.response_summary,
                        "event_ts": None if ev.event_ts is None else str(ev.event_ts),
                    }
                )
        if not rows:
            return 0
        self._tbl("tracked_events").insert(rows).execute()
        return len(rows)

    def upsert_mobbin_flows(
        self, app_id: str, flows: Sequence[MobbinFlowRecord]
    ) -> Dict[str, str]:
        if not flows:
            return {}
        rows = [{"app_id": app_id, **f.model_dump()} for f in flows]
        res = self._tbl("mobbin_flows").upsert(rows, on_conflict="mobbin_flow_id").execute()
        return {r["mobbin_flow_id"]: str(r["id"]) for r in res.data}

    def upsert_mobbin_screens(
        self, app_id: str, flow_id_map: Dict[str, str], screens: Sequence[MobbinScreenRecord]
    ) -> Dict[str, str]:
        if not screens:
            return {}
        rows = [
            {
                "app_id": app_id,
                "flow_id": flow_id_map.get(s.mobbin_flow_id or ""),
                "mobbin_screen_id": s.mobbin_screen_id,
                "platform": s.platform,
                "step_order": s.step_order,
                "screen_slug": s.screen_slug,
                "screen_title": s.screen_title,
                "mobbin_url": s.mobbin_url,
                "ui_elements": s.ui_elements,
                "growth_tactics": s.growth_tactics,
                "notes": s.notes,
            }
            for s in screens
        ]
        res = self._tbl("mobbin_screens").upsert(rows, on_conflict="mobbin_screen_id").execute()
        return {r["mobbin_screen_id"]: str(r["id"]) for r in res.data}

    def upsert_screen_event_links(
        self, app_id: str, screen_id_map: Dict[str, str], links: Sequence[ScreenEventLinkRecord]
    ) -> int:
        if not links:
            return 0
        rows = [
            {
                "app_id": app_id,
                "mobbin_screen_id": screen_id_map[l.mobbin_screen_id],
                "surface": l.surface,
                "step_label": l.step_label,
                "vendor_key": l.vendor_key,
                "event_name": l.event_name,
                "match_method": l.match_method,
                "confidence": l.confidence,
                "growth_takeaway": l.growth_takeaway,
            }
            for l in links
            if l.mobbin_screen_id in screen_id_map
        ]
        if not rows:
            return 0
        self._tbl("screen_event_links").upsert(
            rows, on_conflict="mobbin_screen_id,surface,vendor_key,event_name"
        ).execute()
        return len(rows)

    def insert_growth_insights(
        self, app_id: str, insights: Sequence[Dict[str, Any]]
    ) -> int:
        if not insights:
            return 0
        rows = [{"app_id": app_id, **ins} for ins in insights]
        self._tbl("growth_insights").insert(rows).execute()
        return len(rows)
