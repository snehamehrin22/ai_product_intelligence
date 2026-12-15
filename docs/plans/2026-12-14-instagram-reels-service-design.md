# Instagram Reels Service & Repo Reorganization Design

**Date:** 2026-12-14  
**Status:** Approved

---

## 1. Repository Reorganization (Option A)

`ai_product_intelligence/` is organized by runtime role:

- `services/` — Reusable invokable services (HTTP API, MCP, CLI) starting with `services/instagram_reels/`.
- `agents/` — Standalone research agents (`cafe-review-intelligence`, `reddit_sentiment_analyzer`, `research_agent`).
- `tools/` — Batch / one-off research tools (`analytics_funnel_capture`, `reel_framework_library`).
- `shared/` — Shared helpers (`agent_utils`, `project_bootstrap`).
- `docs/plans/` — Architecture designs and plans.

Removed (preserved in git history):
- `instagram_hook_analyzer/` (superseded by `reel_framework_library` and `services/instagram_reels`)
- `instagram_video_analyzer/` (closed)
- Stray Finder `"* 2*"` duplicate files across `.claude/`, `agents/research_agent/`, and `reel_framework_library/`
- Stale July OpenClaw Ralph loop files (`prd.json`, `progress.txt`, `AGENTS.md`)

---

## 2. Dropbox Storage Convention

All ingested videos are stored under `Instagram Reference/` alongside existing `Carousel/` and `Grid Visual Identity/`:

```text
Sneha Mehrin/Instagram Reference/
└── Reels/
    └── <handle>/
        └── <YYYY-MM-DD>_<shortcode>.mp4
```

Two pluggable storage backends controlled by `DROPBOX_MODE`:
- **`local`** (`LocalDropboxStorage`): Atomic write into the local synced Dropbox folder (`DROPBOX_LOCAL_ROOT`).
- **`api`** (`DropboxAPIStorage`): Direct upload via Dropbox OAuth refresh token (`DROPBOX_APP_KEY`, `DROPBOX_APP_SECRET`, `DROPBOX_REFRESH_TOKEN`) into `DROPBOX_ROOT_PATH`.

---

## 3. Pipeline Flows

### Single Reel (`ingest_reel(url, force=False)`)
1. Extract `shortcode` from Instagram URL.
2. Check `ig_reels` in Supabase; if `status == 'ingested'` and `force == False`, return immediately (`status='skipped'`, zero spend).
3. Check Apify remaining monthly budget (`>= MIN_APIFY_BUDGET_USD`).
4. Fetch reel metadata via `apify/instagram-scraper` (`directUrls`), strictly reading `videoPlayCount`.
5. Upsert creator row in `ig_creators`.
6. Download `.mp4`, save to Dropbox (`Reels/<handle>/<YYYY-MM-DD>_<shortcode>.mp4`).
7. Transcribe with OpenAI Whisper (`verbose_json`): uses Apify `audioUrl` when under 24 MB, otherwise extracts compressed `.mp3` via `ffmpeg`.
8. Upsert reel + script + metadata into `ig_reels` (`status='ingested'`). Per-reel errors after metadata fetch are recorded as `status='failed'`.

### Creator Top Outliers (`ingest_creator(handle, top_n=5, scan_limit=20, force=False)`)
1. Normalize `@handle` and check Apify monthly budget.
2. Scrape recent `scan_limit` reels (`apify/instagram-reel-scraper`) and follower count (`apify/instagram-profile-scraper`).
3. Score mature reels (`>= 7` days old) by `outlier_ratio = views / creator_median_views` (falling back to sorting by views if a creator has zero mature reels).
4. Upsert `ig_creators` (`followers`, `median_views`, `last_scraped_at`).
5. Select top `top_n` reels, skip already-ingested shortcodes unless `force=True`, and run download -> Dropbox -> Whisper -> Supabase upsert with per-reel fault isolation.

---

## 4. Supabase Schema (`ig_` prefix in existing project)

Migration: `services/instagram_reels/supabase/migrations/001_instagram_reels.sql`

- **`ig_creators`**: `handle` (PK), `followers`, `median_views`, `last_scraped_at`, `created_at`
- **`ig_reels`**: `shortcode` (PK), `creator_handle` (FK), `url`, `posted_at`, `views`, `likes`, `comments`, `duration_seconds`, `outlier_ratio`, `caption`, `script`, `transcript_segments` (`jsonb`), `transcript_language`, `dropbox_path`, `status`, `error_message`, `ingested_at`, plus GIN full-text index on `script || ' ' || caption`.
- **`ig_ingest_jobs`**: `id` (UUID PK), `job_type` (`reel` | `creator`), `target`, `status` (`queued` | `running` | `completed` | `failed`), `result` (`jsonb`), `error`, `created_at`, `completed_at`.

---

## 5. Interfaces & Deployment

All interfaces call the same `ReelIngestionService`:
- **HTTP REST API (`FastAPI` + Bearer auth via `SERVICE_API_KEY`)**:
  - `GET /health`
  - `POST /v1/reels/ingest`
  - `POST /v1/creators/ingest` (async `202` with `job_id` by default, optional `?sync=true`)
  - `GET /v1/jobs/{job_id}`
  - `GET /v1/reels`
  - Streamable HTTP MCP mounted at `/mcp`
- **Local MCP (`stdio`)**: `python -m instagram_reels.mcp_server` exposing `ingest_reel`, `ingest_creator`, `search_reels`, `get_job_status`.
- **CLI (`ig-reels`)**: `reel`, `creator`, `search`, `serve`, `mcp`.
- **Container (`Dockerfile`)**: Python 3.13 + `ffmpeg`, ready for Railway or Google Cloud Run.

---

## 6. Infisical Secrets

Required now (local + Supabase):
- `APIFY_API_KEY`
- `OPENAI_API_KEY`
- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- `SERVICE_API_KEY` (optional locally, required when exposed publicly)

Required later for cloud deployment (`DROPBOX_MODE=api`):
- `DROPBOX_APP_KEY`
- `DROPBOX_APP_SECRET`
- `DROPBOX_REFRESH_TOKEN`
