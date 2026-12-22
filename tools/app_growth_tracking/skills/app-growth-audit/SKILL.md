---
name: app-growth-audit
description: Run a full cross-platform growth and analytics audit for an app ("audit Oura", "let's audit <app>"): captures web/webapp and Android or iOS telemetry, pulls Mobbin screens/flows via Mobbin MCP, aligns UI tactics to tracked events, and stores everything in the Supabase `app_growth` schema.
---

# App Growth Audit

Triggered when the user says **"let's audit `<app>`"** (e.g., `"let's audit oura"`).

Project root: `/Users/snehamehrin/Desktop/ai_product_intelligence/tools/app_growth_tracking`

## Workflow
1. **Web funnel (`web/`)**:
   - `python web/fingerprint_stack.py <url> --path /pricing --path /membership`
   - `python web/inspect_page.py <url> --step dismiss`
   - `python web/capture_funnel.py <url> --step dismiss --step "click:Accept Necessary" --step ...`
   - Optional logged-in webapp: `python webapp/capture_webapp.py <webapp_url> --profile <app>_web`
2. **Mobile app (`android/` or `ios/`)**:
   - Preferred isolated option: `android/proxy.sh <app>` + `android/mark.sh "<mobbin_screen_slug>"`
   - iPhone option: `ios/proxy.sh <app> [--ignore <pinned-host>]` + `ios/mark.sh "<mobbin_screen_slug>"` (or zero-proxy `ios/import_privacy_report.py`)
3. **Mobbin MCP**:
   - Read Mobbin `best-practices` and `search` skills first.
   - Pull flows (`search_flows`) and key screens (`search_screens` for home, paywall, onboarding). Verify `app_name` matches the target app and inspect preview images before citing.
   - Always cite canonical `mobbin_url` links in findings and store them in `app_growth.mobbin_flows` / `app_growth.mobbin_screens`.
4. **Align screens ↔ events (`mobbin/align.py`)**:
   - `python mobbin/align.py --screens data/<app>_mobbin.json --events data/<run>.jsonl --surface <surface>`
5. **Persist to Supabase (`app_growth` schema)**:
   - Upsert `apps`, `audit_runs`, `detected_tools`, `tracked_events`, `mobbin_flows`, `mobbin_screens`, `screen_event_links`, and `growth_insights` (strictly redacted — never store emails, tokens, raw IDs, or biometric data).
   - Verify with `SELECT * FROM app_growth.v_screen_event_matrix WHERE app_slug = '<app>'`.
6. **Write `findings/<app>.md`**:
   - Include stack table, events by surface, Mobbin screen ↔ event matrix with `mobbin_url` links, growth tactics, facts vs inference, and what was not captured.

## Guardrails
- Never click "Accept All" on cookie banners, fill forms, enter emails/passwords/cards, or bypass CAPTCHAs/certificate pinning.
- Never commit `data/` or `.venv/`.
