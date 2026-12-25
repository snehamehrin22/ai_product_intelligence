# Taste Studio

Frame.io-inspired video and image taste annotation web app, FastAPI service, and MCP server connected to **Supabase** (Postgres + `pgvector` + private Storage bucket `taste-studio-media`) and **Dropbox** (`Instagram Reference/`).

## Local Quickstart

```bash
cd services/taste_studio
/usr/local/bin/python3.13 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# Run offline tests ($0 spend)
pytest -v

# Build the React frontend
cd frontend && npm install && npm run build && cd ..

# Run the full app locally (serves API + built UI on http://127.0.0.1:8080)
infisical run -- taste-studio serve --host 127.0.0.1 --port 8080
```

For hot-reload frontend development, run `npm run dev` in `frontend/` (proxies `/v1`, `/mcp`, `/health` to `http://127.0.0.1:8080`).

## Environment Variables (via Infisical)

- `OPENAI_API_KEY` — Whisper transcription, Vision moment breakdown, `text-embedding-3-small` (`1536` dims), Taste Profile synthesis
- `GEMINI_API` (or `GEMINI_API_KEY`) — `gemini-embedding-2` multimodal visual embeddings (`1024` dims)
- `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`
- `SERVICE_API_KEY` — web login passcode + Bearer auth for `/v1/*` and `/mcp`
- `DROPBOX_MODE` (`local` | `api`), `DROPBOX_ROOT_PATH`, `DROPBOX_APP_KEY`, `DROPBOX_APP_SECRET`, `DROPBOX_REFRESH_TOKEN`

## Workflow

1. Browse existing `ig_reels`, Dropbox `Instagram Reference/` folders, or drag-and-drop new uploads.
2. Play -> hit `Space` to pause -> snap In/Out handles, optionally drop an on-frame pin, type or record (`R`) what you like -> **Add Draft** (saved immediately in `localStorage`, zero DB/API spend per pause).
3. Click **`Save Review (N)`** once you finish the video to batch-commit and run one background FFmpeg + Vision + dual-vector indexing pass.
4. Search across moments by text, uploaded reference image, or `Find Similar`, refresh your living **Taste Profile**, and export exact `.mp4` / `.mp3` / `.jpg` + `.json` reference clips back to Dropbox `Instagram Reference/Taste Clips/<aspect>/`.
