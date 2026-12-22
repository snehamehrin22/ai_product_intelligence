"""Tests for Apple iOS App Privacy Report NDJSON parsing."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ios.privacy_report import parse_apple_privacy_report, summarize_privacy_report  # noqa: E402


def test_parse_apple_privacy_report_filters_and_aggregates():
    lines = [
        json.dumps({"type": "networkActivity", "bundleID": "com.ouraring.oura", "domain": "api.segment.io", "hits": 4}),
        json.dumps({"type": "networkActivity", "bundleID": "com.ouraring.oura", "domain": "api.segment.io", "hits": 2}),
        json.dumps({"type": "networkActivity", "bundleID": "com.other.app", "domain": "graph.facebook.com", "hits": 9}),
        "{bad json",
    ]
    obs = parse_apple_privacy_report("\n".join(lines), bundle_filter="oura")
    assert len(obs) == 1
    assert obs[0].host == "api.segment.io"
    assert obs[0].count == 6
    assert obs[0].vendor == "Segment"
    summary = summarize_privacy_report(obs)
    assert "api.segment.io" in summary
    assert "graph.facebook.com" not in summary
