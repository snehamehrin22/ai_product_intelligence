# Mobbin Integration

Aligns **Mobbin MCP** flows and screens (`search_flows`, `search_screens`) with runtime telemetry from `web/`, `webapp/`, `android/`, and `ios/`.

1. Query Mobbin MCP for the target app (check `app_name` on every result; Android searches use `platform="ios"` because Mobbin tags `ios` / `web`).
2. Generate step slugs matching the flow (`mobbin.align.slugify_screen` / `generate_step_checklist`).
3. Label capture steps using those slugs while walking the app.
4. Run `python mobbin/align.py --screens data/<app>_mobbin.json --events data/<run>.jsonl --surface <surface>`.
5. Persist flows, screens (with canonical `mobbin_url` citations), and `screen_event_links` into Supabase **`app_growth`** schema.
