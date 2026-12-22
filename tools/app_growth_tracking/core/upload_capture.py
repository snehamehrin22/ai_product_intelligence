"""Upload redacted local Android/iOS/webapp capture JSONL files to the Railway API."""
import argparse
import json
import os
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DEFAULT_API_URL = "https://app-growth-tracking-production.up.railway.app"
_ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(env_path: Path) -> Dict[str, str]:
    values: Dict[str, str] = {}
    if not env_path.is_file():
        return values
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        values[key.strip()] = val.strip().strip('"').strip("'")
    return values


def _resolve_config(
    api_url: Optional[str] = None,
    api_key: Optional[str] = None,
    env_file: Optional[Path] = None,
) -> tuple[str, str]:
    dotenv = _load_dotenv(env_file or (_ROOT / ".env"))
    url = (
        api_url
        or os.environ.get("APP_GROWTH_API_URL")
        or dotenv.get("APP_GROWTH_API_URL")
        or DEFAULT_API_URL
    ).strip().rstrip("/")
    key = (
        api_key
        or os.environ.get("APP_GROWTH_API_KEY")
        or os.environ.get("SERVICE_API_KEY")
        or dotenv.get("APP_GROWTH_API_KEY")
        or dotenv.get("SERVICE_API_KEY")
        or ""
    ).strip()
    return url, key


def build_ingest_payload(
    app_slug: str,
    surface: str,
    events_path: Path,
    hosts_path: Optional[Path] = None,
    *,
    app_name: Optional[str] = None,
    app_version: Optional[str] = None,
    auth_state: str = "logged_out",
) -> Dict[str, Any]:
    """Read local JSONL capture files and return a `/v1/ingest/capture` request body."""
    if surface not in ("web", "webapp", "android", "ios"):
        raise ValueError("surface must be one of: web, webapp, android, ios")
    if auth_state not in ("logged_out", "logged_in", "mixed"):
        raise ValueError("auth_state must be one of: logged_out, logged_in, mixed")

    events_jsonl = Path(events_path).read_text(encoding="utf-8")
    if not events_jsonl.strip():
        raise ValueError(f"Events file is empty: {events_path}")

    payload: Dict[str, Any] = {
        "app_slug": app_slug,
        "app_name": app_name or app_slug,
        "surface": surface,
        "events_jsonl": events_jsonl,
        "auth_state": auth_state,
    }
    if hosts_path and Path(hosts_path).is_file():
        hosts_text = Path(hosts_path).read_text(encoding="utf-8")
        if hosts_text.strip():
            payload["hosts_jsonl"] = hosts_text
    if app_version:
        payload["app_version"] = app_version
    return payload


def upload_capture(
    app_slug: str,
    surface: str,
    events_path: Path,
    hosts_path: Optional[Path] = None,
    *,
    app_name: Optional[str] = None,
    app_version: Optional[str] = None,
    auth_state: str = "logged_out",
    api_url: Optional[str] = None,
    api_key: Optional[str] = None,
    timeout_s: int = 30,
) -> Dict[str, Any]:
    """POST redacted capture JSONL to `{api_url}/v1/ingest/capture`."""
    base_url, token = _resolve_config(api_url=api_url, api_key=api_key)
    if not token:
        raise RuntimeError(
            "Missing API key: set APP_GROWTH_API_KEY (or SERVICE_API_KEY) in env or tools/app_growth_tracking/.env"
        )
    payload = build_ingest_payload(
        app_slug=app_slug,
        surface=surface,
        events_path=events_path,
        hosts_path=hosts_path,
        app_name=app_name,
        app_version=app_version,
        auth_state=auth_state,
    )
    body = json.dumps(payload).encode("utf-8")
    req = Request(
        f"{base_url}/v1/ingest/capture",
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        },
    )
    try:
        with urlopen(req, timeout=timeout_s) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Upload failed ({exc.code}): {detail}") from exc
    except URLError as exc:
        raise RuntimeError(f"Upload failed: {exc.reason}") from exc


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", required=True, help="App slug, e.g. 'oura'")
    parser.add_argument("--name", help="Optional display name")
    parser.add_argument("--surface", required=True, choices=["web", "webapp", "android", "ios"])
    parser.add_argument("--events", required=True, type=Path, help="Path to events .jsonl")
    parser.add_argument("--hosts", type=Path, help="Optional path to .hosts.jsonl")
    parser.add_argument("--app-version", help="Optional app version string")
    parser.add_argument(
        "--auth-state",
        default="logged_out",
        choices=["logged_out", "logged_in", "mixed"],
    )
    parser.add_argument("--api-url", help=f"Override API base URL (default: {DEFAULT_API_URL})")
    args = parser.parse_args()

    res = upload_capture(
        app_slug=args.app,
        surface=args.surface,
        events_path=args.events,
        hosts_path=args.hosts,
        app_name=args.name,
        app_version=args.app_version,
        auth_state=args.auth_state,
        api_url=args.api_url,
    )
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
