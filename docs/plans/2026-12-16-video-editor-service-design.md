# Cloud Video Editor Service Design

**Date:** 2026-12-16  
**Status:** Approved

---

## 1. Goal

Provide a **cloud-hosted video editing service** (`services/video_editor/`) that can be triggered from **Muse, Claude, Antigravity, or CLI** via Streamable HTTP MCP (`/mcp`) or HTTP REST (`/v1/*`). Given a reference video (stored in Dropbox or ingested via `services/instagram_reels/`) and raw footage in Dropbox, the service analyzes the reference style, plans jump cuts and overlays, generates any needed cutaway imagery, renders a 1080×1920 vertical MP4 in the cloud, runs automated visual QA, and uploads the finished video + contact sheet + editable timeline JSON back to Dropbox.

---

## 2. Rendering Architecture & Trade-offs

Neither **CapCut** nor **Meta Instagram Edits** offers a consumer cloud rendering API:
- **Instagram Edits** is macOS Apple Silicon / iOS only, with a local-only automation MCP (`127.0.0.1:19501/mcp`).
- **CapCut** has no consumer cloud API (ByteDance's cloud API is enterprise BytePlus). Open-source draft generators write `draft_content.json` for CapCut Desktop, which still requires the desktop client to render MP4s.

To make cloud execution reliable while keeping outputs portable, `services/video_editor/` uses a pluggable **`RenderBackend` Protocol**:

1. **`remotion` (Primary Cloud Renderer)**:
   - FFmpeg pre-assembles the jump-cut base track (`1080x1920`, `30fps`, `yuv420p`, `48kHz` AAC) for deterministic A/V sync.
   - A Node + Remotion project (`renderer/`) composites cutaway cards, title overlays, and top-layer word-pop/phrase captions inside headless Chromium inside Docker on Railway or Google Cloud Run.
2. **`ffmpeg` (Zero-Chrome Fallback & Local Smoke Backend)**:
   - Pure FFmpeg + Pillow backend implementing the same `RenderBackend` Protocol.
   - Renders cutaway cards, title overlays, and top-layer caption cues as Pillow RGBA PNGs composited via FFmpeg `overlay` and concat demuxer streams (no `libass` or Chrome required).
3. **Optional CapCut Draft Sidecar (`export_capcut_draft=True`)**:
   - Generates a portable `capcut_draft.zip` (`draft_content.json`, `draft_meta_info.json`, `assets/`) alongside `final.mp4` in Dropbox so a project can also be opened in CapCut Desktop.

---

## 3. Dropbox Convention

Extends the `DropboxAPIStorage` / `LocalDropboxStorage` pattern from `services/instagram_reels/`:

```text
Sneha Mehrin/
├── Instagram Reference/Reels/<handle>/<YYYY-MM-DD>_<shortcode>.mp4
└── Video Edits/
    ├── Raw/                         # Raw talking-head & B-roll clips
    ├── References/                  # Manually uploaded reference reels
    └── Exports/
        └── <YYYY-MM-DD>_<slug>/
            ├── final.mp4            # 1080x1920, 30fps, H.264, SDR
            ├── contact_sheet.jpg    # Frame grid for instant review in Muse/Claude
            ├── edit_plan.json       # Full timeline spec (powers fast revisions)
            ├── capcut_draft.zip     # Optional editable CapCut draft folder
            └── assets/              # Generated cutaway photos/stickers (if any)
```

---

## 4. 5-Stage Pipeline

1. **Style Analyzer (`analyzer.py`)**:
   - Shot detection via FFmpeg scene score, 4-corner solid-background detection (catches cutaway card devices like `#ACDDFB`), Pillow color quantization, labeled contact sheet, Whisper transcript + audio silence/volume stats, and GPT-4o Vision -> `VideoStyleSpec`.
   - Cached in Supabase `ve_styles` by Dropbox `content_hash`.
2. **Footage Analyzer (`transcribe.py`, `media.py`)**:
   - Probes raw clips (`ffprobe`), extracts 16kHz mono `.mp3`, runs Whisper `verbose_json` with word timestamps, and detects silence gaps.
3. **AI Director (`planner.py`)**:
   - Computes deterministic jump cuts at sentence-gap midpoints with alternating `1.0x` / `1.14x` punch-ins for single-camera talking head.
   - Remaps word timestamps onto the post-cut timeline.
   - Calls LLM to place cutaway cards, title overlays, image prompts, and caption styling into a validated `EditPlan`.
   - Revisions (`revise_plan`) patch `edit_plan.json` from natural-language feedback without re-running Whisper or Style Analysis.
4. **Asset Generator (`assets.py`)**:
   - Parallel `gpt-image-2` portrait generation (`1024x1536`, `quality="medium"`, `"no text, no logos, no watermark"`) or user-supplied B-roll paths.
5. **Render + Visual QA (`renderer_*.py`, `qa.py`)**:
   - Renders `final.mp4` + `contact_sheet.jpg`.
   - Vision QA inspects `contact_sheet.jpg` for text legibility, face overlap, and Instagram Reels safe zones. If any `high`-severity issue is found, runs one automatic `revise_plan` + re-render before uploading to Dropbox.

---

## 5. Supabase Schema (`ve_` prefix)

Migration: `services/video_editor/supabase/migrations/001_video_editor.sql`
- **`ve_styles`**: `id` (UUID PK), `name` (UNIQUE), `reference_dropbox_path`, `reference_reel_shortcode`, `content_hash`, `style_spec` (`jsonb`), `contact_sheet_dropbox_path`, `created_at`, `updated_at`.
- **`ve_edit_jobs`**: `id` (UUID PK), `style_id` (FK), `parent_job_id` (self-FK for revisions), `raw_dropbox_paths` (`jsonb`), `broll_dropbox_paths` (`jsonb`), `instructions`, `render_backend` (`remotion` | `ffmpeg`), `export_capcut_draft`, `status`, `stage_message`, `raw_transcript` (`jsonb`), `edit_plan` (`jsonb`), `qa_report` (`jsonb`), `output_dropbox_path`, `contact_sheet_dropbox_path`, `capcut_draft_dropbox_path`, `error`, `created_at`, `updated_at`, `completed_at`.
- RLS enabled on both tables; privileges granted to `service_role`.

---

## 6. Interfaces & Security

- **Bearer Auth**: All `/v1/*` and `/mcp` routes verify `Authorization: Bearer <SERVICE_API_KEY>` using constant-time comparison when `SERVICE_API_KEY` is configured.
- **HTTP REST**:
  - `GET /health`
  - `GET /v1/files`
  - `POST /v1/styles/analyze` · `GET /v1/styles`
  - `POST /v1/edits` (async `202` by default, `?sync=true` optional) · `GET /v1/edits/{job_id}` · `POST /v1/edits/{job_id}/revise`
- **Streamable HTTP MCP (`/mcp`) & stdio MCP (`video-editor mcp`)**:
  - `list_dropbox_videos`, `analyze_reference_style`, `list_styles`, `create_video_edit`, `get_edit_status`, `revise_video_edit`.
- **CLI (`video-editor`)**: `files`, `analyze`, `styles`, `edit`, `revise`, `status`, `serve`, `mcp`.

---

## 7. Next Iteration (v3 Editorial Craft Plan)

See [2026-12-16-video-editor-v3-editorial-craft-plan.md](./2026-12-16-video-editor-v3-editorial-craft-plan.md) for the planned v3 upgrades (word-anchored `anchor_phrase` timing, Pexels + Dropbox `Media Library` motion B-roll, transparent floating over-the-shoulder Remotion overlays & split-screens, `@remotion/google-fonts` + clause captions, base footage grading, and real Audio Library + punchline music drops).
