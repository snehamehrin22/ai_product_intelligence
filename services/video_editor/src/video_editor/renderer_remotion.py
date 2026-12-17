"""Hybrid Remotion-cards + FFmpeg-compositor render backend for 1080x1920 vertical reels."""

import json
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

from . import audio, media, renderer_ffmpeg
from .schemas import EditPlan, RenderResult


def _node_cmd_prefix() -> List[str]:
    """Force native arm64 Node on Apple Silicon when invoked from an x86_64 Python."""
    if platform.system() == "Darwin" and platform.machine() == "x86_64" and shutil.which("arch"):
        try:
            if subprocess.run(["arch", "-arm64", "true"], capture_output=True).returncode == 0:
                return ["arch", "-arm64", "node"]
        except OSError:
            pass
    return ["node"]


class RemotionRenderBackend:
    """Renders animated UI & Ken Burns cards via Remotion, then composites cleanly in FFmpeg."""

    def __init__(self, remotion_dir: Path) -> None:
        self.remotion_dir = Path(remotion_dir)

    def render(
        self,
        plan: EditPlan,
        source_videos: Sequence[Path],
        asset_files: Dict[str, Path],
        work_dir: Path,
        output_mp4: Path,
    ) -> RenderResult:
        render_script = self.remotion_dir / "render_cards.mjs"
        if not render_script.exists():
            raise RuntimeError(f"Remotion card render script missing: {render_script}")

        work_dir.mkdir(parents=True, exist_ok=True)
        output_mp4.parent.mkdir(parents=True, exist_ok=True)
        media_dir = work_dir / "remotion_media"
        media_dir.mkdir(parents=True, exist_ok=True)

        raw_base_mp4 = work_dir / "base_cut_raw.mp4"
        media.assemble_jump_cut_base(
            source_videos=source_videos,
            segments=plan.segments,
            out_mp4=raw_base_mp4,
            width=plan.width,
            height=plan.height,
            fps=plan.fps,
        )
        base_mp4 = work_dir / "base_cut.mp4"
        audio.mix_audio_track(
            base_mp4=raw_base_mp4,
            plan=plan,
            out_mp4=base_mp4,
            work_dir=work_dir,
        )

        for filename, src_path in asset_files.items():
            if src_path.exists():
                shutil.copy2(src_path, media_dir / filename)

        video_overlays: List[Tuple[Path, float, float, float]] = []
        for br in plan.broll_clips:
            if br.asset_filename and br.asset_filename in asset_files:
                video_overlays.append(
                    (asset_files[br.asset_filename], br.start_s, br.start_s + br.duration_s, br.clip_start_s)
                )

        if plan.cutaway_cards:
            cards_dir = work_dir / "remotion_cards"
            cards_input = work_dir / "cards_input.json"
            cards_payload = {
                "width": plan.width,
                "height": plan.height,
                "fps": plan.fps,
                "cards": [c.model_dump(mode="json") for c in plan.cutaway_cards],
            }
            cards_input.write_text(json.dumps(cards_payload, indent=2), encoding="utf-8")

            subprocess.run(
                [
                    *_node_cmd_prefix(),
                    str(render_script),
                    "--input",
                    str(cards_input),
                    "--media-dir",
                    str(media_dir),
                    "--out-dir",
                    str(cards_dir),
                ],
                cwd=str(self.remotion_dir),
                check=True,
            )

            for idx, card in enumerate(plan.cutaway_cards):
                card_mp4 = cards_dir / f"card_{idx:02d}.mp4"
                if card_mp4.exists():
                    video_overlays.append((card_mp4, card.start_s, card.start_s + card.duration_s, 0.0))

        title_overlays = renderer_ffmpeg.render_title_overlays(plan, work_dir / "overlays_png")
        renderer_ffmpeg.composite_overlays_and_captions(
            base_mp4=base_mp4,
            video_overlays=video_overlays,
            image_overlays=title_overlays,
            plan=plan,
            work_dir=work_dir,
            output_mp4=output_mp4,
        )

        final_probe = media.probe_video(output_mp4)
        final_dur = float(final_probe["duration"])
        sheet_frames: List[Tuple[Path, str]] = []
        sample_count = min(12, max(4, int(round(final_dur))))
        for i in range(sample_count):
            t = min(max(0.05, final_dur * (i + 0.5) / sample_count), max(0.05, final_dur - 0.05))
            frame_p = work_dir / "qa_frames" / f"frame_{i:02d}.jpg"
            media.extract_frame(output_mp4, t, frame_p)
            sheet_frames.append((frame_p, f"{t:.2f}s"))
        contact_sheet = media.build_contact_sheet(sheet_frames, work_dir / "contact_sheet.jpg")

        return RenderResult(
            output_mp4=str(output_mp4),
            contact_sheet_jpg=str(contact_sheet),
            duration_s=final_dur,
            width=int(final_probe["width"]),
            height=int(final_probe["height"]),
            fps=float(final_probe["fps"]),
            backend="remotion",
        )
