# Webapp (Logged-In SPAs & Dashboards)

Run from `tools/app_growth_tracking/`:

```bash
python webapp/capture_webapp.py https://cloud.ouraring.com --profile oura_web
python core/show_events.py data/webapp_cloud_ouraring_com_*.jsonl --hosts
```

Sign in once inside the isolated Playwright profile under `data/profiles/<name>/`. Route changes and button clicks auto-tag (never reads form input values). Type a Mobbin screen name in the terminal to pin a step, `auto` to resume, or `q` to finish.
