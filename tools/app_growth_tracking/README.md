# app_growth_tracking

End-to-end growth & analytics audit toolkit separated by surface:

- **`core/`** — Shared Pydantic schemas, vendor/SDK classifier, PII/token/biometric redaction, first-party proxy detector, flag/offering parser, Playwright `Recorder`, mitmproxy addon, `show_events.py`, and Supabase `app_growth` repository.
- **`web/`** — Public marketing & checkout funnels (headless Playwright).
- **`webapp/`** — Logged-in SPA dashboards (headed persistent Playwright profile).
- **`android/`** — Sandboxed Android 13 (API 33) emulator capture (isolated from personal phone).
- **`ios/`** — iPhone `mitmproxy` capture + zero-proxy Apple App Privacy Report importer.
- **`mobbin/`** — Mobbin screen-flow alignment, step checklist generator, and Markdown matrix renderer.
- **`supabase/`** — Dedicated Postgres `app_growth` schema (RLS enabled, `service_role` only) + 106 Growth.Design UX psychology principles & `ag_*` RPCs.
- **`server/`** — FastAPI + Streamable HTTP `/mcp` service (Railway-ready Docker image with Playwright) so Claude.ai, Claude Code, and Antigravity can audit websites, search UX psychology, save Mobbin links, and ingest mobile captures remotely.
- **`skills/app-growth-audit/`** — Unified `"audit <app>"` workflow tying Web + Webapp + Android/iOS + Mobbin MCP + UX Psychology + Supabase together.
- **`findings/`** — Per-app teardowns (`ouraring.md`).
- **`tests/`** — Fast offline unit tests (`pytest`).

## Quickstart

Run from `tools/app_growth_tracking/` (using `.venv/bin/python3` or `../analytics_funnel_capture/.venv/bin/python3`):

```bash
# 1. Public web funnel
python web/fingerprint_stack.py https://ouraring.com --path /membership
python web/inspect_page.py https://ouraring.com --step dismiss
python web/capture_funnel.py https://ouraring.com --step dismiss --step "click:Accept Necessary" --step scroll

# 2. Logged-in webapp / SPA
python webapp/capture_webapp.py https://cloud.ouraring.com --profile oura_web

# 3. Android 13 emulator (isolated from personal phone)
android/proxy.sh oura
android/mark.sh "onboarding_01_welcome"

# 4. iOS device (or zero-proxy App Privacy Report)
ios/proxy.sh oura --ignore api.ouraring.com
ios/mark.sh "paywall_annual"
python ios/import_privacy_report.py ~/Downloads/App_Privacy_Report_*.ndjson --app oura

# 5. Inspect any capture JSONL
python core/show_events.py data/<run>.jsonl --hosts

# 6. Align Mobbin screens to captured events
python mobbin/align.py --screens data/<app>_mobbin.json --events data/<run>.jsonl --surface ios
```

## Guardrails
- Never click "Accept all" on cookie banners; never fill forms, enter emails/passwords/cards, or bypass CAPTCHAs/certificate pinning.
- PII, tokens, JWTs, and biometric fields are scrubbed automatically before writing JSONL or loading into Supabase.
- `data/` is gitignored; never commit raw captures, cookies, or browser profiles.
