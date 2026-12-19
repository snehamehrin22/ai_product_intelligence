# Editing Style Playbook: `business-audits-talking`

> Signature editorial business-audit style: crisp talking-head A-roll alternating with **themed pastel full-screen cutaway cards** (sage green `#B6CE9E` or sky blue `#9AD0F5`), **subject-foreground rotoscoping** (floating photos or venue backgrounds placed *behind* Sneha's head), **angled cream-ribbon script callouts**, **2×2 photo collages**, and tight lowercase bold sans-serif captions (`Montserrat` / clean geometric sans).

## Sources
- `Content Creation/03_References/Reels/Business Audits Talking Reels/2026-11-11 15.36.34.mov` (Vū Cafe — sage green `#B6CE9E` theme)
- `Content Creation/03_References/Reels/Business Audits Talking Reels/2026-11-23 15.29.13.mp4` (Horror Bookstore — sky blue `#9AD0F5` theme)
- `Content Creation/03_References/Reels/Business Audits Talking Reels/2026-11-25 15.55.45.mp4` (Neverland / Peter Pan — sky blue `#9AD0F5` theme)

## Quantitative Spec (Learned Across 65 Shots)
- **Resolution / FPS:** `2160x3840` (4K 9:16, render exports at `1080x1920`) @ `30.0` fps
- **Median Reference Duration:** `89.1s`
- **Pacing:** `12.6` cuts/min | avg shot `4.51s` | median shot `2.93s` (range `0.47s`–`18.4s`)
- **Card Theme Palettes (1 color per business audit):**
  - Pastel Sage Green: `#B6CE9E` (warm cafe / lifestyle audits)
  - Pastel Sky Blue: `#9AD0F5` / `#ACDDFB` (editorial / retail / bookstore audits)
  - Accent Typography: White `#FFFFFF` with dark outline `#111111`, Deep Burgundy/Crimson `#7A121C` / `#8B0000` (script ribbons & emphasis captions), Warm Cream `#F5EFE1` (ribbon labels)
- **Captions:** mode=`phrase` / tight `word_pop`, font=`Montserrat` ExtraBold, size=`48–62px` (on 1080w canvas), white with crisp black outline OR deep burgundy on pastel cards, lowercase, `pop` entrance, positioned lower-third (`y ≈ 0.76`) or centered above/below media on cutaway cards.
- **Cutaway Cards:** Full-screen solid pastel background, typical duration `2.0–2.5s`, sharp rectangular portrait photo (`~60%` width) or 2×2 collage grid centered vertically.
- **Audio & SFX:** Voice normalized around `-14.7 dB` mean (`-14 LUFS`), calm ambient bed at `-24 dB`, moderate SFX density (`pop`, `whoosh`, `shutter`, `paper_flip`, `click`).

## Exact Signature Editorial Devices (Verified from Contact Sheets)
1. **Themed Hook Title Above Head (0–3s):** Short 2-line setup above the speaker's head mixing clean white bold sans + **one styled hero word** (custom display/horror font, serif, or sticker icons/emojis matched to the business niche).
2. **"This is [Business]" Intro Card (~2.0–2.5s):** Solid pastel card + centered storefront/interior portrait photo + `"This is"` white bold outlined sans top-left + overlapping **logo badge** (R1 `Vū`) OR **angled cream ribbon with cursive burgundy script** (R3 `Neverland`) at top-right.
3. **2×2 Photo Collage Card (~2.5s):** Four tightly tiled square/vertical proof photos centered on the pastel card with bold white outlined caption centered *above* the grid (`It literally looks like`).
4. **Subject-Foreground Photo Pop (Rotoscoped Head-in-Front):** Speaker stays cleanly cut out in the foreground while a vertical storefront/venue photo floats centered *behind* her head (R3 #3 Peter Pan).
5. **Subject-Foreground Background Swap:** Speaker cleanly masked in front of a full-frame interior photo of the audited business (R2 #4 bookstore shelves) so talking-head sections feel physically inside the venue.
6. **Picture-in-Card Video Frame + Split Captions:** Tall vertical video/photo clip centered inside the pastel card with captions either stacked down the left margin in burgundy (`obviously / I / went`) or split top/bottom in white (`wine bar` / `shut down`).
7. **On-Screen Prop Graphics:** Small contextual graphic badges (e.g., flip-clock `06:00` held/pinned in frame on R1 #0) and subtle doodles/stickers (spiderwebs, coffee icons, star doodles).

## Visual Format & Pacing Rules
- **Hook (0–10s):** Direct-to-camera talking head with hero hook title above head → immediate `"This is [Venue]"` pastel intro card at ~8–11s.
- **Body cadence:** Alternate talking head, single-photo pastel card, 2×2 collage card, and video-in-card every **2.0–4.5s** (`12–18 cuts/min`).
- **One pastel card color per audit video** — pick the pastel tone that contrasts best with the venue's photography (sage green, sky blue, blush, butter yellow).

## Typography & Captions
- **Primary Sans:** `Montserrat` Bold/ExtraBold (or equivalent tight geometric sans), slight negative tracking, crisp dark drop shadow/outline on raw video.
- **Script / Ribbon Accent:** `Romanesco` / editorial brush script in `#7A121C` inside a slightly tilted (`-6°` to `-10°`) cream ribbon pill (`#F5EFE1`).
- **Caption Behavior:** Short 1–3 word pops; lowercase for conversational feel; never block the speaker's eyes or mouth.

## Pictures / Cutaways / B-Roll Priority
1. **User-supplied real venue photos & clips first** (`Content Creation/04_My Footage/B-Roll/` or per-shoot folder).
2. **Higgsfield fallback for missing stills (`higgsfield-ai/soul/v2/standard`)** and **missing motion B-roll (`kling-video/v2.6/pro/text-to-video`)**, matched to candid 35mm documentary lighting (no glossy AI look).

## Sound Effects & Music
- **Music Bed:** Calm, ambient, non-distracting track at `-24 dB` with gentle fade-in/out.
- **SFX Trigger Rules** (use real `.wav`/`.mp3` samples from `Content Creation/04_My Footage/SFX/` first):
  - `whoosh` — cuts into full-screen pastel cards & B-roll flips
  - `shutter` — `"This is [Venue]"` photo & 2×2 collage reveals
  - `pop` / `click` — hook sticker/prop graphics, ribbon labels, and key caption emphasis
  - `paper_flip` — rapid single-photo card transitions
  - `riser` — opening hook build into the intro card
  - `chime` — closing CTA ("comment below and I might audit it next")

## Do / Don't
- **Do:** Keep one cohesive pastel card background per reel, clean margins around centered vertical photos, and bold hero word styling matched to the business vibe.
- **Do:** Keep cuts tight (`2–3s` median) and remove every breath pause / retake.
- **Don't:** Use generic neon subtitles, random color-cycling cards inside the same reel, or glossy stock/AI visuals that clash with candid phone footage.

## Remotion Components Needed for Human-Editor Parity
- [ ] `IntroBadgeCard.tsx` — solid pastel card + centered photo + `"This is"` sans + overlapping logo circle OR tilted cream script ribbon
- [ ] `CollageGridCard.tsx` — 2×2 proof photo grid on pastel card with caption above
- [ ] `SplitCaptionCard.tsx` — vertical B-roll/photo framed inside pastel card with left-stacked burgundy words or top/bottom white captions
- [ ] `HookHeroTitle.tsx` — 2-line talking-head hook title with niche-themed hero word + floating sticker/icon support
- [ ] `StarDoodle.tsx` — subtle animated doodle accent (star/sparkle/arrow)
- [ ] *(Optional — Python/rembg/MODNet pre-pass)* **Subject-foreground mask layer** so venue photos & background swaps sit *behind* Sneha's head just like R2 #4 and R3 #3
