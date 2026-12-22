"""Pure PII, token, and sensitive-health-field redaction helpers.

Logged-in webapps and personal mobile apps (e.g. Oura) send emails, session
tokens, JWTs, and biometric fields alongside analytics events. These helpers
strip sensitive values while preserving event names, schemas, and structure.
"""
import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

# Avoid matching bare "session" in keys like "session_start#0.isHipaa" or "sessionIndex".
SENSITIVE_KEY_RE = re.compile(
    r"(?i)(email|phone|mobile|password|passwd|pwd|token|auth|authorization|cookie|"
    r"secret|api_?key|jwt|session_?id|session_?token|session_?key|^session$|"
    r"ssn|dob|birth|address|street|zip|postal|first_?name|last_?name|full_?name|"
    r"credit_?card|card_?number|cvv|ip_?addr|^ip$|latitude|longitude|^lat$|^lon$|"
    r"hrv|heart_?rate|sleep_?score|readiness|biometric)"
)

SENSITIVE_QUERY_KEYS = frozenset(
    {
        "token",
        "access_token",
        "id_token",
        "auth",
        "jwt",
        "session",
        "session_id",
        "sid",
        "email",
        "phone",
        "password",
        "code",
        "api_key",
        "apikey",
        "key",
        "secret",
        "sig",
        "signature",
        "cookie",
    }
)

_EMAIL_EXACT_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_EMAIL_INLINE_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_JWT_EXACT_RE = re.compile(r"^(?:Bearer\s+)?eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]*)?$")
_JWT_INLINE_RE = re.compile(r"(?:Bearer\s+)?eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]*)?")


def _is_sensitive_key(key: str) -> bool:
    """Return True if a dict key or dotted suffix looks sensitive."""
    tail = key.rsplit(".", 1)[-1]
    if SENSITIVE_KEY_RE.search(tail):
        return True
    return False


def _scrub_scalar(value: Any) -> Any:
    if isinstance(value, str):
        if _EMAIL_EXACT_RE.match(value):
            return "[REDACTED_EMAIL]"
        if _JWT_EXACT_RE.match(value):
            return "[REDACTED_TOKEN]"
        return scrub_text(value)
    return value


def scrub_text(text: str) -> str:
    """Replace inline email addresses and JWT/Bearer tokens in a text string."""
    if not text:
        return text
    cleaned = _JWT_INLINE_RE.sub("[REDACTED_TOKEN]", text)
    cleaned = _EMAIL_INLINE_RE.sub("[REDACTED_EMAIL]", cleaned)
    return cleaned


def scrub_url(url: str) -> str:
    """Redact sensitive query parameter values, emails, and JWTs in a URL."""
    if not url:
        return url
    parsed = urlparse(url)
    if not parsed.query:
        return urlunparse(parsed._replace(path=scrub_text(parsed.path)))
    pairs = []
    for k, v in parse_qsl(parsed.query, keep_blank_values=True):
        kl = k.lower()
        tail = kl.rsplit(".", 1)[-1]
        if kl in SENSITIVE_QUERY_KEYS or tail in SENSITIVE_QUERY_KEYS or _is_sensitive_key(k):
            pairs.append((k, "REDACTED"))
        else:
            pairs.append((k, _scrub_scalar(v)))
    return urlunparse(parsed._replace(path=scrub_text(parsed.path), query=urlencode(pairs)))


def scrub_dict(obj: Any, max_depth: int = 6) -> Any:
    """Recursively return a redacted copy of a dict/list/scalar structure."""
    if max_depth <= 0:
        return "[TRUNCATED]"
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            ks = str(k)
            if _is_sensitive_key(ks):
                out[ks] = "[REDACTED]"
            else:
                out[ks] = scrub_dict(v, max_depth=max_depth - 1)
        return out
    if isinstance(obj, list):
        return [scrub_dict(item, max_depth=max_depth - 1) for item in obj]
    return _scrub_scalar(obj)
