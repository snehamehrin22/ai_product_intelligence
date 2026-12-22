"""Classify requests by analytics vendor and parse event names/properties.

Pure functions, no I/O. Rules are ordered; first match wins.
"""
import base64
import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from .redaction import scrub_dict

VENDOR_RULES: List[Tuple[str, str, Optional[str]]] = [
    ("ga4", r"(^|\.)(google-analytics|analytics\.google)\.com$", r"/g/collect"),
    ("google_ads", r"(^|\.)(doubleclick\.net|google\.com|google\.[a-z.]+)$", r"/(pagead|ccm/collect|rmkt)"),
    ("meta_pixel", r"(^|\.)facebook\.(com|net)$", r"^/tr"),
    ("tiktok_pixel", r"(^|\.)tiktok\.com$", r"/(api/v\d/pixel|i18n/pixel)"),
    ("linkedin", r"(^|\.)ads\.linkedin\.com$", None),
    ("clarity", r"(^|\.)clarity\.ms$", r"/collect"),
    ("segment", r"(^|\.)segment\.(io|com)$", r"/v1/"),
    ("amplitude", r"(^|\.)amplitude\.com$", None),
    ("mixpanel", r"(^|\.)mixpanel\.com$", r"/(track|engage|decide)"),
    ("posthog", r"(^|\.)posthog\.com$", r"/(e|i/v0/e|batch|decide|flags)"),
    ("klaviyo", r"(^|\.)klaviyo\.com$", r"/(client|api)/"),
    ("hotjar", r"(^|\.)hotjar\.(com|io)$", None),
    ("pinterest", r"(^|\.)pinterest\.com$", r"/(ct|v3)"),
    ("snap_pixel", r"(^|\.)snapchat\.com$", None),
    ("statsig", r"(^|\.)(statsig(api)?\.com|(prodregistryv2|featureassets|featuregates)\.org)$", None),
    ("launchdarkly", r"(^|\.)launchdarkly\.com$", None),
    ("firebase", r"(^|\.)(app-measurement\.com|firebaselogging[a-z-]*\.googleapis\.com|firebaseremoteconfig\.googleapis\.com)$", None),
    ("appsflyer", r"(^|\.)appsflyer\.com$", None),
    ("adjust", r"(^|\.)adjust\.(com|io|world)$", None),
    ("branch", r"(^|\.)branch\.io$", None),
    ("revenuecat", r"(^|\.)revenuecat\.com$", None),
    ("braze", r"(^|\.)braze\.(com|eu)$", None),
    ("onesignal", r"(^|\.)onesignal\.com$", None),
    ("singular", r"(^|\.)singular\.net$", None),
    ("kochava", r"(^|\.)kochava\.com$", None),
    ("sentry", r"(^|\.)sentry\.io$", r"/envelope|/store"),
    ("snowplow", r".*", r"/com\.snowplowanalytics\.snowplow/tp2"),
    ("rudderstack", r"(^|\.)(rudderlabs|rudderstack)\.com$", r"/v1/"),
    ("mparticle", r"(^|\.)mparticle\.com$", None),
    ("iterable", r"(^|\.)iterable\.com$", None),
    ("customer_io", r"(^|\.)customer\.io$", None),
    ("intercom", r"(^|\.)intercom\.io$", r"/(messenger|events|ping|api)"),
    ("superwall", r"(^|\.)superwall\.(me|com)$", None),
    ("adapty", r"(^|\.)adapty\.io$", None),
    ("qonversion", r"(^|\.)qonversion\.io$", None),
    ("optimizely", r"(^|\.)optimizely\.com$", None),
    ("split", r"(^|\.)split\.io$", None),
    ("growthbook", r"(^|\.)growthbook\.io$", None),
    ("eppo", r"(^|\.)eppo\.cloud$", None),
    ("fullstory", r"(^|\.)fullstory\.com$", None),
    ("noibu", r"(^|\.)noibu\.com$", None),
    ("decagon", r"(^|\.)decagon\.ai$", None),
    ("logrocket", r"(^|\.)(logrocket\.io|lr-ingest\.io|lr-in-prod\.com)$", None),
    ("datadog_rum", r"(^|[.-])datadoghq\.(com|eu)$", r"/api/v\d/(rum|logs)"),
    ("uxcam", r"(^|\.)uxcam\.com$", None),
    ("onetrust", r"(^|\.)(onetrust\.com|cookielaw\.org)$", None),
    ("heap", r"(^|\.)heapanalytics\.com$", None),
    ("pendo", r"(^|\.)pendo\.io$", None),
    ("facebook_app", r"(^|\.)graph\.facebook\.com$", r"/activities"),
]

_COMPILED = [
    (v, re.compile(h), re.compile(p) if p else None) for v, h, p in VENDOR_RULES
]

FLAG_VENDORS = frozenset(
    {"statsig", "launchdarkly", "optimizely", "split", "growthbook", "eppo", "superwall"}
)

_JSON_VENDORS = frozenset(
    {
        "segment",
        "rudderstack",
        "amplitude",
        "posthog",
        "tiktok_pixel",
        "braze",
        "revenuecat",
        "mparticle",
        "iterable",
        "customer_io",
        "superwall",
        "adapty",
        "heap",
        "pendo",
        "first_party_segment",
        "first_party_posthog",
        "first_party_amplitude",
        "first_party_analytics",
    }
)

_TELEMETRY_KEYS = frozenset(
    {
        "properties",
        "event_properties",
        "anonymous_id",
        "anonymousId",
        "distinct_id",
        "device_id",
        "session_id",
        "writeKey",
    }
)

_MAX_PROPS_PER_EVENT = 20
_MAX_SCALAR_LEN = 120
_MAX_FLAG_KEYS = 60


def classify(url: str) -> Optional[str]:
    """Return the vendor label for a URL, or None if it isn't analytics."""
    parsed = urlparse(url)
    for vendor, host_re, path_re in _COMPILED:
        if host_re.search(parsed.hostname or "") and (
            path_re is None or path_re.search(parsed.path)
        ):
            return vendor
    return None


def is_flag_endpoint(vendor: str, url: str) -> bool:
    """Return True if a request hits a feature-flag, experiment, or paywall config endpoint."""
    if vendor in FLAG_VENDORS:
        return True
    parsed = urlparse(url)
    host = parsed.hostname or ""
    path = parsed.path or ""
    if vendor in ("posthog", "first_party_posthog") and re.search(r"/(decide|flags)", path):
        return True
    if vendor == "amplitude" and (
        re.search(r"experiment\.amplitude\.com$", host) or "/v1/vardata" in path
    ):
        return True
    if vendor == "revenuecat" and re.search(r"/(offerings|subscribers)", path):
        return True
    if vendor == "firebase" and "firebaseremoteconfig" in host:
        return True
    return False


def detect_first_party_analytics(
    url: str, method: str, body: Optional[str]
) -> Optional[str]:
    """Detect analytics traffic proxied through a first-party domain."""
    path = urlparse(url).path or ""
    if "/g/collect" in path:
        return "ga4_proxy"
    if "/com.snowplowanalytics.snowplow/tp2" in path:
        return "snowplow_proxy"
    if (method or "").upper() != "POST":
        return None
    if re.search(
        r"/(event_logging|events/batch|telemetry/batch|analytics/batch)(/|$)",
        path,
        re.IGNORECASE,
    ):
        return "first_party_analytics"
    if not body:
        return None
    try:
        data = json.loads(body)
    except (ValueError, TypeError):
        return None

    if isinstance(data, dict):
        batch = data.get("batch")
        if "anonymousId" in data or (
            isinstance(batch, list)
            and batch
            and any(isinstance(i, dict) and ("event" in i or "type" in i) for i in batch)
        ):
            if "api_key" in data and ("distinct_id" in data or batch):
                return "first_party_posthog"
            return "first_party_segment"

        if "api_key" in data and ("distinct_id" in data or batch) and (
            "event" in data or batch
        ):
            return "first_party_posthog"

        events = data.get("events")
        if "api_key" in data and isinstance(events, list) and events and any(
            isinstance(i, dict) and isinstance(i.get("event_type"), str) for i in events
        ):
            return "first_party_amplitude"

        items = events if isinstance(events, list) else [data]
    elif isinstance(data, list):
        items = data
    else:
        return None

    for item in items:
        if not isinstance(item, dict):
            continue
        has_event_key = any(
            isinstance(item.get(k), str) for k in ("event", "event_name", "event_type")
        )
        if has_event_key and (
            bool(_TELEMETRY_KEYS.intersection(item.keys()))
            or (isinstance(data, dict) and bool(_TELEMETRY_KEYS.intersection(data.keys())))
        ):
            return "first_party_analytics"
    return None


def _flatten(qs: Dict[str, List[str]]) -> Dict[str, Any]:
    return {k: v[0] if len(v) == 1 else v for k, v in qs.items()}


def parse_ga4(url: str, body: Optional[str]) -> Tuple[List[str], Dict[str, Any]]:
    """Parse GA4 /g/collect into event names and properties."""
    base = _flatten(parse_qs(urlparse(url).query))
    lines = [base] + [_flatten(parse_qs(l)) for l in (body or "").splitlines() if l.strip()]
    names: List[str] = []
    props: Dict[str, Any] = {"tid": base.get("tid"), "dl": base.get("dl"), "dt": base.get("dt")}
    for i, line in enumerate(lines):
        en = line.get("en")
        if not en:
            continue
        names.append(en)
        for k, v in line.items():
            if k.startswith(("ep.", "epn.", "up.", "upn.")) or k in ("cu", "pr1", "pr2", "pr3"):
                props[f"{en}#{i}.{k}"] = v
    return names, {k: v for k, v in props.items() if v is not None}


def parse_meta(url: str) -> Tuple[List[str], Dict[str, Any]]:
    """Parse Meta pixel /tr request."""
    qs = _flatten(parse_qs(urlparse(url).query))
    name = qs.get("ev")
    props = {k: v for k, v in qs.items() if k.startswith("cd[") or k in ("dl", "id")}
    return ([name] if name else []), props


def _short_scalar(value: Any) -> Any:
    if isinstance(value, (bool, int, float)) or value is None:
        return value
    if isinstance(value, str):
        return value[:_MAX_SCALAR_LEN]
    return None


def _collect_event_props(
    item: Dict[str, Any], name: str, idx: int, extra_source: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    raw_props: Dict[str, Any] = {}
    sources: List[Dict[str, Any]] = []
    for key in ("properties", "event_properties", "traits", "data", "metadata", "event_data", "payload"):
        val = item.get(key)
        if isinstance(val, dict):
            sources.append(val)
    if isinstance(extra_source, dict):
        sources.append(extra_source)
    ctx = item.get("context")
    if isinstance(ctx, dict) and isinstance(ctx.get("page"), dict):
        page = ctx["page"]
        for pk in ("path", "url"):
            if pk in page:
                raw_props[f"context.page.{pk}"] = page[pk]

    for src in sources:
        for k, v in src.items():
            if len(raw_props) >= _MAX_PROPS_PER_EVENT:
                break
            scalar = _short_scalar(v)
            if scalar is not None:
                raw_props[str(k)] = scalar
        if len(raw_props) >= _MAX_PROPS_PER_EVENT:
            break

    if not raw_props:
        return {}
    scrubbed = scrub_dict(raw_props)
    return {f"{name}#{idx}.{k}": v for k, v in list(scrubbed.items())[:_MAX_PROPS_PER_EVENT]}


def parse_json_events(body: Optional[str]) -> Tuple[List[str], Dict[str, Any]]:
    """Best-effort event-name and scalar-property extraction from JSON bodies."""
    if not body:
        return [], {}
    try:
        data = json.loads(body)
    except (ValueError, TypeError):
        return [], {}
    items = (
        data
        if isinstance(data, list)
        else (data.get("batch") or data.get("events") or [data])
        if isinstance(data, dict)
        else []
    )
    names: List[str] = []
    props: Dict[str, Any] = {}
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        braze_props: Optional[Dict[str, Any]] = None
        n = item.get("event") or item.get("event_type") or item.get("event_name") or item.get("name")
        if not isinstance(n, str):
            for nested_key in ("event_data", "payload"):
                nested = item.get(nested_key)
                if isinstance(nested, dict):
                    cand = (
                        nested.get("event")
                        or nested.get("event_name")
                        or nested.get("event_type")
                        or nested.get("name")
                    )
                    if isinstance(cand, str):
                        n = cand
                        break
        if not isinstance(n, str) and isinstance(item.get("type"), str):
            t_val = item["type"]
            if t_val not in ("track", "page", "screen", "identify", "group", "alias"):
                n = t_val
        if n == "ce" and isinstance(item.get("data"), dict) and isinstance(item["data"].get("n"), str):
            n = item["data"]["n"]
            if isinstance(item["data"].get("p"), dict):
                braze_props = item["data"]["p"]
        if isinstance(n, str):
            names.append(n)
            props.update(_collect_event_props(item, n, i, extra_source=braze_props))
    return names, props


_DD_SKIP_USR_KEYS = frozenset(
    {"id", "account_uuid", "organization_id", "anonymous_id", "email", "name"}
)


def parse_datadog_rum(body: Optional[str]) -> Tuple[List[str], Dict[str, Any]]:
    """Parse Datadog RUM NDJSON payloads into action/view names and safe context props."""
    if not body:
        return [], {}
    items: List[Dict[str, Any]] = []
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except (ValueError, TypeError):
            continue
        if isinstance(obj, dict):
            items.append(obj)
    if not items:
        try:
            whole = json.loads(body)
        except (ValueError, TypeError):
            return [], {}
        if isinstance(whole, dict):
            items = [whole]
        elif isinstance(whole, list):
            items = [x for x in whole if isinstance(x, dict)]

    names: List[str] = []
    props: Dict[str, Any] = {}
    for i, item in enumerate(items):
        action_name = None
        action = item.get("action")
        if isinstance(action, dict):
            target = action.get("target")
            if isinstance(target, dict) and isinstance(target.get("name"), str) and target["name"]:
                action_name = target["name"]

        ev_type = item.get("type") if isinstance(item.get("type"), str) else None
        view = item.get("view")
        view_name = view.get("name") if isinstance(view, dict) and isinstance(view.get("name"), str) else None

        if action_name:
            name = action_name
        elif ev_type == "view" and view_name and view_name != "Unnamed":
            name = f"view:{view_name}"
        elif ev_type:
            name = ev_type
        else:
            continue
        names.append(name)

        raw_props: Dict[str, Any] = {}
        usr = item.get("usr")
        if isinstance(usr, dict):
            for k, v in usr.items():
                if k in _DD_SKIP_USR_KEYS:
                    continue
                scalar = _short_scalar(v)
                if scalar is not None:
                    raw_props[f"usr.{k}"] = scalar

        ctx = item.get("context")
        if isinstance(ctx, dict):
            for k, v in ctx.items():
                if k.endswith("_feature_flags") and isinstance(v, list):
                    raw_props[f"{k}_count"] = len(v)
                    sample = [str(x)[:60] for x in v[:10] if isinstance(x, (str, int, float))]
                    if sample:
                        raw_props[f"{k}_sample"] = ",".join(sample)[:_MAX_SCALAR_LEN]
                else:
                    scalar = _short_scalar(v)
                    if scalar is not None:
                        raw_props[str(k)] = scalar
                if len(raw_props) >= _MAX_PROPS_PER_EVENT:
                    break

        if raw_props:
            scrubbed = scrub_dict(raw_props)
            props.update({f"{name}#{i}.{k}": v for k, v in list(scrubbed.items())[:_MAX_PROPS_PER_EVENT]})
    return names, props


def parse_amplitude(url: str, body: Optional[str]) -> Tuple[List[str], Dict[str, Any]]:
    """Parse Amplitude JSON HTTP API or form-encoded (`e=<json>`) payloads."""
    raw = parse_qs(body or "").get("e") or parse_qs(urlparse(url).query).get("e")
    if raw:
        return parse_json_events(raw[0])
    return parse_json_events(body)


def parse_mixpanel(url: str, body: Optional[str]) -> Tuple[List[str], Dict[str, Any]]:
    """Parse Mixpanel /track base64 JSON `data` field."""
    raw = parse_qs(body or "").get("data") or parse_qs(urlparse(url).query).get("data")
    if not raw:
        return parse_json_events(body)
    try:
        decoded = base64.b64decode(raw[0] + "=" * (-len(raw[0]) % 4)).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return [], {}
    return parse_json_events(decoded)


def _coerce_ts(val: Any) -> Optional[float]:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, (int, float)):
        ts = float(val)
        if ts <= 0:
            return None
        return ts / 1000.0 if ts > 1e12 else ts
    if isinstance(val, str):
        try:
            dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except ValueError:
            return None
    return None


def extract_event_ts(body: Optional[str]) -> Optional[float]:
    """Return earliest internal SDK event timestamp (Unix seconds), or None."""
    if not body:
        return None
    try:
        data = json.loads(body)
    except (ValueError, TypeError):
        return None
    items = (
        data
        if isinstance(data, list)
        else (data.get("batch") or data.get("events") or [data])
        if isinstance(data, dict)
        else []
    )
    candidates: List[float] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        for key in ("time", "timestamp", "sentAt", "originalTimestamp"):
            ts = _coerce_ts(item.get(key))
            if ts is not None:
                candidates.append(ts)
    if not candidates and isinstance(data, dict):
        for key in ("time", "timestamp", "sentAt", "originalTimestamp"):
            ts = _coerce_ts(data.get(key))
            if ts is not None:
                candidates.append(ts)
    return min(candidates) if candidates else None


def parse_flag_response(
    vendor: str, url: str, resp_body: Optional[str]
) -> Optional[Dict[str, Any]]:
    """Summarize a feature-flag, experiment, or paywall response into a compact redacted dict."""
    if not resp_body:
        return None
    try:
        data = json.loads(resp_body)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict) or not data:
        return None

    summary: Dict[str, Any] = {}
    if vendor in ("posthog", "first_party_posthog") and isinstance(data.get("featureFlags"), dict):
        flags = data["featureFlags"]
        summary["featureFlags"] = {k: v for k, v in list(flags.items())[:_MAX_FLAG_KEYS]}
        if isinstance(data.get("featureFlagPayloads"), dict):
            summary["featureFlagPayloads_keys"] = list(data["featureFlagPayloads"].keys())[:_MAX_FLAG_KEYS]
    elif vendor == "launchdarkly":
        for k, v in list(data.items())[:_MAX_FLAG_KEYS]:
            if isinstance(v, dict) and "value" in v:
                summary[k] = (
                    v["value"]
                    if isinstance(v["value"], (bool, int, float, str, type(None)))
                    else type(v["value"]).__name__
                )
            elif isinstance(v, (bool, int, float, str, type(None))):
                summary[k] = v
    elif vendor == "statsig":
        for section in ("feature_gates", "dynamic_configs", "layer_configs"):
            sec = data.get(section)
            if isinstance(sec, dict):
                summary[section] = list(sec.keys())[:_MAX_FLAG_KEYS]
    elif vendor == "revenuecat":
        offerings = data.get("offerings")
        if isinstance(offerings, list):
            summary["offerings"] = [
                o.get("identifier")
                for o in offerings[:_MAX_FLAG_KEYS]
                if isinstance(o, dict) and o.get("identifier")
            ]
        elif isinstance(offerings, dict):
            summary["offerings"] = list(offerings.keys())[:_MAX_FLAG_KEYS]
        if isinstance(data.get("current_offering_id"), str):
            summary["current_offering_id"] = data["current_offering_id"]
        sub = data.get("subscriber")
        if isinstance(sub, dict) and isinstance(sub.get("entitlements"), dict):
            summary["entitlements"] = list(sub["entitlements"].keys())[:_MAX_FLAG_KEYS]
    elif vendor == "superwall":
        for section in ("triggers", "paywalls"):
            sec = data.get(section)
            if isinstance(sec, list):
                names = [
                    x.get("eventName") or x.get("name") or x.get("identifier")
                    for x in sec[:_MAX_FLAG_KEYS]
                    if isinstance(x, dict)
                ]
                summary[section] = [n for n in names if isinstance(n, str)]
            elif isinstance(sec, dict):
                summary[section] = list(sec.keys())[:_MAX_FLAG_KEYS]
    else:
        for k, v in list(data.items())[:_MAX_FLAG_KEYS]:
            if isinstance(v, (bool, int, float, str, type(None))):
                summary[k] = _short_scalar(v)
            elif isinstance(v, list):
                summary[k] = f"list[{len(v)}]"
            elif isinstance(v, dict):
                summary[k] = list(v.keys())[:20]

    return scrub_dict(summary) if summary else None


def parse(vendor: str, url: str, body: Optional[str]) -> Tuple[List[str], Dict[str, Any]]:
    """Dispatch to the right parser for a vendor."""
    if vendor in ("ga4", "ga4_proxy"):
        return parse_ga4(url, body)
    if vendor == "meta_pixel":
        return parse_meta(url)
    if vendor == "mixpanel":
        return parse_mixpanel(url, body)
    if vendor in ("amplitude", "first_party_amplitude"):
        return parse_amplitude(url, body)
    if vendor == "datadog_rum":
        return parse_datadog_rum(body)
    if vendor in _JSON_VENDORS:
        return parse_json_events(body)
    return [], {}
