"""Shared pytest fixtures and Protocol fakes (zero external API spend)."""

import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import pytest
from PIL import Image

from video_editor.analyzer import StyleAnalyzer, StyleSynthesisOutput
from video_editor.config import Settings
from video_editor.pipeline import VideoEditorService
from video_editor.repository import InMemoryVideoEditorRepository
from video_editor.schemas import (
    AudioInfo,
    CaptionStyleSpec,
    CaptionWord,
    CutawayCard,
    CutawayCardStyleSpec,
    CutSegment,
    EditPlan,
    QAIssue,
    QAReport,
    RenderResult,
    Shot,
    ShotAnalysis,
    TitleOverlay,
    WordTimestamp,
)
from video_editor.storage import LocalDropboxClient


def generate_synthetic_clip(
    out_mp4: Path,
    *,
    duration_s: float = 3.0,
    width: int = 540,
    height: int = 960,
    color: str = "navy",
    with_audio: bool = True,
) -> Path:
    """Create a real H.264 + AAC test MP4 using FFmpeg lavfi sources."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s={width}x{height}:r=30:d={duration_s:.2f}",
    ]
    if with_audio:
        cmd.extend(["-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={duration_s:.2f}"])
    cmd.extend(["-c:v", "libx264", "-pix_fmt", "yuv420p"])
    if with_audio:
        cmd.extend(["-c:a", "aac", "-shortest"])
    else:
        cmd.append("-an")
    cmd.append(str(out_mp4))
    subprocess.run(cmd, check=True)
    return out_mp4


class FakeTranscriber:
    def __init__(self, words: Optional[List[WordTimestamp]] = None) -> None:
        self.calls = 0
        self._words = words or [
            WordTimestamp(word="Welcome", start=0.1, end=0.45),
            WordTimestamp(word="to", start=0.48, end=0.65),
            WordTimestamp(word="Toronto", start=0.68, end=1.1),
            # 0.7s gap here triggers a clean jump cut!
            WordTimestamp(word="book", start=1.8, end=2.1),
            WordTimestamp(word="clubs", start=2.15, end=2.65),
        ]

    def transcribe(self, video_path: Path, work_dir: Path) -> AudioInfo:
        self.calls += 1
        return AudioInfo(
            transcript=" ".join(w.word for w in self._words),
            language="en",
            words=list(self._words),
            mean_volume_db=-18.0,
            max_volume_db=-3.0,
            silent_segments=[[1.1, 1.8]],
        )


class FakeVisionClient:
    def __init__(self) -> None:
        self.shot_calls = 0
        self.synth_calls = 0

    def analyze_shot(self, shot: Shot, frame_times: List[float]) -> ShotAnalysis:
        self.shot_calls += 1
        return ShotAnalysis(
            shot_type="cutaway-card" if shot.solid_bg_hex else "talking-head",
            subject="Speaker" if not shot.solid_bg_hex else "Card",
            is_cutaway_card=bool(shot.solid_bg_hex),
            card_background_hex=shot.solid_bg_hex,
            editor_notes="Hard cut with punch-in",
        )

    def synthesize_style(
        self,
        contact_sheet_path: Path,
        shots: List[Shot],
        pacing_dict: Dict[str, object],
        audio_info: AudioInfo,
    ) -> StyleSynthesisOutput:
        self.synth_calls += 1
        return StyleSynthesisOutput(
            caption_style=CaptionStyleSpec(),
            cutaway_card_style=CutawayCardStyleSpec(
                uses_cutaway_cards=True,
                background_hex="#ACDDFB",
                title_color_hex="#6B0F1A",
                uses_star_doodle=True,
                uses_photos=True,
            ),
            style_summary="Fast talking-head jump cuts with sky-blue cutaway cards and word-pop captions.",
        )


class FakeEditPlanner:
    def __init__(self) -> None:
        self.plan_calls = 0
        self.revise_calls = 0

    def plan_edit(
        self,
        style_spec,
        raw_durations_s: Sequence[float],
        audio_info: AudioInfo,
        instructions: str,
        broll_dropbox_paths: Sequence[str],
    ) -> EditPlan:
        self.plan_calls += 1
        dur = raw_durations_s[0]
        return EditPlan(
            title="Toronto Book Clubs",
            segments=[CutSegment(source_index=0, start_s=0.0, end_s=min(dur, 2.5), zoom_scale=1.0)],
            caption_style=style_spec.caption_style,
            captions=[
                CaptionWord(word="Welcome", start_s=0.1, end_s=0.5),
                CaptionWord(word="Toronto", start_s=0.6, end_s=1.2),
            ],
            cutaway_cards=[
                CutawayCard(
                    id="card_1",
                    start_s=0.8,
                    duration_s=1.1,
                    title="Book clubs",
                    image_prompt="Cozy independent bookstore table with coffee",
                    show_star_doodle=True,
                )
            ],
            title_overlays=[TitleOverlay(text="1. Book clubs", start_s=0.0, duration_s=0.8)],
        )

    def revise_plan(self, existing_plan: EditPlan, style_spec, feedback: str) -> EditPlan:
        self.revise_calls += 1
        smaller = existing_plan.caption_style.model_copy(update={"font_size_px": 54})
        return existing_plan.model_copy(
            update={
                "caption_style": smaller,
                "notes": f"Revised: {feedback}",
            }
        )


class FakeImageGenerator:
    def __init__(self) -> None:
        self.calls: List[str] = []

    def generate_portrait(self, prompt: str, out_path: Path) -> Path:
        self.calls.append(prompt)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (512, 768), (210, 140, 95)).save(out_path, format="PNG")
        return out_path


class FakeVisualQAClient:
    def __init__(self, fail_first: bool = False) -> None:
        self.calls = 0
        self.fail_first = fail_first

    def review(self, contact_sheet_path: Path, plan: EditPlan) -> QAReport:
        self.calls += 1
        if self.fail_first and self.calls == 1:
            return QAReport(
                passed=False,
                summary="Captions too large",
                issues=[
                    QAIssue(
                        severity="high",
                        area="captions",
                        description="Captions clip near bottom margin",
                        suggested_fix="Reduce caption font size",
                    )
                ],
            )
        return QAReport(passed=True, summary="Clean layout", issues=[])


class FakeRenderBackend:
    def __init__(self, backend_name: str = "remotion") -> None:
        self.backend_name = backend_name
        self.calls = 0

    def render(
        self,
        plan: EditPlan,
        source_videos: Sequence[Path],
        asset_files: Dict[str, Path],
        work_dir: Path,
        output_mp4: Path,
    ) -> RenderResult:
        self.calls += 1
        work_dir.mkdir(parents=True, exist_ok=True)
        output_mp4.parent.mkdir(parents=True, exist_ok=True)
        output_mp4.write_bytes(b"fake-mp4-bytes")
        sheet = work_dir / "contact_sheet.jpg"
        Image.new("RGB", (540, 960), (40, 40, 48)).save(sheet, format="JPEG")
        return RenderResult(
            output_mp4=str(output_mp4),
            contact_sheet_jpg=str(sheet),
            duration_s=plan.total_duration_s,
            width=plan.width,
            height=plan.height,
            fps=float(plan.fps),
            backend=self.backend_name,  # type: ignore[arg-type]
        )


@pytest.fixture
def make_service(tmp_path: Path):
    """Factory returning a wired VideoEditorService with LocalDropboxClient & fakes."""

    def _factory(
        *,
        fail_qa_first: bool = False,
        renderer=None,
    ) -> VideoEditorService:
        dbx_root = tmp_path / "dropbox"
        dbx_root.mkdir(parents=True, exist_ok=True)
        settings = Settings(
            dropbox_mode="local",
            dropbox_local_root=dbx_root,
            work_dir=tmp_path / "work",
            render_backend="remotion",
        )
        dropbox = LocalDropboxClient(local_root=dbx_root, logical_root="Sneha Mehrin")
        repo = InMemoryVideoEditorRepository()
        transcriber = FakeTranscriber()
        vision = FakeVisionClient()
        analyzer = StyleAnalyzer(vision_client=vision, transcriber=transcriber)
        planner = FakeEditPlanner()
        image_gen = FakeImageGenerator()
        qa_client = FakeVisualQAClient(fail_first=fail_qa_first)
        remotion_renderer = renderer or FakeRenderBackend("remotion")
        ffmpeg_renderer = FakeRenderBackend("ffmpeg")
        return VideoEditorService(
            dropbox=dropbox,
            repo=repo,
            analyzer=analyzer,
            transcriber=transcriber,
            planner=planner,
            image_gen=image_gen,
            qa_client=qa_client,
            renderers={"remotion": remotion_renderer, "ffmpeg": ffmpeg_renderer},
            settings=settings,
        )

    return _factory
