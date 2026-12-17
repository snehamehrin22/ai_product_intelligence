# Cloud Video Editor Service (`services/video_editor`)

Cloud-hosted AI video editor invokable from **Muse**, **Claude**, **Antigravity**, or **CLI**. Reads reference reels and raw footage from **Dropbox**, reverses the reference style into a reusable `StyleSpec`, plans jump cuts + captions + cutaway cards, generates missing portrait photography (`gpt-image-2`), renders a **1080×1920 30fps MP4** in the cloud (**Remotion** primary or **FFmpeg+Pillow** zero-Chrome fallback), runs automated Vision QA, and uploads exports back to Dropbox.

---

## 1. Dropbox Folder Convention

```text
Sneha Mehrin/
├── Instagram Reference/Reels/<handle>/<YYYY-MM-DD>_<shortcode>.mp4
└── Video Edits/
    ├── Raw/                         # Drop raw talking-head & B-roll clips here
    ├── References/                  # Optional manually uploaded reference reels
    └── Exports/
        └── <YYYY-MM-DD>_<slug>_<id>/
            ├── final.mp4            # 1080x1920, 30fps, H.264, SDR
            ├── contact_sheet.jpg    # Frame grid for instant visual review
            ├── edit_plan.json       # Full timeline spec (powers fast revisions)
            ├── capcut_draft.zip     # Optional editable CapCut draft (when enabled)
            └── assets/              # Generated cutaway card photos
```

---

## 2. Infisical Secrets & Supabase Setup

1. Run [`supabase/migrations/001_video_editor.sql`](./supabase/migrations/001_video_editor.sql) in your Supabase **SQL Editor** (`ve_styles`, `ve_edit_jobs`).
2. Required secrets in Infisical:
   - `OPENAI_API_KEY`
   - `SUPABASE_URL`
   - `SUPABASE_SERVICE_ROLE_KEY`
   - `SERVICE_API_KEY` *(Bearer token protecting `/v1/*` and `/mcp` in cloud hosting)*
   - For cloud (`DROPBOX_MODE=api`): `DROPBOX_APP_KEY`, `DROPBOX_APP_SECRET`, `DROPBOX_REFRESH_TOKEN`

---

## 3. Local Install & Test

```bash
cd services/video_editor
/usr/local/bin/python3.13 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest -v
```

Optional Remotion local install (for testing Remotion locally on Mac):
```bash
cd services/video_editor/renderer
npm install
npx remotion browser ensure
```

---

## 4. Usage

### CLI
```bash
# List raw clips in Dropbox
infisical run -- video-editor files

# Analyze a reference reel once and cache its style
infisical run -- video-editor analyze "Instagram Reference/Reels/somecreator/2026-11-01_ABC.mp4" --name little-ghosts

# Edit a raw clip in that style (or pass --capcut-draft to also export capcut_draft.zip)
infisical run -- video-editor edit "Video Edits/Raw/on_cloud.mp4" --style little-ghosts --backend ffmpeg

# Revise an existing job without re-transcribing
infisical run -- video-editor revise <job_id> "make captions slightly smaller and drop card 2"

# Start HTTP + Streamable HTTP /mcp server
infisical run -- video-editor serve --port 8080
```

### Remote MCP (Muse / Claude / Antigravity)
Once deployed to Railway or Google Cloud Run, point your client to:
- **URL:** `https://<your-cloud-host>/mcp`
- **Header:** `Authorization: Bearer <SERVICE_API_KEY>`

Exposed MCP tools:
- `list_dropbox_videos(folder)`
- `analyze_reference_style(reference_dropbox_path, name, reference_reel_shortcode?, force?)`
- `list_styles()`
- `create_video_edit(raw_dropbox_paths, instructions, style_id?, style_name?, reference_dropbox_path?, broll_dropbox_paths?, render_backend?, export_capcut_draft?, sync?)`
- `get_edit_status(job_id)`
- `revise_video_edit(job_id, feedback, render_backend?, export_capcut_draft?, sync?)`

### HTTP REST API
- `GET /health`
- `GET /v1/files?folder=Video+Edits/Raw`
- `POST /v1/styles/analyze`
- `GET /v1/styles`
- `POST /v1/edits` *(returns `202` + `job_id` by default; pass `?sync=true` to block)*
- `GET /v1/edits/{job_id}`
- `POST /v1/edits/{job_id}/revise`

---

## 5. Cloud Deployment (Railway or Google Cloud Run)

Build from [`Dockerfile`](./Dockerfile) (bundles Python 3.13, FFmpeg, Node 22, Remotion, and Chromium). Set `DROPBOX_MODE=api`, `RENDER_BACKEND=remotion`, and your Infisical secrets. On Cloud Run, allocate at least **2 vCPU / 4 GB RAM** and a **900s request/job timeout** for headless Chromium rendering.
