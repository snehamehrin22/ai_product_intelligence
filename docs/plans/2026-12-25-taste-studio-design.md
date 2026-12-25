# Taste Studio Service Design

**Date:** 2026-12-25  
**Status:** Approved

---

## 1. Goal

Build **Taste Studio** (`services/taste_studio/`), a cloud-ready Frame.io-inspired web app, FastAPI service, and MCP server that lets Sneha watch reference videos (from her existing Instagram Reels corpus in Supabase/Dropbox or newly uploaded clips/images), pause at any moment to speak or type what she likes, accumulate instant local drafts across the entire video, commit the full review in **one batch save** at the end, learn her taste over time through dual-vector `pgvector` indexing, and export exact trimmed reference clips (`.mp4`, `.mp3`, `.jpg` + `.json` sidecar) straight back to Dropbox.

---

## 2. UX Architecture (Frame.io + VEED + Grain)

Grounded in Mobbin references from Frame.io v4, VEED, and Grain:

1. **Library View (`Assets` + `Collections` shell)**
   - Slim left icon rail (`Library`, `Search`, `Taste Profile`, `Exports`).
   - Source sidebar: `My Reviewed`, `Instagram Reels` (paginated over the existing 2,738-row `ig_reference_library` view with creator filtering), `Dropbox Folders` (`Carousel/`, `Grid Visual Identity/`, `Uploads/`, `Taste Clips/`).
   - Smart collections by media type (`Videos`, `Images`) and taste aspect (`song`, `edit`, `captions`, `hook`, `pacing`, `framing`, `color`, `transition`, `script`, `vibe`).
   - Drag-and-drop `+ Upload` modal for `.mp4`/`.mov` videos and reference images.

2. **Review Studio (3-pane dark workspace)**
   - **Top bar**: breadcrumb, draft/indexing status badge, `Discard Drafts`, and primary **`Save Review (N)`** button.
   - **Center Stage**: dark canvas sized naturally for `9:16` vertical reels (VEED pattern) as well as `16:9` videos and static images. Supports click-to-drop numbered **on-frame pins** (`pin_x`, `pin_y`), optional `9:16` Instagram safe-zone guides, range scrubber with scene-cut ticks, colored moment spans, and draggable **In / Out** trim handles (`I` / `O`).
   - **Transport**: Play/Pause (`Space`), Loop active range (`L`), playback speed (`0.5x`–`1.5x`), Mute (`M`), frame step (`,` / `.`), gold timecode display, and `Analyze Cuts/Transcript` for non-IG uploads.
   - **Right Inspector (380px, 3 tabs)**:
     - **`Moments`**: chronological saved + draft moments, collapsible `Overall Video Note`, export menu (`MP4`, `MP3`, `JPG`), `Find Similar`, and a pinned bottom composer with auto-stamped timecode range, mic voice-to-text (`R`, Whisper), and aspect chips.
     - **`Transcript`** (Grain pattern): live-synced searchable transcript lines; click to seek/loop or `Capture Line` to pre-fill `[start, end]` into the composer.
     - **`Fields`** (Frame.io pattern): metadata synced from `ig_reels`, `ig_reel_visual_tags`, and `si_reel_dissections`.

3. **Batch Review Draft Workflow**
   - While watching, hitting `Space` to pause snaps the In/Out window (matching the active spoken line or scene cut, otherwise `±2s`), focuses the composer, and lets the user speak or type.
   - Submitting appends the moment immediately to client state mirrored in `localStorage` (`taste_studio_draft_${assetId}`) with **zero DB writes, FFmpeg runs, or embedding calls** per pause.
   - Voice notes transcribe immediately via Whisper so text can be reviewed/edited before saving.
   - Clicking **`Save Review (N)`** commits all added, edited, and deleted moments in one batch (`POST /v1/assets/{id}/review`) and triggers **one background indexing pass** for the entire video.

4. **Hybrid Search, Exports & Taste Profile**
   - Search moments by text query, uploaded reference image, or `Find Similar` from any existing frame, filtered by aspect tags and media type.
   - Single or batch FFmpeg export writes trimmed `.mp4` / `.mp3` / `.jpg` plus a `.json` metadata card directly to Dropbox `Instagram Reference/Taste Clips/<primary_aspect>/`.
   - `Refresh Taste Profile` synthesizes recurring patterns and concrete craft rules from all indexed moments into `ts_taste_profiles`, exposed via web UI, HTTP REST, and `/mcp`.

---

## 3. Storage & Dual-Vector Architecture

| Asset Type | Storage | Reason |
|---|---|---|
| Full videos, uploaded media, exported clips + sidecar JSON | **Dropbox** (`Instagram Reference/`, `DROPBOX_MODE=local\|api`) | Existing source of truth. Local mode streams with `FileResponse` (`206 Partial Content`); cloud mode redirects to cached 3-hour Dropbox temporary links. |
| Keyframes (`.webp`), 3-frame strips (`.jpg`), thumbnails (`.webp`) | **Supabase Storage** (private bucket `taste-studio-media`) | Fast signed-URL delivery next to Postgres metadata without duplicating full videos. |

### Dual `pgvector` HNSW Indexes
1. **`visual_embedding extensions.vector(1024)`** — Gemini `gemini-embedding-2` (key read from `GEMINI_API` / `GEMINI_API_KEY`) encodes raw frame/image pixels and text queries into the same multimodal space for visual/aesthetic similarity search.
2. **`taste_embedding extensions.vector(1536)`** — OpenAI `text-embedding-3-small` encodes `[note + aspects + transcript excerpt + Vision breakdown]` to match the existing `services/script_intelligence/` embedding space.

Hybrid RPC `public.match_taste_moments` blends both cosine similarities (`taste_weight=0.6`, `visual_weight=0.4`) with aspect, media type, and asset filters.

---

## 4. Supabase Schema (`ts_` prefix)

Migration: `services/taste_studio/supabase/migrations/001_taste_studio.sql`
- **`ts_assets`**: media rows linked optionally to `ig_reels(shortcode)`, holding Dropbox path, thumbnail storage path, transcript segments, scene cuts, overall note, review status, and dual embeddings.
- **`ts_moments`**: pause-annotated sections with `[start_seconds, end_seconds]`, optional frame pin `(pin_x, pin_y)`, note/voice transcript, aspect tags, AI visual breakdown, keyframe/strip storage paths, export path, and dual embeddings.
- **`ts_exports`**: audit log of exported `.mp4`/`.mp3`/`.jpg` clips and JSON sidecars in Dropbox.
- **`ts_taste_profiles`**: versioned taste synthesis snapshots (markdown summary + structured rules).
- RLS enabled on all four tables; `service_role` granted full access. Private Storage bucket `taste-studio-media` created with 15 MB limit (`image/webp`, `image/jpeg`, `image/png`).

---

## 5. Runtime, Auth & Deployment

- **Backend**: `services/taste_studio/src/taste_studio/` (FastAPI + Pydantic + Protocol-injected fakes + Streamable HTTP MCP at `/mcp` + CLI `taste-studio`).
- **Frontend**: `services/taste_studio/frontend/` (React + Vite + TypeScript + Tailwind CSS dark UI), built to `frontend/dist/` and served directly by FastAPI.
- **Auth**: Single-user auth backed by `SERVICE_API_KEY` accepting either `Authorization: Bearer <key>` or HMAC-signed HTTP-only `ts_session` cookie (so `<video src="/v1/assets/{id}/stream">` works natively in browsers). Transparent when `SERVICE_API_KEY` is unset locally.
- **Secrets**: Managed via Infisical (`infisical run -- ...`); never commit `.env`.
- **Container**: 2-stage `Dockerfile` (`node:22-slim` frontend build → `python:3.13-slim` + `ffmpeg` runtime) ready for Railway.
