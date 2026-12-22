"""Record analytics requests from every frame of a Playwright browser context."""
import json
import time
from pathlib import Path
from typing import List, Optional
from urllib.parse import urlparse

from playwright.sync_api import BrowserContext, Page, Request, Response

from .redaction import scrub_dict, scrub_text, scrub_url
from .schemas import CapturedRequest, HostObservation
from .stack import is_first_party, label_host
from .vendors import (
    classify,
    detect_first_party_analytics,
    extract_event_ts,
    is_flag_endpoint,
    parse,
    parse_flag_response,
)

MAX_BODY_CHARS = 2000


class Recorder:
    """Context-level listener capturing iframes, 1P proxies, feature flags, and WebSockets."""

    def __init__(
        self,
        context: BrowserContext,
        out_path: Path,
        *,
        detect_first_party: bool = False,
        capture_flags: bool = False,
        redact: bool = False,
        track_unknown_hosts: bool = False,
        site_host: str = "",
        stream_to_disk: bool = False,
        hosts_path: Optional[Path] = None,
    ) -> None:
        self.step = "init"
        self.records: List[CapturedRequest] = []
        self.host_observations: List[HostObservation] = []
        self._by_request: dict[int, CapturedRequest] = {}
        self._pending_stream: set[int] = set()
        self._seen_hosts: set[tuple[str, str, str]] = set()
        self._out_path = out_path
        self._detect_first_party = detect_first_party
        self._capture_flags = capture_flags
        self._redact = redact
        self._track_unknown_hosts = track_unknown_hosts
        self._site_host = site_host
        self._stream_to_disk = stream_to_disk
        self.hosts_path = hosts_path
        if self._stream_to_disk:
            self._out_path.parent.mkdir(parents=True, exist_ok=True)
        context.on("request", self._on_request)
        context.on("response", self._on_response)

    def _record_host(self, host: str, status: str = "ok") -> None:
        if not host:
            return
        host = host.lower()
        key = (self.step, host, status)
        if key in self._seen_hosts:
            return
        self._seen_hosts.add(key)
        lbl = label_host(host)
        vendor = classify(f"https://{host}") or (lbl[0] if lbl else None)
        category = lbl[1] if lbl else ("analytics" if vendor else None)
        self.host_observations.append(
            HostObservation(
                ts=time.time(),
                step=self.step,
                host=host,
                vendor=vendor,
                category=category,
                status=status,
            )
        )

    def _append_record(self, rec: CapturedRequest) -> None:
        self._out_path.parent.mkdir(parents=True, exist_ok=True)
        with self._out_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec.model_dump()) + "\n")

    def _on_request(self, request: Request) -> None:
        raw_url = request.url
        host = (urlparse(raw_url).hostname or "").lower()
        try:
            body = request.post_data
        except Exception:
            body = None

        vendor = classify(raw_url)
        is_1p_proxy = False
        if vendor is None and self._detect_first_party:
            proxy_vendor = detect_first_party_analytics(raw_url, request.method, body)
            if proxy_vendor is not None:
                vendor = proxy_vendor
                is_1p_proxy = True

        if self._track_unknown_hosts and host and raw_url.startswith("http"):
            first_party = bool(self._site_host) and is_first_party(host, self._site_host)
            if (not first_party) or is_1p_proxy:
                self._record_host(host, status="ok")

        if vendor is None:
            return

        names, params = parse(vendor, raw_url, body)
        event_ts = extract_event_ts(body)
        try:
            frame_url = request.frame.url
        except Exception:
            frame_url = ""

        raw_body = body[:MAX_BODY_CHARS] if body and not names else None
        out_url = raw_url
        out_frame_url = frame_url
        if self._redact:
            out_url = scrub_url(raw_url)
            out_frame_url = scrub_url(frame_url)
            params = scrub_dict(params)
            if raw_body is not None:
                raw_body = scrub_text(raw_body)

        rec = CapturedRequest(
            ts=time.time(),
            step=self.step,
            vendor=vendor,
            method=request.method,
            url=out_url,
            frame_url=out_frame_url,
            event_names=names,
            params=params,
            raw_body=raw_body,
            is_first_party_proxy=is_1p_proxy,
            event_ts=event_ts,
        )
        self.records.append(rec)
        req_id = id(request)
        self._by_request[req_id] = rec

        if self._stream_to_disk:
            if self._capture_flags and is_flag_endpoint(vendor, raw_url):
                self._pending_stream.add(req_id)
            else:
                self._append_record(rec)

    def _on_response(self, response: Response) -> None:
        req_id = id(response.request)
        rec = self._by_request.get(req_id)
        if rec is None:
            return
        rec.status = response.status
        if self._capture_flags and is_flag_endpoint(rec.vendor, response.url):
            try:
                text = response.text()
            except Exception:
                text = None
            summary = parse_flag_response(rec.vendor, response.url, text)
            if summary:
                rec.response_summary = scrub_dict(summary) if self._redact else summary
        if self._stream_to_disk and req_id in self._pending_stream:
            self._pending_stream.discard(req_id)
            self._append_record(rec)

    def attach_page(self, page: Page) -> None:
        """Listen for WebSocket connections on a page."""

        def _on_ws(ws: object) -> None:
            ws_url = getattr(ws, "url", "") or ""
            ws_host = (urlparse(ws_url).hostname or "").lower()
            if ws_host:
                self._record_host(ws_host, status="websocket")

        page.on("websocket", _on_ws)

    def save(self) -> None:
        """Write all records as JSONL."""
        self._out_path.parent.mkdir(parents=True, exist_ok=True)
        with self._out_path.open("w", encoding="utf-8") as f:
            for rec in self.records:
                f.write(json.dumps(rec.model_dump()) + "\n")

    def save_hosts(self) -> None:
        """Write observed third-party/proxy/WebSocket hosts as JSONL."""
        if not self.hosts_path:
            return
        self.hosts_path.parent.mkdir(parents=True, exist_ok=True)
        with self.hosts_path.open("w", encoding="utf-8") as f:
            for obs in self.host_observations:
                f.write(json.dumps(obs.model_dump()) + "\n")

    def summary(self) -> str:
        """Human-readable table: per step, vendor -> event names and counts."""
        by_step: dict[str, dict[str, list[str]]] = {}
        for r in self.records:
            label = f"{r.vendor}[1P]" if r.is_first_party_proxy else r.vendor
            by_step.setdefault(r.step, {}).setdefault(label, []).extend(
                r.event_names or ["(request)"]
            )
        lines = []
        for step, vendors in by_step.items():
            lines.append(f"\n== {step} ==")
            for vendor, names in sorted(vendors.items()):
                counts: dict[str, int] = {}
                for n in names:
                    counts[n] = counts.get(n, 0) + 1
                pretty = ", ".join(f"{n} x{c}" if c > 1 else n for n, c in counts.items())
                lines.append(f"  {vendor:<18} {pretty}")
        return "\n".join(lines)
