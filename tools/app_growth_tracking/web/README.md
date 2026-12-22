# Web (Public Marketing & Checkout Funnel)

Run from `tools/app_growth_tracking/`:

```bash
python web/fingerprint_stack.py https://ouraring.com --path /membership --path /sizing
python web/inspect_page.py https://ouraring.com --step dismiss
python web/capture_funnel.py https://ouraring.com \
    --step dismiss --step "click:Accept Necessary" --step scroll --step "goto:https://ouraring.com/membership"
python core/show_events.py data/web_ouraring_com_*.jsonl --hosts
```

Outputs `data/web_<host>_<ts>.jsonl`, `.hosts.jsonl`, and `.storage.json`. Never clicks payment CTAs or "Accept All" cookie buttons.
