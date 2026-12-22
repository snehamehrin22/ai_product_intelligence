"""Pure parser for Apple iOS App Privacy Report NDJSON exports."""
import json
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from core.schemas import HostObservation
from core.stack import label_host
from core.vendors import classify


def _parse_ts(raw: object) -> float:
    if isinstance(raw, (int, float)) and raw > 0:
        return float(raw) / 1000.0 if raw > 1e12 else float(raw)
    if isinstance(raw, str):
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except ValueError:
            return 0.0
    return 0.0


def parse_apple_privacy_report(
    ndjson_text: str, bundle_filter: Optional[str] = None
) -> List[HostObservation]:
    """Aggregate networkActivity rows from an iOS App Privacy Report NDJSON string."""
    needle = bundle_filter.lower() if bundle_filter else None
    agg: Dict[Tuple[str, str], Dict[str, object]] = {}

    for line in ndjson_text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except (ValueError, TypeError):
            continue
        if not isinstance(row, dict):
            continue

        row_type = row.get("type")
        bundle = row.get("bundleID") or row.get("bundleId")
        domain = row.get("domain")
        if row_type is not None and row_type != "networkActivity":
            continue
        if not isinstance(bundle, str) or not isinstance(domain, str) or not domain:
            continue
        if needle and needle not in bundle.lower():
            continue

        hits_raw = row.get("hits", 1)
        hits = int(hits_raw) if isinstance(hits_raw, (int, float)) and hits_raw > 0 else 1
        ts = _parse_ts(row.get("timeStamp") or row.get("timestamp"))

        key = (bundle, domain.lower())
        if key not in agg:
            agg[key] = {"hits": hits, "ts": ts}
        else:
            agg[key]["hits"] = int(agg[key]["hits"]) + hits
            prev_ts = float(agg[key]["ts"])
            if ts > 0 and (prev_ts == 0.0 or ts < prev_ts):
                agg[key]["ts"] = ts

    observations: List[HostObservation] = []
    for (bundle, domain), info in agg.items():
        vendor_key = classify(f"https://{domain}")
        stack_label = label_host(domain)
        vendor = vendor_key or (stack_label[0] if stack_label else None)
        category = stack_label[1] if stack_label else ("analytics" if vendor_key else None)
        observations.append(
            HostObservation(
                ts=float(info["ts"]),
                step="privacy_report",
                host=domain,
                vendor=vendor,
                category=category,
                status="privacy_report",
                count=int(info["hits"]),
                app_bundle=bundle,
            )
        )

    observations.sort(key=lambda o: (-o.count, o.app_bundle or "", o.host))
    return observations


def summarize_privacy_report(observations: List[HostObservation]) -> str:
    """Format aggregated App Privacy Report observations into grouped sections."""
    if not observations:
        return "No matching networkActivity rows found."

    analytics_cats = {
        "analytics",
        "analytics/ads",
        "analytics/mobile",
        "cdp/analytics",
        "product analytics",
        "attribution",
        "experimentation",
        "paywall/subscriptions",
        "messaging/crm",
        "session replay",
        "ads",
        "ads/measurement",
        "errors",
        "monitoring/rum",
        "ai support",
    }

    confirmed: List[HostObservation] = []
    other_known: List[HostObservation] = []
    unknown: List[HostObservation] = []

    for obs in observations:
        if obs.category in analytics_cats or (obs.vendor and not obs.category):
            confirmed.append(obs)
        elif obs.vendor:
            other_known.append(obs)
        else:
            unknown.append(obs)

    def _fmt(rows: List[HostObservation]) -> List[str]:
        lines = []
        for r in rows:
            tag = f"{r.vendor} ({r.category})" if r.vendor and r.category else (r.vendor or "unknown")
            lines.append(f"  {r.count:>4}x  {r.host:<38} {tag:<28} [{r.app_bundle}]")
        return lines

    parts = [f"App Privacy Report summary ({len(observations)} app-domain pairs)"]
    parts.append("\n== Confirmed Analytics / SDKs ==")
    parts.extend(_fmt(confirmed) or ["  (none)"])
    parts.append("\n== Other Known Vendors ==")
    parts.extend(_fmt(other_known) or ["  (none)"])
    parts.append("\n== Unknown / First-Party Domains ==")
    parts.extend(_fmt(unknown) or ["  (none)"])
    return "\n".join(parts)
