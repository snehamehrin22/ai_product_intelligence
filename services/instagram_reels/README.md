# Instagram Reels Service

On-demand service to ingest a single Instagram reel or a creator's **top outlier** reels:
1. Scrapes metadata & media URLs via Apify (ranking creator reels by `views / creator_median_views`).
2. Downloads the `.mp4` to Dropbox under `Instagram Reference/Reels/<handle>/<YYYY-MM-DD>_<shortcode>.mp4` (`local` Mac folder or `api` cloud upload).
3. Transcribes the spoken script via OpenAI Whisper (automatically extracting compressed `.mp3` audio with `ffmpeg` when needed).
4. Upserts the creator, script, timestamped segments, metrics, and Dropbox path into Supabase (`ig_creators`, `ig_reels`, `ig_ingest_jobs`).

Invokable from **CLI**, **Claude Code / Antigravity (MCP)**, or **HTTP / Muse (FastAPI + Streamable HTTP `/mcp`)**.

---

## 1. Infisical Secrets Setup

Add these secrets to Infisical (linked at repo root `.infisical.yaml`):

**Required now (local + Supabase):**
- `APIFY_API_KEY`
- `OPENAI_API_KEY`
- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- `SERVICE_API_KEY` *(optional locally; required when exposed via HTTP/cloud — e.g. `openssl rand -hex 32`)*

**Required later for cloud deployment (`DROPBOX_MODE=api`):**
- `DROPBOX_APP_KEY`
- `DROPBOX_APP_SECRET`
- `DROPBOX_REFRESH_TOKEN`

**Optional for Notion sync (`ig-reels notion` / `sync_notion_references`):**
- `NOTION_API_KEY` *(Notion internal integration token with read access to your `Instagram Reference` database; never writes back to Notion)*
- `NOTION_REFERENCE_DATABASE_ID` *(defaults to `ce3543c8-bf3e-4c49-9c13-ec3d336edb41`)*

---

## 2. One-Time Supabase Setup

Run [`supabase/migrations/001_instagram_reels.sql`](./supabase/migrations/001_instagram_reels.sql) and [`supabase/migrations/002_notion_sync_job_type.sql`](./supabase/migrations/002_notion_sync_job_type.sql) in your Supabase project's **SQL Editor**. All table names are prefixed with `ig_` (`ig_creators`, `ig_reels`, `ig_ingest_jobs`).

---

## 3. Local Install & Test

```bash
cd services/instagram_reels
/usr/local/bin/python3.13 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

---

## 4. Usage

### CLI
```bash
# Ingest a single reel
infisical run -- ig-reels reel "https://www.instagram.com/reel/<shortcode>/"

# Ingest top 5 outlier reels from a creator (scans latest 20 reels)
infisical run -- ig-reels creator "@somecreator" --top 5 --scan-limit 20

# Search stored scripts
infisical run -- ig-reels search --q "hook" --min-outlier 2.0

# Read-only sync from Notion "Instagram Reference" (reels, creators, or both)
infisical run -- ig-reels notion --mode reels --category "Business Audit Styles" --limit 10
infisical run -- ig-reels notion --mode both --limit 5 --top 3

# Start HTTP API + remote /mcp server locally
infisical run -- ig-reels serve --port 8080
```

### Claude Code / Antigravity MCP (stdio)
Add to your MCP config (`~/.claude.json` or project `.mcp.json`):
```json
{
  "mcpServers": {
    "instagram-reels": {
      "command": "infisical",
      "args": [
        "run", "--silent", "--",
        "/Users/snehamehrin/Desktop/ai_product_intelligence/services/instagram_reels/.venv/bin/ig-reels",
        "mcp"
      ]
    }
  }
}
```

### HTTP API (for Muse / Webhooks)
- `GET /health`
- `POST /v1/reels/ingest` — `{"url": "...", "force": false}`
- `POST /v1/creators/ingest` — `{"handle": "...", "top_n": 5, "scan_limit": 20, "force": false}` (returns `202` with `job_id` by default; pass `?sync=true` to wait)
- `POST /v1/notion/sync` — `{"mode": "reels", "category": "Business Audit Styles", "limit": 10}` (returns `202` with `job_id` by default; pass `?sync=true` to wait)
- `GET /v1/jobs/{job_id}` — poll job status
- `GET /v1/reels?handle=&q=&min_outlier_ratio=&limit=20` — search saved scripts
- `POST /mcp` — Streamable HTTP MCP endpoint (`ingest_reel`, `ingest_creator`, `search_reels`, `get_job_status`, `sync_notion_references`)

All `/v1/*` and `/mcp` routes check `Authorization: Bearer <SERVICE_API_KEY>` when `SERVICE_API_KEY` is set.

---

## 5. Cloud Deployment (Railway or Cloud Run)

Build from [`Dockerfile`](./Dockerfile) (includes `ffmpeg`) with `DROPBOX_MODE=api` and Infisical env vars synced.
