"""Tests for PII/token/biometric redaction without false positives on session metadata."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.redaction import scrub_dict, scrub_text, scrub_url  # noqa: E402

SAMPLE_JWT = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"


def test_scrub_url_preserves_analytics_and_redacts_secrets():
    url = (
        "https://analytics.google.com/g/collect?v=2&tid=G-TEST&en=view_item"
        f"&email=alice@example.com&access_token=secret123&ep.note=Bearer+{SAMPLE_JWT}"
    )
    cleaned = scrub_url(url)
    assert "tid=G-TEST" in cleaned
    assert "en=view_item" in cleaned
    assert "alice@example.com" not in cleaned
    assert "secret123" not in cleaned
    assert SAMPLE_JWT not in cleaned


def test_scrub_dict_keeps_session_event_metadata_and_redacts_pii():
    payload = {
        "session_end#0.isHipaa": False,
        "Home#4.sessionIndex": 3,
        "Home#4.homeScreenMode": "overnight",
        "session_id": "secret-session-id",
        "user": {
            "email": "bob@oura.example",
            "auth_token": "tok_abc",
            "hrv": 62,
            "sleep_score": 88,
            "readiness": 91,
        },
    }
    cleaned = scrub_dict(payload)
    assert cleaned["session_end#0.isHipaa"] is False
    assert cleaned["Home#4.sessionIndex"] == 3
    assert cleaned["Home#4.homeScreenMode"] == "overnight"
    assert cleaned["session_id"] == "[REDACTED]"
    assert cleaned["user"]["email"] == "[REDACTED]"
    assert cleaned["user"]["auth_token"] == "[REDACTED]"
    assert cleaned["user"]["hrv"] == "[REDACTED]"
    assert cleaned["user"]["sleep_score"] == "[REDACTED]"
    assert cleaned["user"]["readiness"] == "[REDACTED]"


def test_scrub_text_replaces_emails_and_jwts():
    cleaned = scrub_text(f'email=dan@example.com auth="Bearer {SAMPLE_JWT}" ok=true')
    assert "dan@example.com" not in cleaned
    assert SAMPLE_JWT not in cleaned
    assert "[REDACTED_EMAIL]" in cleaned
    assert "[REDACTED_TOKEN]" in cleaned
