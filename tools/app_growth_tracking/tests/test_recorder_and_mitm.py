"""Tests for Playwright Recorder and mitmproxy AnalyticsLogger (iOS & Android)."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.mitm_logger import AnalyticsLogger  # noqa: E402
from core.recorder import Recorder  # noqa: E402


class _FakeFrame:
    def __init__(self, url: str) -> None:
        self.url = url


class _FakeRequest:
    def __init__(self, url: str, method: str = "POST", post_data: str | None = None, frame_url: str = "") -> None:
        self.url = url
        self.method = method
        self.post_data = post_data
        self.frame = _FakeFrame(frame_url)


class _FakeResponse:
    def __init__(self, request: _FakeRequest, status: int = 200, body: str = "") -> None:
        self.request = request
        self.url = request.url
        self.status = status
        self._body = body

    def text(self) -> str:
        return self._body


class _FakeContext:
    def __init__(self) -> None:
        self.handlers: dict[str, list] = {}

    def on(self, event: str, fn) -> None:
        self.handlers.setdefault(event, []).append(fn)

    def emit(self, event: str, payload) -> None:
        for fn in self.handlers.get(event, []):
            fn(payload)


def test_recorder_captures_1p_proxy_flags_and_hosts(tmp_path):
    ctx = _FakeContext()
    out = tmp_path / "web.jsonl"
    hosts = tmp_path / "web.hosts.jsonl"
    rec = Recorder(
        ctx,
        out,
        detect_first_party=True,
        capture_flags=True,
        redact=True,
        track_unknown_hosts=True,
        site_host="cloud.ouraring.com",
        hosts_path=hosts,
    )
    rec.step = "home_today"

    req = _FakeRequest(
        "https://cloud.ouraring.com/ingest/e/?token=secret123",
        post_data=json.dumps(
            {
                "api_key": "phc_test",
                "distinct_id": "u1",
                "event": "card_opened",
                "properties": {"card": "sleep", "email": "me@oura.example"},
            }
        ),
    )
    ctx.emit("request", req)
    ctx.emit("response", _FakeResponse(req, 200))

    rec.save()
    rec.save_hosts()

    rows = [json.loads(l) for l in out.read_text().splitlines()]
    assert len(rows) == 1
    assert rows[0]["vendor"] == "first_party_posthog"
    assert rows[0]["is_first_party_proxy"] is True
    assert "secret123" not in rows[0]["url"]
    assert rows[0]["params"]["card_opened#0.email"] == "[REDACTED]"


def test_mitm_logger_android_and_tls_failures(tmp_path, capsys):
    from mitmproxy.test import tflow, tutils

    out = tmp_path / "android.jsonl"
    hosts = tmp_path / "android.hosts.jsonl"
    step = tmp_path / "step.txt"
    step.write_text("onboarding_01_welcome")
    logger = AnalyticsLogger(out, step, hosts_path=hosts, redact=True, platform="android-app")

    logger.tls_failed_client(
        SimpleNamespace(
            conn=SimpleNamespace(sni="pinned.example.com"),
            context=SimpleNamespace(server=SimpleNamespace(address=("pinned.example.com", 443))),
        )
    )
    assert "PINNED?" in capsys.readouterr().err

    flow = tflow.tflow(resp=True)
    flow.request = tutils.treq(
        host="api.segment.io",
        port=443,
        scheme=b"https",
        authority=b"",
        path=b"/v1/b",
        method=b"POST",
        content=json.dumps(
            {"batch": [{"event": "Application Opened", "properties": {"isHipaa": False}}]}
        ).encode(),
    )
    logger.response(flow)

    ev_rows = [json.loads(l) for l in out.read_text().splitlines()]
    assert len(ev_rows) == 1
    assert ev_rows[0]["frame_url"] == "android-app"
    assert ev_rows[0]["vendor"] == "segment"
    assert ev_rows[0]["event_names"] == ["Application Opened"]
    assert ev_rows[0]["params"]["Application Opened#0.isHipaa"] is False

    host_rows = [json.loads(l) for l in hosts.read_text().splitlines()]
    assert {r["status"] for r in host_rows} >= {"tls_failed", "ok"}
