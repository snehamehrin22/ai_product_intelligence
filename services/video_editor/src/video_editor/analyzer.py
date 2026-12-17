"""Reference video style analyzer (deterministic shots/colors + Vision LLM)."""

import base64
import json
from pathlib import Path
from typing import Dict, List, Protocol, Tuple

from openai import OpenAI
from pydantic import BaseModel, Field

from . import media
from .schemas import (
    AudioInfo,
    CaptionStyleSpec,
    CutawayCardStyleSpec,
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
