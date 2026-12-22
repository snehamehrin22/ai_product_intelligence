"""Tests for core vendor rules, stack labels, 1P proxies, flag parsing, and timestamps."""
import base64
import json
import sys
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.stack import is_first_party, label_host, may_read_form_fields  # noqa: E402
from core.vendors import (  # noqa: E402
    classify,
    detect_first_party_analytics,
    extract_event_ts,
    is_flag_endpoint,
    parse,
    parse_flag_response,
)


def test_vendors_and_oura_discovered_hosts():
    assert classify("https://prodregistryv2.org/v1/rgstr") == "statsig"
    assert classify("https://featureassets.org/v1/initialize") == "statsig"
    assert classify("https://cdn.noibu.com/collect.js") == "noibu"
    assert classify("https://api.decagon.ai/v1/chat") == "decagon"
    assert classify("https://api.superwall.me/api/v1/assignments") == "superwall"
    assert classify("https://api.adapty.io/api/v1/sdk/analytics") == "adapty"
    assert classify("https://hosted.rudderlabs.com/v1/track") == "rudderstack"
    assert classify("https://events.example.com/com.snowplowanalytics.snowplow/tp2") == "snowplow"
    assert classify("https://rum.browser-intake-datadoghq.com/api/v2/rum") == "datadog_rum"
    assert classify("https://r.lr-in-prod.com/i") == "logrocket"
    assert classify("https://graph.facebook.com/v19.0/123/activities") == "facebook_app"
    assert classify("https://api.segment.io/v1/b") == "segment"
    assert classify("https://sdk.iad-02.braze.com/api/v3/data") == "braze"
    assert classify("https://firebaseremoteconfig.googleapis.com/v1/fetch") == "firebase"
    assert classify("https://ouraring.com/membership") is None


def test_stack_labels_and_helpers():
    assert label_host("prodregistryv2.org") == ("Statsig", "experimentation")
    assert label_host("cdn.noibu.com") == ("Noibu", "session replay")
    assert label_host("api.decagon.ai") == ("Decagon", "ai support")
    assert label_host("js.klarna.com") == ("Klarna", "payments/bnpl")
    assert label_host("cdn1.affirm.com") == ("Affirm", "payments/bnpl")
    assert label_host("ourahealth.imgix.net") == ("Imgix", "cdn")
    assert is_first_party("cloud.ouraring.com", "ouraring.com")
    assert not is_first_party("evilouraring.com", "ouraring.com")
    assert may_read_form_fields('document.querySelector("[type=email]").addEventListener("click", send)')


def test_braze_amplitude_mixpanel_and_ga4_parsing():
    braze_body = json.dumps(
        {"events": [{"name": "ce", "data": {"n": "paywall_viewed", "p": {"plan": "annual", "email": "x@y.com"}}}]}
    )
    names, props = parse("braze", "https://sdk.iad-02.braze.com/api/v3/data", braze_body)
    assert names == ["paywall_viewed"]
    assert props["paywall_viewed#0.plan"] == "annual"
    assert props["paywall_viewed#0.email"] == "[REDACTED]"

    amp_body = urlencode({"e": json.dumps([{"event_type": "ring_paired", "event_properties": {"gen": 5, "hrv": 60}}])})
    names, props = parse("amplitude", "https://api2.amplitude.com/httpapi", amp_body)
    assert names == ["ring_paired"]
    assert props["ring_paired#0.gen"] == 5
    assert props["ring_paired#0.hrv"] == "[REDACTED]"

    mp_body = "data=" + base64.b64encode(json.dumps([{"event": "Signup Started"}]).encode()).decode()
    assert parse("mixpanel", "https://api.mixpanel.com/track", mp_body)[0] == ["Signup Started"]

    ga4_url = "https://analytics.google.com/g/collect?v=2&tid=G-TEST&en=scroll"
    names, props = parse("ga4", ga4_url, "en=begin_checkout&epn.value=399")
    assert names == ["scroll", "begin_checkout"]
    assert props["begin_checkout#1.epn.value"] == "399"


def test_first_party_proxy_detection():
    seg = json.dumps({"anonymousId": "a1", "event": "Paywall Shown", "properties": {"tier": "annual"}})
    assert detect_first_party_analytics("https://app.oura.com/t", "POST", seg) == "first_party_segment"
    ph = json.dumps({"api_key": "phc_1", "distinct_id": "u1", "event": "$pageview", "properties": {}})
    assert detect_first_party_analytics("https://app.oura.com/ingest/e/", "POST", ph) == "first_party_posthog"
    assert detect_first_party_analytics("https://metrics.oura.com/g/collect?v=2", "POST", None) == "ga4_proxy"
    assert detect_first_party_analytics("https://app.oura.com/api/profile", "POST", '{"bio":"hi"}') is None


def test_flag_responses_and_event_ts():
    assert is_flag_endpoint("statsig", "https://prodregistryv2.org/v1/rgstr")
    assert is_flag_endpoint("firebase", "https://firebaseremoteconfig.googleapis.com/v1/projects/x")
    statsig_resp = json.dumps({"feature_gates": {"g1": {}}, "dynamic_configs": {"c1": {}}})
    assert parse_flag_response("statsig", "https://prodregistryv2.org/v1/initialize", statsig_resp) == {
        "feature_gates": ["g1"],
        "dynamic_configs": ["c1"],
    }
    assert extract_event_ts(json.dumps({"events": [{"time": 1700000000000}]})) == 1700000000.0


def test_event_logging_batch_and_datadog_rum_parsing():
    batch_body = json.dumps(
        {
            "events": [
                {
                    "event_type": "aibo_card_tapped",
                    "event_data": {"card_kind": "routine", "email": "user@example.com"},
                },
                {
                    "type": "message_sent",
                    "payload": {"model": "sonnet", "surface": "ios"},
                },
            ]
        }
    )
    assert (
        detect_first_party_analytics("https://claude.ai/api/event_logging/v2/batch", "POST", batch_body)
        == "first_party_analytics"
    )
    names, props = parse(
        "first_party_analytics",
        "https://claude.ai/api/event_logging/v2/batch",
        batch_body,
    )
    assert names == ["aibo_card_tapped", "message_sent"]
    assert props["aibo_card_tapped#0.card_kind"] == "routine"
    assert props["aibo_card_tapped#0.email"] == "[REDACTED]"
    assert props["message_sent#1.model"] == "sonnet"

    dd_ndjson = "\n".join(
        [
            json.dumps(
                {
                    "type": "action",
                    "action": {"target": {"name": "claudeai.perf.daily_device_metrics"}},
                    "usr": {
                        "id": "secret-id",
                        "account_uuid": "acct-123",
                        "organization_id": "org-456",
                        "anonymous_id": "anon-789",
                        "subscription_level": "pro",
                        "chat_engine": "hub",
                    },
                    "context": {
                        "app_variant": "aibo",
                        "aibo_enabled_feature_flags": ["flag_a", "flag_b"],
                    },
                }
            ),
            json.dumps({"type": "view", "view": {"name": "HomeView"}}),
            json.dumps({"type": "view", "view": {"name": "Unnamed"}}),
        ]
    )
    dd_names, dd_props = parse(
        "datadog_rum",
        "https://browser-intake-us5-datadoghq.com/api/v2/rum?ddsource=ios",
        dd_ndjson,
    )
    assert dd_names == ["claudeai.perf.daily_device_metrics", "view:HomeView", "view"]
    assert dd_props["claudeai.perf.daily_device_metrics#0.usr.subscription_level"] == "pro"
    assert dd_props["claudeai.perf.daily_device_metrics#0.app_variant"] == "aibo"
    assert dd_props["claudeai.perf.daily_device_metrics#0.aibo_enabled_feature_flags_count"] == 2
    assert "account_uuid" not in str(dd_props)
    assert "organization_id" not in str(dd_props)
    assert "secret-id" not in str(dd_props)
