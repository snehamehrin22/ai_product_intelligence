"""Playwright web audit runner + local mobile capture JSONL ingestion helpers."""
import json
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from core.redaction import scrub_dict, scrub_text, scrub_url
from core.stack import label_host
from core.vendors import classify


def _collect_storage_names(context: Any, page: Any) -> Dict[str, Any]:
    now = time.time()
    cookies = [
        {
            "name": c["name"],
            "domain": c["domain"],
            "days": round((c["expires"] - now) / 86400) if c.get("expires", 0) > 0 else "session",
        }
        for c in context.cookies()
    ]
    local_keys: Dict[str, List[str]] = {}
    for frame in page.frames:
        try:
            keys = frame.evaluate("Object.keys(localStorage)")
        except Exception:
            continue
        if keys:
            local_keys[frame.url.split("?")[0]] = list(keys)
    return {"cookies": cookies, "local_storage_keys": local_keys}


def _build_detected_tools(
    surface: str,
    host_obs: List[Any],
    records: List[Any],
) -> tuple[List[Dict[str, Any]], List[str]]:
    by_vendor: Dict[str, Dict[str, Any]] = {}
    unknown_hosts: set[str] = set()

    for obs in host_obs:
        host = obs.host
        if obs.vendor:
            vk = classify(f"https://{host}") or obs.vendor.lower().replace(" ", "_").replace("/", "_")
            entry = by_vendor.setdefault(
                vk,
                {
                    "surface": surface,
                    "vendor_key": vk,
                    "vendor_name": obs.vendor,
                    "category": obs.category or "analytics",
                    "confidence": "confirmed",
                    "hosts": set(),
                    "tls_status": obs.status,
                    "purpose": "",
                },
            )
            entry["hosts"].add(host)
            if obs.status in ("tls_failed", "websocket"):
                entry["tls_status"] = obs.status
        else:
            unknown_hosts.add(host)

    for rec in records:
        if rec.vendor not in by_vendor:
            lbl = label_host(urlparse(rec.url).hostname or "")
            by_vendor[rec.vendor] = {
                "surface": surface,
                "vendor_key": rec.vendor,
                "vendor_name": lbl[0] if lbl else rec.vendor,
                "category": lbl[1] if lbl else "analytics",
                "confidence": "confirmed",
                "hosts": {urlparse(rec.url).hostname or ""},
                "tls_status": "ok",
                "purpose": "first-party proxy" if rec.is_first_party_proxy else "",
            }

    tools = []
    for entry in by_vendor.values():
        hosts = sorted(h for h in entry.pop("hosts") if h)
        entry["evidence"] = ", ".join(hosts[:6])
        tools.append(entry)
    return tools, sorted(unknown_hosts)


def run_web_audit(
    url: str,
    extra_paths: Optional[List[str]] = None,
    steps: Optional[List[str]] = None,
    timeout_ms: int = 60000,
) -> Dict[str, Any]:
    """Run a safe, read-only headless Chromium audit and return a bundle payload.

    Never clicks "Accept All" cookie banners, never fills forms, and refuses payment CTAs.
    """
    from playwright.sync_api import sync_playwright
    from core.recorder import Recorder
    from web.capture_funnel import run_step

    site_host = (urlparse(url).hostname or "").lower()
    base = url.rstrip("/")
    all_targets = [url] + [base + (p if p.startswith("/") else f"/{p}") for p in (extra_paths or [])]

    with tempfile.TemporaryDirectory(prefix="ag_web_") as tmp:
        out = Path(tmp) / "events.jsonl"
        hosts_out = Path(tmp) / "hosts.jsonl"
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            rec = Recorder(
                context,
                out,
                detect_first_party=True,
                capture_flags=True,
                redact=True,
                track_unknown_hosts=True,
                site_host=site_host,
                hosts_path=hosts_out,
            )
            page = context.new_page()
            rec.attach_page(page)

            for i, target in enumerate(all_targets):
                rec.step = "load" if i == 0 else f"goto:{urlparse(target).path or '/'}"
                page.goto(target, wait_until="domcontentloaded", timeout=timeout_ms)
                page.wait_for_timeout(5000)

            for step in steps or []:
                rec.step = step
                run_step(page, step)
                page.wait_for_timeout(2500)

            storage = _collect_storage_names(context, page)
            globals_seen = page.evaluate(
                """() => Object.keys(window).filter(k => /^(analytics|dataLayer|gtag|fbq|ttq|posthog|amplitude|mixpanel|Sentry|Intercom|klaviyo|Stripe|Shopify|Webflow)/.test(k)).slice(0, 25)"""
            )
            browser.close()

    tools, unknown = _build_detected_tools("web", rec.host_observations, rec.records)
    tracked_events: List[Dict[str, Any]] = []
    for r in rec.records:
        names = r.event_names or ["(request)"]
        for name in names:
            tracked_events.append(
                {
                    "surface": "web",
                    "step_label": r.step,
                    "vendor_key": r.vendor,
                    "event_name": name,
                    "properties": r.params,
                    "http_method": r.method,
                    "http_status": r.status,
                    "endpoint_url": r.url,
                    "is_first_party_proxy": r.is_first_party_proxy,
                    "response_summary": r.response_summary,
                    "event_ts": r.event_ts,
                }
            )

    summary_lines = [
        f"Audited {url} ({len(all_targets)} pages, {len(steps or [])} extra steps).",
        f"Window globals: {', '.join(globals_seen) or '(none)'}.",
        f"Detected tools: {len(tools)}. Tracked events: {len(tracked_events)}. Unknown hosts: {len(unknown)}.",
    ]
    return {
        "audit_run": {
            "surface": "web",
            "auth_state": "logged_out",
            "consent_state": "declined",
            "device_profile": "Cloud headless Chromium 1440x900",
            "summary_markdown": "\n".join(summary_lines),
            "storage_audit": storage,
        },
        "detected_tools": tools,
        "tracked_events": tracked_events,
        "unknown_hosts": unknown,
        "globals": globals_seen,
    }


def inspect_web_page(
    url: str,
    steps: Optional[List[str]] = None,
    timeout_ms: int = 60000,
) -> Dict[str, Any]:
    """Inspect visible headings, clickable links/buttons, overlays, and form field names on a page.

    Never clicks "Accept All" cookie banners and never fills or submits forms.
    """
    from playwright.sync_api import sync_playwright
    from web.capture_funnel import run_step
    from web.inspect_page import LIST_JS

    headings_js = """() => [...document.querySelectorAll('h1,h2,h3')]
      .filter(e => e.offsetParent !== null || getComputedStyle(e).position === 'fixed')
      .map(e => (e.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 120))
      .filter(Boolean)
      .slice(0, 25)"""

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        page.wait_for_timeout(4000)
        for step in steps or []:
            run_step(page, step)
            page.wait_for_timeout(2000)

        title = page.title()
        final_url = page.url
        try:
            headings = page.evaluate(headings_js)
        except Exception:
            headings = []

        frames_out: List[Dict[str, Any]] = []
        for frame in page.frames:
            if not frame.url.startswith("http"):
                continue
            try:
                info = frame.evaluate(LIST_JS)
            except Exception:
                continue
            if not (info.get("clicks") or info.get("forms") or info.get("overlays")):
                continue
            frames_out.append(
                {
                    "frame_url": scrub_url(frame.url),
                    "overlays": list(info.get("overlays") or []),
                    "clicks": [
                        {"text": c[0], "href": c[1] or None}
                        for c in (info.get("clicks") or [])
                    ],
                    "forms": list(info.get("forms") or []),
                }
            )
        browser.close()

    return {
        "url": url,
        "final_url": scrub_url(final_url),
        "title": title,
        "headings": list(headings or []),
        "frames": frames_out,
    }


def parse_capture_jsonl(
    events_jsonl: str,
    hosts_jsonl: Optional[str],
    surface: str,
    *,
    auth_state: str = "logged_out",
    app_version: Optional[str] = None,
) -> Dict[str, Any]:
    """Convert uploaded Android/iOS/webapp JSONL into a redacted `ag_save_audit_bundle` payload."""
    from core.schemas import CapturedRequest, HostObservation

    records: List[CapturedRequest] = []
    for line in (events_jsonl or "").splitlines():
        if not line.strip():
            continue
        raw = json.loads(line)
        req = CapturedRequest.model_validate(raw)
        req.url = scrub_url(req.url)
        req.frame_url = scrub_url(req.frame_url)
        req.params = scrub_dict(req.params)
        if req.raw_body:
            req.raw_body = scrub_text(req.raw_body)
        if req.response_summary:
            req.response_summary = scrub_dict(req.response_summary)
        records.append(req)

    host_obs: List[HostObservation] = []
    for line in (hosts_jsonl or "").splitlines():
        if not line.strip():
            continue
        host_obs.append(HostObservation.model_validate(json.loads(line)))

    tools, unknown = _build_detected_tools(surface, host_obs, records)
    tracked_events: List[Dict[str, Any]] = []
    for r in records:
        names = r.event_names or ["(request)"]
        for name in names:
            tracked_events.append(
                {
                    "surface": surface,
                    "step_label": r.step,
                    "vendor_key": r.vendor,
                    "event_name": name,
                    "properties": r.params,
                    "http_method": r.method,
                    "http_status": r.status,
                    "endpoint_url": r.url,
                    "is_first_party_proxy": r.is_first_party_proxy,
                    "response_summary": r.response_summary,
                    "event_ts": r.event_ts,
                }
            )

    return {
        "audit_run": {
            "surface": surface,
            "auth_state": auth_state,
            "consent_state": "not_applicable" if surface in ("android", "ios") else "declined",
            "app_version": app_version,
            "device_profile": f"Uploaded {surface} capture JSONL",
            "summary_markdown": f"Ingested {len(tracked_events)} events and {len(tools)} tools ({len(unknown)} unknown hosts).",
        },
        "detected_tools": tools,
        "tracked_events": tracked_events,
    }
