"""mitmproxy addon: log analytics requests and observed hosts from iOS/Android."""
import json
import os
import sys
import time
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from mitmproxy import http, tls

from .redaction import scrub_dict, scrub_text, scrub_url
from .schemas import CapturedRequest, HostObservation
from .stack import label_host
from .vendors import (
    classify,
    detect_first_party_analytics,
    extract_event_ts,
    is_flag_endpoint,
    parse,
    parse_flag_response,
)

MAX_BODY_CHARS = 2000


class AnalyticsLogger:
    """Appends JSONL lines for analytics requests and host/TLS observations."""

    def __init__(
        self,
        out_path: Path,
        step_file: Path,
        hosts_path: Optional[Path] = None,
        redact: bool = True,
        platform: str = "ios-app",
    ) -> None:
        self.out_path = out_path
        self.step_file = step_file
        self.hosts_path = hosts_path or out_path.with_suffix(".hosts.jsonl")
        self.redact = redact
        self.platform = platform
        self._seen_hosts: set[tuple[str, str, str]] = set()
        out_path.parent.mkdir(parents=True, exist_ok=True)

    def _current_step(self) -> str:
        try:
            return self.step_file.read_text().strip() or "unmarked"
        except FileNotFoundError:
            return "unmarked"

    def _record_host(self, host: str, status: str) -> None:
        if not host:
            return
        host = host.lower()
        step = self._current_step()
        key = (step, host, status)
        if key in self._seen_hosts:
            return
        self._seen_hosts.add(key)
        lbl = label_host(host)
        vendor = classify(f"https://{host}") or (lbl[0] if lbl else None)
        category = lbl[1] if lbl else ("analytics" if vendor else None)
        obs = HostObservation(
            ts=time.time(),
            step=step,
            host=host,
            vendor=vendor,
            category=category,
            status=status,
        )
        self.hosts_path.parent.mkdir(parents=True, exist_ok=True)
        with self.hosts_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(obs.model_dump()) + "\n")

    def tls_clienthello(self, data: tls.ClientHelloData) -> None:
        """Record SNI hostname even when a host is ignored or fails TLS interception."""
        sni = getattr(data.client_hello, "sni", None)
        if sni:
            status = "ignored" if getattr(data, "ignore_connection", False) else "ok"
            self._record_host(sni, status=status)

    def tls_failed_client(self, data: tls.TlsData) -> None:
        """Record likely certificate-pinned hosts when client TLS handshake fails."""
        sni = getattr(data.conn, "sni", None)
        if not sni:
            server = getattr(data.context, "server", None)
            addr = getattr(server, "address", None)
            if isinstance(addr, tuple) and addr:
                sni = str(addr[0])
        if sni:
            self._record_host(sni, status="tls_failed")
            print(
                f"[PINNED?] {sni} failed TLS handshake — add to IGNORE_HOSTS if app stops working",
                file=sys.stderr,
            )

    def response(self, flow: http.HTTPFlow) -> None:
        """Called by mitmproxy when a response completes."""
        url = flow.request.pretty_url
        host = (urlparse(url).hostname or "").lower()
        if host:
            self._record_host(host, status="ok")

        body: Optional[str] = flow.request.get_text(strict=False) or None
        vendor = classify(url)
        is_1p_proxy = False
        if vendor is None:
            proxy_vendor = detect_first_party_analytics(url, flow.request.method, body)
            if proxy_vendor is not None:
                vendor = proxy_vendor
                is_1p_proxy = True
        if vendor is None:
            return

        names, params = parse(vendor, url, body)
        event_ts = extract_event_ts(body)
        response_summary = None
        if flow.response and is_flag_endpoint(vendor, url):
            resp_text = flow.response.get_text(strict=False) or None
            response_summary = parse_flag_response(vendor, url, resp_text)

        raw_body = body[:MAX_BODY_CHARS] if body and not names else None
        out_url = url
        if self.redact:
            out_url = scrub_url(url)
            params = scrub_dict(params)
            if raw_body is not None:
                raw_body = scrub_text(raw_body)
            if response_summary is not None:
                response_summary = scrub_dict(response_summary)

        rec = CapturedRequest(
            ts=time.time(),
            step=self._current_step(),
            vendor=vendor,
            method=flow.request.method,
            url=out_url,
            frame_url=self.platform,
            status=flow.response.status_code if flow.response else None,
            event_names=names,
            params=params,
            raw_body=raw_body,
            is_first_party_proxy=is_1p_proxy,
            event_ts=event_ts,
            response_summary=response_summary,
        )
        with self.out_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec.model_dump()) + "\n")


def build_from_env() -> AnalyticsLogger:
    """Create the logger from FUNNEL_* env vars (set by android/proxy.sh or ios/proxy.sh)."""
    out_path = Path(os.environ["FUNNEL_OUT"])
    hosts_env = os.environ.get("FUNNEL_HOSTS_OUT")
    redact = os.environ.get("FUNNEL_NO_REDACT", "").lower() not in ("1", "true", "yes")
    platform = os.environ.get("FUNNEL_PLATFORM", "ios-app")
    return AnalyticsLogger(
        out_path,
        Path(os.environ.get("FUNNEL_STEP_FILE", "data/ios_step.txt")),
        hosts_path=Path(hosts_env) if hosts_env else None,
        redact=redact,
        platform=platform,
    )
