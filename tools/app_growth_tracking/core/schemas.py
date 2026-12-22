"""Pydantic models for app_growth_tracking (single source of truth)."""
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class CapturedRequest(BaseModel):
    """One network request that matched a known or proxied analytics vendor."""

    ts: float = Field(..., description="Unix time the request was seen")
    step: str = Field(..., description="Funnel step active when the request fired")
    vendor: str = Field(..., description="Vendor label, e.g. ga4, segment, braze")
    method: str
    url: str
    frame_url: str = Field("", description="Origin frame URL, or 'ios-app' / 'android-app'")
    status: Optional[int] = None
    event_names: List[str] = Field(default_factory=list)
    params: Dict[str, Any] = Field(default_factory=dict, description="Parsed redacted event properties")
    raw_body: Optional[str] = Field(None, description="Truncated POST body for unparsed vendors")
    is_first_party_proxy: bool = Field(
        False, description="True when caught via first-party proxy/envelope heuristics"
    )
    event_ts: Optional[float] = Field(
        None, description="Earliest internal SDK event timestamp (Unix seconds), if present"
    )
    response_summary: Optional[Dict[str, Any]] = Field(
        None, description="Redacted feature-flag / experiment / paywall offering summary"
    )


class HostObservation(BaseModel):
    """One observed host (third-party SDK, TLS SNI, pinned failure, WebSocket, or Privacy Report)."""

    ts: float = Field(..., description="Unix time the host was observed")
    step: str = Field(..., description="Funnel step active when observed")
    host: str = Field(..., description="Hostname or SNI")
    vendor: Optional[str] = Field(None, description="Matched vendor label, if known")
    category: Optional[str] = Field(None, description="Vendor category, if known")
    status: str = Field(
        "ok",
        description="Observation status: ok | tls_failed | ignored | websocket | privacy_report",
    )
    count: int = Field(1, description="Hit count (e.g. aggregated from App Privacy Report)")
    app_bundle: Optional[str] = Field(None, description="iOS bundle ID when available")


class AppRecord(BaseModel):
    """Canonical app row stored in app_growth.apps."""

    slug: str
    name: str
    category: str = ""
    web_url: Optional[str] = None
    webapp_url: Optional[str] = None
    ios_bundle_id: Optional[str] = None
    android_package: Optional[str] = None
    notes: str = ""


class AuditRunRecord(BaseModel):
    """One capture run for an app surface (web, webapp, android, ios)."""

    app_slug: str
    surface: str = Field(..., pattern=r"^(web|webapp|android|ios)$")
    auth_state: str = "logged_out"
    consent_state: str = "declined"
    app_version: Optional[str] = None
    build_number: Optional[str] = None
    device_profile: str = ""
    summary_markdown: str = ""
    storage_audit: Dict[str, Any] = Field(default_factory=dict)


class DetectedToolRecord(BaseModel):
    """A confirmed or inferred SDK/tool detected during an audit run."""

    surface: str = Field(..., pattern=r"^(web|webapp|android|ios)$")
    vendor_key: str
    vendor_name: str
    category: str
    confidence: str = "confirmed"
    evidence: str = ""
    tls_status: str = "ok"
    purpose: str = ""


class MobbinFlowRecord(BaseModel):
    """A Mobbin user flow stored in app_growth.mobbin_flows."""

    mobbin_flow_id: str
    platform: str = Field(..., pattern=r"^(ios|web)$")
    flow_name: str
    mobbin_url: str
    screen_count: int = 0
    growth_notes: str = ""
    metadata: Dict[str, Any] = Field(default_factory=dict)


class MobbinScreenRecord(BaseModel):
    """One Mobbin screen tied to a flow and aligned to capture step labels."""

    mobbin_screen_id: str
    mobbin_flow_id: Optional[str] = None
    platform: str = Field(..., pattern=r"^(ios|web)$")
    step_order: int = 0
    screen_slug: str
    screen_title: str
    mobbin_url: str
    ui_elements: List[str] = Field(default_factory=list)
    growth_tactics: List[str] = Field(default_factory=list)
    notes: str = ""


class ScreenEventLinkRecord(BaseModel):
    """Link between a Mobbin screen and a tracked analytics event on a surface."""

    screen_slug: str
    mobbin_screen_id: str
    surface: str = Field(..., pattern=r"^(web|webapp|android|ios)$")
    step_label: str
    vendor_key: str
    event_name: str
    match_method: str = Field(..., pattern=r"^(exact_step_label|screen_name_match|manual)$")
    confidence: float = Field(..., ge=0.0, le=1.0)
    growth_takeaway: str = ""
