"""Reference video style analyzer (deterministic shots/colors + Vision LLM)."""

import base64
import json
import statistics
from pathlib import Path
from typing import Dict, List, Protocol, Sequence, Tuple

from openai import OpenAI
from pydantic import BaseModel, Field

from . import media
from .schemas import (
    AudioInfo,
    AudioSfxProfile,
    CaptionStyleSpec,
    CutawayCardStyleSpec,
    Pacing,
    Shot,
    ShotAnalysis,
    VideoStyleSpec,
)
from .transcribe import Transcriber


class StyleSynthesisOutput(BaseModel):
    """Structured style synthesis extracted by the Vision LLM from contact sheet + shots."""

    caption_style: CaptionStyleSpec = Field(default_factory=CaptionStyleSpec)
    cutaway_card_style: CutawayCardStyleSpec = Field(default_factory=CutawayCardStyleSpec)
    style_summary: str = ""


class MultiStyleSynthesisOutput(BaseModel):
    """Composite style synthesis distilled across multiple reference videos."""

    caption_style: CaptionStyleSpec = Field(default_factory=CaptionStyleSpec)
    cutaway_card_style: CutawayCardStyleSpec = Field(default_factory=CutawayCardStyleSpec)
    audio_sfx_profile: AudioSfxProfile = Field(default_factory=AudioSfxProfile)
    editorial_devices: List[str] = Field(default_factory=list)
    remotion_component_gaps: List[str] = Field(default_factory=list)
    style_summary: str = ""
    guidelines_markdown: str = ""


class StyleVisionClient(Protocol):
    """Protocol for analyzing shot frames and synthesizing overall reel style."""

    def analyze_shot(self, shot: Shot, frame_times: List[float]) -> ShotAnalysis: ...

    def synthesize_style(
        self,
        contact_sheet_path: Path,
        shots: List[Shot],
        pacing_dict: Dict[str, object],
        audio_info: AudioInfo,
    ) -> StyleSynthesisOutput: ...

    def synthesize_multi_style(
        self,
        per_video_specs: Sequence[VideoStyleSpec],
        contact_sheet_paths: Sequence[Path],
    ) -> MultiStyleSynthesisOutput: ...


def _b64_image(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


class OpenAIStyleVisionClient:
    """GPT-4o Vision implementation of StyleVisionClient."""

    def __init__(self, api_key: str, model: str = "gpt-4o", client: object = None) -> None:
        if client is None and not api_key:
            raise RuntimeError("OPENAI_API_KEY is required for OpenAIStyleVisionClient")
        self._client = client or OpenAI(api_key=api_key)
        self.model = model

    def analyze_shot(self, shot: Shot, frame_times: List[float]) -> ShotAnalysis:
        schema_str = json.dumps(ShotAnalysis.model_json_schema())
        system = (
            "You are a senior short-form video editor reverse-engineering one shot of a reference reel.\n"
            "Look carefully at background colors (especially flat solid cutaway card backgrounds vs talking-head camera shots),\n"
            "text overlays (exact wording, font style, hex color, position, emphasis/shadow/outline, animation), transitions, and effects.\n"
            f"Return valid JSON strictly matching this schema:\n{schema_str}"
        )
        content: List[Dict[str, object]] = [
            {
                "type": "text",
                "text": (
                    f"Shot {shot.index}: {shot.start:.2f}s - {shot.end:.2f}s (dur {shot.duration:.2f}s). "
                    f"Dominant palette: {shot.palette}. Detected solid corner bg: {shot.solid_bg_hex!r}."
                ),
            }
        ]
        for frame_path_str, t in zip(shot.frames, frame_times):
            frame_path = Path(frame_path_str)
            content.append({"type": "text", "text": f"Frame at {t:.2f}s"})
            content.append(
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/jpeg;base64,{_b64_image(frame_path)}",
                        "detail": "high",
                    },
                }
            )
        resp = self._client.chat.completions.create(  # type: ignore[attr-defined]
            model=self.model,
            response_format={"type": "json_object"},
            temperature=0.1,
            max_tokens=2000,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
        )
        raw = json.loads(resp.choices[0].message.content or "{}")
        return ShotAnalysis.model_validate(raw)

    def synthesize_style(
        self,
        contact_sheet_path: Path,
        shots: List[Shot],
        pacing_dict: Dict[str, object],
        audio_info: AudioInfo,
    ) -> StyleSynthesisOutput:
        schema_str = json.dumps(StyleSynthesisOutput.model_json_schema())
        system = (
            "You are a creative director summarizing the repeatable visual & editing system of a reference vertical reel.\n"
            "Inspect the full contact sheet carefully so you do NOT miss recurring devices like solid-color cutaway cards,\n"
            "numbered section titles, doodles, or exact caption styling:\n"
            "- Set `caption_style.emphasis` to `'pill'` when captions sit inside a solid dark/black or colored pill/box behind the text; use `'outline'` only for bare outlined letters with no box.\n"
            "- Estimate `caption_style.font_size_px` accurately on a 1080px-wide canvas (compact pill captions like Aevy TV are 40-48px; large single-word pop captions are 60-76px) and `position_y` (0.80-0.85 for bottom pill, 0.72-0.78 for lower-third).\n"
            f"Return valid JSON strictly matching this schema:\n{schema_str}"
        )
        compact_shots = [
            {
                "index": s.index,
                "duration": s.duration,
                "palette": s.palette,
                "solid_bg_hex": s.solid_bg_hex,
                "analysis": s.analysis.model_dump() if s.analysis else None,
            }
            for s in shots
        ]
        user_content: List[Dict[str, object]] = [
            {
                "type": "text",
                "text": json.dumps(
                    {
                        "pacing": pacing_dict,
                        "transcript_preview": audio_info.transcript[:600],
                        "shots": compact_shots,
                    }
                ),
            },
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:image/jpeg;base64,{_b64_image(contact_sheet_path)}",
                    "detail": "high",
                },
            },
        ]
        resp = self._client.chat.completions.create(  # type: ignore[attr-defined]
            model=self.model,
            response_format={"type": "json_object"},
            temperature=0.1,
            max_tokens=2500,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user_content},
            ],
        )
        raw = json.loads(resp.choices[0].message.content or "{}")
        return StyleSynthesisOutput.model_validate(raw)

    def synthesize_multi_style(
        self,
        per_video_specs: Sequence[VideoStyleSpec],
        contact_sheet_paths: Sequence[Path],
    ) -> MultiStyleSynthesisOutput:
        schema_str = json.dumps(MultiStyleSynthesisOutput.model_json_schema())
        system = (
            "You are a world-class short-form video editor and creative director dissecting a set of reference reels.\n"
            "Your job is to extract a single, ultra-concrete, repeatable editing blueprint so another editor (or Remotion + FFmpeg)\n"
            "can recreate the EXACT feel of these videos on new raw talking-head footage.\n\n"
            "Study every contact sheet and shot breakdown carefully and capture:\n"
            "1. Pacing & rhythm (hook duration, shot lengths, cuts/min, zoom punch-ins, visual reset cadence, J/L-cut feel).\n"
            "2. Exact typography & captions (font style/family match, weight, case, hex colors, outline/pill/shadow, size on 1080px canvas, vertical position, animation).\n"
            "3. Pictures, cutaway cards, screenshots, B-roll, and graphic devices (`editorial_devices`).\n"
            "4. Audio & SFX profile (`audio_sfx_profile`): music bed vibe/level, SFX density, and exact moments triggers should fire (from: whoosh, pop, click, shutter, paper_flip, bass_hit, cash_register, keyboard, riser, chime, notification, rewind).\n"
            "5. `remotion_component_gaps`: compare what you see against our 3 existing Remotion components (`Captions.tsx` word/phrase/pill captions, `CutawayCard.tsx` photo/stat/comparison/notification/checklist cards, `TitleOverlay.tsx` simple hook/section text). List every specific custom visual device from these references that needs a new or upgraded Remotion component to look genuinely human-edited.\n"
            "6. `guidelines_markdown`: crisp, well-structured Markdown playbook (with headings: Visual Format & Pacing, Typography & Captions, Pictures / Cutaways / B-Roll System, Transitions & Motion, Sound Effects & Music, Hook & Retention Rules, Do / Don't) usable directly in Claude Code.\n\n"
            f"Return valid JSON strictly matching this schema:\n{schema_str}"
        )

        summaries = [
            {
                "source": spec.source,
                "duration_s": spec.duration_s,
                "resolution": spec.resolution,
                "fps": spec.fps,
                "pacing": spec.pacing.model_dump(),
                "palette": spec.palette,
                "caption_style": spec.caption_style.model_dump(),
                "cutaway_card_style": spec.cutaway_card_style.model_dump(),
                "style_summary": spec.style_summary,
                "transcript_preview": spec.audio.transcript[:900],
                "mean_volume_db": spec.audio.mean_volume_db,
                "shots": [
                    {
                        "index": s.index,
                        "start": s.start,
                        "end": s.end,
                        "duration": s.duration,
                        "palette": s.palette,
                        "solid_bg_hex": s.solid_bg_hex,
                        "analysis": s.analysis.model_dump() if s.analysis else None,
                    }
                    for s in spec.shots
                ],
            }
            for spec in per_video_specs
        ]
        user_content: List[Dict[str, object]] = [
            {"type": "text", "text": json.dumps({"references": summaries})}
        ]
        for idx, sheet in enumerate(contact_sheet_paths, start=1):
            if sheet.exists():
                user_content.append(
                    {"type": "text", "text": f"Reference #{idx} contact sheet ({per_video_specs[idx - 1].source})"}
                )
                user_content.append(
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/jpeg;base64,{_b64_image(sheet)}",
                            "detail": "high",
                        },
                    }
                )

        resp = self._client.chat.completions.create(  # type: ignore[attr-defined]
            model=self.model,
            response_format={"type": "json_object"},
            temperature=0.1,
            max_tokens=4000,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user_content},
            ],
        )
        raw = json.loads(resp.choices[0].message.content or "{}")
        return MultiStyleSynthesisOutput.model_validate(raw)


class StyleAnalyzer:
    """Reverse-engineer a reference video into a `VideoStyleSpec` + contact sheet."""

    MAX_ANALYZED_SHOTS = 18

    def __init__(self, vision_client: StyleVisionClient, transcriber: Transcriber) -> None:
        self.vision = vision_client
        self.transcriber = transcriber

    def analyze(self, video_path: Path, source_label: str, work_dir: Path) -> Tuple[VideoStyleSpec, Path]:
        work_dir.mkdir(parents=True, exist_ok=True)
        info = media.probe_video(video_path)
        duration = float(info["duration"])
        cuts = media.detect_cuts(video_path)
        raw_shots = media.build_shots(cuts, duration)
        pacing = media.summarize_pacing(raw_shots, duration)
        audio_info = self.transcriber.transcribe(video_path, work_dir)

        # Sample evenly if a montage has many shots to keep latency & cost bounded
        if len(raw_shots) > self.MAX_ANALYZED_SHOTS:
            step = len(raw_shots) / self.MAX_ANALYZED_SHOTS
            selected_indices = [int(i * step) for i in range(self.MAX_ANALYZED_SHOTS)]
        else:
            selected_indices = list(range(len(raw_shots)))

        shots: List[Shot] = []
        sheet_items: List[Tuple[Path, str]] = []

        for shot_idx in selected_indices:
            start, end = raw_shots[shot_idx]
            dur = round(end - start, 3)
            # Sample up to 3 timestamps inside the shot (avoid exact boundary frames)
            if dur < 1.0:
                sample_times = [round((start + end) / 2.0, 3)]
            else:
                sample_times = [
                    round(start + dur * 0.15, 3),
                    round(start + dur * 0.5, 3),
                    round(start + dur * 0.85, 3),
                ]
            frame_paths: List[Path] = []
            for f_idx, t in enumerate(sample_times):
                out_f = work_dir / "ref_frames" / f"shot_{shot_idx:02d}_{f_idx}.jpg"
                media.extract_frame(video_path, t, out_f)
                frame_paths.append(out_f)

            mid_frame = frame_paths[len(frame_paths) // 2]
            pal = media.dominant_palette(mid_frame, k=4)
            solid_bg = media.detect_solid_background(mid_frame)
            shot = Shot(
                index=shot_idx,
                start=round(start, 3),
                end=round(end, 3),
                duration=dur,
                palette=pal,
                solid_bg_hex=solid_bg,
                frames=[str(p) for p in frame_paths],
            )
            shot.analysis = self.vision.analyze_shot(shot, sample_times)
            shots.append(shot)
            sheet_items.append((mid_frame, f"#{shot_idx} {start:.1f}-{end:.1f}s"))

        contact_sheet = media.build_contact_sheet(sheet_items, work_dir / "reference_contact_sheet.jpg")
        synthesis = self.vision.synthesize_style(
            contact_sheet_path=contact_sheet,
            shots=shots,
            pacing_dict=pacing.model_dump(),
            audio_info=audio_info,
        )

        # Backfill cutaway card style if corner detection saw solid frames missed by summary
        if not synthesis.cutaway_card_style.uses_cutaway_cards:
            solid_shots = [s for s in shots if s.solid_bg_hex]
            if solid_shots:
                synthesis.cutaway_card_style.uses_cutaway_cards = True
                synthesis.cutaway_card_style.background_hex = solid_shots[0].solid_bg_hex or "#ACDDFB"

        overall_palette = shots[0].palette if shots else []
        spec = VideoStyleSpec(
            source=source_label,
            duration_s=round(duration, 3),
            resolution=f"{info['width']}x{info['height']}",
            fps=float(info["fps"]),
            pacing=pacing,
            palette=overall_palette,
            caption_style=synthesis.caption_style,
            cutaway_card_style=synthesis.cutaway_card_style,
            shots=shots,
            audio=audio_info,
            style_summary=synthesis.style_summary,
        )
        return spec, contact_sheet

    def analyze_multiple(
        self,
        video_entries: Sequence[Tuple[Path, str]],
        work_dir: Path,
        max_shots_per_video: int = 12,
    ) -> Tuple[VideoStyleSpec, Path]:
        if not video_entries:
            raise ValueError("video_entries cannot be empty")
        work_dir.mkdir(parents=True, exist_ok=True)
        prev_max = self.MAX_ANALYZED_SHOTS
        self.MAX_ANALYZED_SHOTS = max_shots_per_video
        per_specs: List[VideoStyleSpec] = []
        per_sheets: List[Path] = []
        try:
            for idx, (path, label) in enumerate(video_entries, start=1):
                sub_work = work_dir / f"ref_{idx:02d}"
                spec, sheet = self.analyze(path, label, sub_work)
                per_specs.append(spec)
                per_sheets.append(sheet)
        finally:
            self.MAX_ANALYZED_SHOTS = prev_max

        multi = self.vision.synthesize_multi_style(per_specs, per_sheets)

        # Aggregate quantitative pacing across all analyzed references
        total_shots = sum(s.pacing.shot_count for s in per_specs)
        avg_shot_s = round(statistics.median([s.pacing.avg_shot_s for s in per_specs]), 2)
        median_shot_s = round(statistics.median([s.pacing.median_shot_s for s in per_specs]), 2)
        shortest_s = round(min(s.pacing.shortest_s for s in per_specs), 2)
        longest_s = round(max(s.pacing.longest_s for s in per_specs), 2)
        cuts_per_minute = round(statistics.median([s.pacing.cuts_per_minute for s in per_specs]), 1)
        agg_pacing = Pacing(
            shot_count=total_shots,
            avg_shot_s=avg_shot_s,
            median_shot_s=median_shot_s,
            shortest_s=shortest_s,
            longest_s=longest_s,
            cuts_per_minute=cuts_per_minute,
        )

        # Build one combined preview contact sheet from up to 4 frames per video
        combined_items: List[Tuple[Path, str]] = []
        for idx, spec in enumerate(per_specs, start=1):
            pick = spec.shots[:4]
            for s in pick:
                if s.frames:
                    mid = Path(s.frames[len(s.frames) // 2])
                    if mid.exists():
                        combined_items.append((mid, f"R{idx} #{s.index} {s.duration:.1f}s"))
        combined_sheet = work_dir / "combined_contact_sheet.jpg"
        if combined_items:
            media.build_contact_sheet(combined_items, combined_sheet)
        else:
            combined_sheet = per_sheets[0]

        palette: List[str] = []
        for s in per_specs:
            for hx in s.palette:
                if hx not in palette:
                    palette.append(hx)
                if len(palette) >= 6:
                    break

        composite_spec = VideoStyleSpec(
            source=", ".join(label for _, label in video_entries),
            duration_s=round(statistics.median([s.duration_s for s in per_specs]), 2),
            resolution=per_specs[0].resolution,
            fps=per_specs[0].fps,
            pacing=agg_pacing,
            palette=palette,
            caption_style=multi.caption_style,
            cutaway_card_style=multi.cutaway_card_style,
            audio_sfx_profile=multi.audio_sfx_profile,
            source_references=[label for _, label in video_entries],
            editorial_devices=multi.editorial_devices,
            remotion_component_gaps=multi.remotion_component_gaps,
            guidelines_markdown=multi.guidelines_markdown.strip(),
            shots=[shot for spec in per_specs for shot in spec.shots],
            audio=per_specs[0].audio,
            style_summary=multi.style_summary.strip(),
        )
        return composite_spec, combined_sheet


def render_style_markdown(name: str, spec: VideoStyleSpec) -> str:
    """Render a durable, Claude-Code-ready Markdown style playbook."""
    lines: List[str] = [
        f"# Editing Style Playbook: `{name}`",
        "",
        f"> {spec.style_summary}" if spec.style_summary else "> Learned from reference videos.",
        "",
        "## Sources",
    ]
    for src in (spec.source_references or [spec.source]):
        lines.append(f"- `{src}`")

    lines.extend(
        [
            "",
            "## Quantitative Spec (Learned)",
            f"- **Resolution / FPS:** `{spec.resolution}` @ `{spec.fps}` fps",
            f"- **Median Reference Duration:** `{spec.duration_s}s`",
            f"- **Pacing:** `{spec.pacing.cuts_per_minute}` cuts/min | avg shot `{spec.pacing.avg_shot_s}s` | median shot `{spec.pacing.median_shot_s}s` (range `{spec.pacing.shortest_s}s`–`{spec.pacing.longest_s}s`)",
            f"- **Dominant Palette:** {', '.join(f'`{c}`' for c in spec.palette) or 'n/a'}",
            f"- **Captions:** mode=`{spec.caption_style.mode.value}`, font=`{spec.caption_style.font_family}`, size=`{spec.caption_style.font_size_px}px`, color=`{spec.caption_style.color_hex}`, highlight=`{spec.caption_style.highlight_color_hex}`, emphasis=`{spec.caption_style.emphasis.value}`, anim=`{spec.caption_style.animation.value}`, case=`{spec.caption_style.case}`, y=`{spec.caption_style.position_y}`",
            f"- **Cutaway Cards:** uses=`{spec.cutaway_card_style.uses_cutaway_cards}`, bg=`{spec.cutaway_card_style.background_hex}`, title=`{spec.cutaway_card_style.title_font_family}` (`{spec.cutaway_card_style.title_color_hex}`), photos=`{spec.cutaway_card_style.uses_photos}`, typical_dur=`{spec.cutaway_card_style.typical_duration_s}s`",
            f"- **Audio & SFX:** music_bed=`{spec.audio_sfx_profile.uses_music_bed}` (`{spec.audio_sfx_profile.music_volume_db} dB`, vibe: {spec.audio_sfx_profile.music_vibe or 'n/a'}), sfx_density=`{spec.audio_sfx_profile.sfx_density}`",
            "",
        ]
    )

    if spec.editorial_devices:
        lines.append("## Editorial Devices Observed")
        for dev in spec.editorial_devices:
            lines.append(f"- {dev}")
        lines.append("")

    if spec.audio_sfx_profile.sfx_triggers:
        lines.append("## SFX Trigger Rules")
        for trig in spec.audio_sfx_profile.sfx_triggers:
            lines.append(f"- {trig}")
        lines.append("")

    if spec.guidelines_markdown:
        lines.append(spec.guidelines_markdown.strip())
        lines.append("")

    if spec.remotion_component_gaps:
        lines.append("## Remotion Components Needed for Human-Editor Parity")
        for gap in spec.remotion_component_gaps:
            lines.append(f"- [ ] {gap}")
        lines.append("")

    return "\n".join(lines).strip() + "\n"
