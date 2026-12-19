# Script Intelligence

Bottom-up **Learn First** pattern discovery over transcribed Instagram reels in Supabase (`public.ig_reels`).

## Quickstart

```bash
cd services/script_intelligence
/usr/local/bin/python3.13 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## Run with Infisical

```bash
infisical run -- script-intel check
infisical run -- script-intel run-pilot --limit 30
```
