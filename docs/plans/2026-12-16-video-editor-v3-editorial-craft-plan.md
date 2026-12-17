# Cloud Video Editor v3 Plan — Editorial Craft & Human-Grade Pacing

**Date:** 2026-12-16  
**Status:** Planned (next iteration after v2 live benchmark)  
**Parent Design:** [2026-12-16-video-editor-service-design.md](./2026-12-16-video-editor-service-design.md)

---

## 1. Diagnosis: Why v2 Looked Mechanical

Reviewing the first two live renders (`944ebbef` v1 FFmpeg, `7b5e6a8c` v2 Remotion) against the `@aevytvdaily` reference (`DfU6RP9BDZD`) identified **6 specific craft gaps** (none of which are solved by feeding more reference videos):

1. **Untimed round-number visual placement:** The planner picked clean round seconds (`0s, 10s, 20s, 30s, 40s, 50s...`) rather than syncing visuals to the exact spoken word (e.g., *"trip to Tokyo"* played over a Stamp Cards graphic; *"3rd coffee free"* appeared 29 seconds early).
2. **Generic white boxes vs. bespoke editorial graphics:** Four static card templates with system fallback fonts feel templated rather than custom editorial storytelling (maps, phone UI mockups, animated stamps, subtle charts).
3. **Ken Burns still images instead of real motion B-roll:** Slowly zooming generated PNGs feels like a slideshow compared to authentic 1.5–3s video clips.
4. **Synthesized sine-wave SFX & chord pads:** Math-synthesized tones sound robotic compared to curated organic SFX (air whooshes, iOS message dings, soft paper/click hits) and real editorial background tracks.
5. **Awkward caption line-breaks & ungraded phone footage:** Fixed 4-word chunking strands orphans (*"stamp cards because / the"*), uses system fallback fonts, and raw footage has no contrast/warmth polish.
6. **Full-screen-only visual fatigue:** Cutting full-screen every 10s breaks eye contact with the speaker instead of alternating floating overlays, split-screens, and sparse full-screen cutaways.

---

## 2. The 5-Layer Human Editor Workflow (v3 Target)

### Layer 1: Story Cut & Rhythm
- **Retake & false-start removal** (built in v2; refine to trim trailing breath tails cleanly).
- **Zero-ramp hook:** Frame 1 opens directly at full energy.
- **Intentional punchline breath:** Tight `0.12s` gaps everywhere else, *except* preserving a `0.25–0.35s` beat right before core thesis turns (e.g., *"...isn't just another discount. [beat] It's to be known."*).

### Layer 2: Base Footage Polish
- **Eye-line reframe:** Center/lock speaker eyes near the upper-third guide (`y ≈ 0.34`) to eliminate dead headroom.
- **Subtle color grade + vignette:** Mild contrast lift, warm skin-tone balance, and soft edge vignette via FFmpeg `eq` + `vignette` / `.cube` LUT so talking head feels studio-lit.
- **Intentional camera motion:** Slow `1.0 → 1.04` push-in on emotional beats; punch-ins reserved for emphasis shifts rather than alternating mechanically on every cut.

### Layer 3: Word-Anchored 4-Layout Visual Storytelling
Replace LLM-guessed timestamps with **`anchor_phrase` resolution**:
- The AI Director outputs `anchor_phrase` (exact spoken snippet) + `duration_s`; a deterministic **`PhraseAnchorResolver`** looks up the exact Whisper word timestamps in the post-cut timeline so every B-roll clip, graphic, and SFX lands on the exact spoken word.
- Alternate across **4 spatial layouts** (keeping the speaker on screen most of the time):
  1. **Floating Over-the-Shoulder Graphic** (transparent alpha Remotion overlay beside/above the speaker — e.g. animated stamp card, `0 Points` badge, iOS notification popup).
  2. **50/50 Split-Screen** (real motion B-roll or UI card on top half, talking head framed cleanly below).
  3. **Real 2–3s Motion B-Roll** (actual video clips matched from **Pexels Video API** and/or indexed Dropbox `Media Library/`).
  4. **Hero Bespoke Remotion Scene** (used sparingly 2–3× per reel for peak storytelling moments, e.g. animated Tokyo flight arc or interactive UI reveal).

### Layer 4: Editorial Typography & Clause Captions
- **Real creator fonts** via `@remotion/google-fonts` (preloaded cleanly before frame 0) + optional custom `.ttf`/`.otf`/`.woff2` files in Dropbox `Video Edits/Fonts/`:
  - *Aevy / Business:* `Space Grotesk` / `Bricolage Grotesque` + `Inter` / `DM Sans` + `JetBrains Mono`
  - *Editorial / Storytelling:* `Instrument Serif` (italic emphasis) + `Plus Jakarta Sans` + `Caveat`
- **Clause-boundary wrapping:** Split captions at punctuation, conjunctions, and natural breath pauses so orphans (*"the"*, *"and"*) never wrap onto a lonely second line.
- **Active-word highlight & mixed-font emphasis:** Highlight the spoken word in real time or render emphasis words in italic serif / accent color inside the title overlay.

### Layer 5: Real Sound Design & Dynamic Music Drops
- **Curated Audio Library** in Dropbox `Video Edits/Audio/`:
  - `Music/` — 5–10 editorial/lo-fi instrumental tracks indexed by mood/BPM.
  - `SFX/` — organic whooshes, iOS dings, camera clicks, pops, subtle risers (with optional ElevenLabs SFX fallback).
- **Dynamic punchline music drop:** Duck music smoothly (`-24dB`) under speech, and **drop music out for 0.8–1.5s right before/on the core punchline** before swelling back in.

---

## 3. Example Storyboard (Reference Benchmark: Loyalty Reel)

| Exact Spoken Anchor | Layout & Visual | Audio Cue |
|---|---|---|
| `"handing out points or stamp cards?"` | Graded talking head + **floating stamp card** popping over shoulder | Soft `pop` |
| `"Starbucks just sent... trip to Tokyo"` | **Real motion B-roll** (Tokyo street / airplane window) + minimal `Starbucks → Tokyo` pill | Organic `whoosh` |
| `"Lululemon built a membership with no points"` | Talking head + **floating `0 Points` minimal badge** | Soft `pop` |
| `"Airlines started them in the 80s"` | **50/50 split-screen**: retro aviation B-roll on top, speaker below | `whoosh` |
| `"lonelier... social circles... expensive to eat out"` | Fast **3×1.5s real motion B-roll montage** (solo walker, empty cafe table, restaurant bill) | Subtle pace hits |
| `"isn't just another discount. It's to be known."` | Hard cut to **speaker slow push-in** + italic serif *"to be **known.**"* | **1s music dropout** |
| `"third coffee for free... text me... know my birthday"` | **3 sequential floating iOS/receipt popups** synced to each phrase | Real iOS `ding` on *"text me"* |
| `"Comment INSIDER and it's yours."` | **Floating checklist preview** beside speaker + highlighted `INSIDER` pill | Warm `chime` |

---

## 4. Phased Engineering Backlog for v3

1. **Phase 3A — Exact Sync, Clause Captions & Base Grade (`planner.py`, `media.py`, `Captions.tsx`)**
   - Add `anchor_phrase` + `PhraseAnchorResolver` matching against post-cut `CaptionWord` timestamps (with fuzzy subsequence fallback).
   - Add FFmpeg talking-head polish filter (`eq` contrast/saturation + subtle vignette + optional upper-third crop bias).
   - Upgrade caption grouper to respect clause/conjunction boundaries and prevent orphan words.
2. **Phase 3B — Real Motion B-Roll (`broll.py`, `assets.py`)**
   - Add `PexelsVideoClient` (stock vertical video search + download) behind a `VideoBrollProvider` Protocol.
   - Add `DropboxMediaIndexer` for `Sneha Mehrin/Media Library/` (one-time GPT-4o Vision tagging stored in Supabase `ve_broll_clips`).
   - Support `layout: "full" | "split_top" | "pip"` in `VideoBrollOverlay` and FFmpeg/Remotion compositors.
3. **Phase 3C — Floating Transparent Remotion Overlays & Fonts (`renderer/`)**
   - Install `@remotion/google-fonts` + load custom `.ttf`/`.otf` fonts from Dropbox `Video Edits/Fonts/`.
   - Render floating over-the-shoulder overlays with **transparent alpha (`vp9` / `prores_ks` `yuva444p10le`)** so FFmpeg composites them directly *over* the talking head without hiding the speaker.
4. **Phase 3D — Real Audio Library & Brand Kit (`audio.py`, `002_video_editor_v3.sql`)**
   - Load real music & SFX files from Dropbox `Video Edits/Audio/{Music,SFX}/` (keep synthetic SFX only as offline fallback).
   - Add `music_drops: List[MusicDrop]` to `EditPlan` for automatic 1s punchline dropouts.
   - Add `ve_brand_kits` Supabase table storing font pairings, palette, LUT/grade preset, music folder, and **"never do this" taste rules**.
