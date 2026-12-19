"""Offline tests for Higgsfield asset generation, 12-cue studio SFX, and multi-reference style learning."""

import json
import subprocess
import wave
from pathlib import Path
from typing import Dict, List, Sequence

import httpx
import pytest

from video_editor.analyzer import (
    MultiStyleSynthesisOutput,
    StyleAnalyzer,
    StyleSynthesisOutput,
    render_style_markdown,
)
from video_editor.assets import HiggsfieldAssetGenerator, prepare_card_assets
from video_editor.audio import resolve_sfx_sample, synthesize_sfx
from video_editor.config import Settings
from video_editor.mcp_server import create_mcp_server
from video_editor.pipeline import VideoEditorService
from video_editor.repository import InMemoryVideoEditorRepository
from video_editor.schemas import (
    AudioInfo,
    AudioSfxProfile,
    CaptionStyleSpec,
    CutawayCard,
    CutawayCardStyleSpec,
    CutSegment,
    EditPlan,
    QAReport,
    Shot,
    ShotAnalysis,
    VideoBrollOverlay,
    VideoStyleSpec,
)
from video_editor.storage import LocalDropboxClient


def _make_tiny_mp4(path: Path, duration_s: int = 2) -> Path:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=duration={duration_s}:size=320x568:rate=15",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        check=True,
        capture_output=True,
    )
    return path


def test_higgsfield_submit_poll_download_image_and_video(tmp_path: Path) -> None:
    poll_counts: Dict[str, int] = {"img1": 0, "vid1": 0}

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and "soul/v2" in str(request.url):
            assert request.headers["Authorization"] == "Key kid:ksec"
            return httpx.Response(
                200,
                json={"request_id": "img1", "status_url": "https://api.higgsfield.ai/requests/img1/status"},
            )
        if request.method == "POST" and "kling-video" in str(request.url):
            return httpx.Response(
                200,
                json={"request_id": "vid1", "status_url": "https://api.higgsfield.ai/requests/vid1/status"},
            )
        if str(request.url).endswith("/img1/status"):
            poll_counts["img1"] += 1
            if poll_counts["img1"] == 1:
                return httpx.Response(200, json={"status": "processing"})
            return httpx.Response(
                200,
                json={"status": "completed", "images": [{"url": "https://cdn.hf.test/p.png"}]},
            )
        if str(request.url).endswith("/vid1/status"):
            poll_counts["vid1"] += 1
            return httpx.Response(
                200,
                json={"status": "completed", "video": {"url": "https://cdn.hf.test/b.mp4"}},
            )
        if str(request.url) == "https://cdn.hf.test/p.png":
            return httpx.Response(200, content=b"fake-png-bytes")
        if str(request.url) == "https://cdn.hf.test/b.mp4":
            return httpx.Response(200, content=b"fake-mp4-bytes")
        return httpx.Response(404, json={"error": str(request.url)})

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    gen = HiggsfieldAssetGenerator(
        api_key_id="kid",
        api_key_secret="ksec",
        poll_interval_s=0.0,
        http_client=client,
    )

    img_out = gen.generate_portrait("Founder at cafe table", tmp_path / "card.png")
    vid_out = gen.generate_broll_video("Espresso pour close up", 4.0, tmp_path / "broll.mp4")

    assert img_out.read_bytes() == b"fake-png-bytes"
    assert vid_out.read_bytes() == b"fake-mp4-bytes"
    assert poll_counts == {"img1": 2, "vid1": 1}

    # Missing creds fail clearly only on invocation
    unauth = HiggsfieldAssetGenerator()
    with pytest.raises(RuntimeError, match="HF_KEY"):
        unauth.generate_portrait("x", tmp_path / "x.png")


def test_prepare_card_assets_prefers_user_broll_then_higgsfield(tmp_path: Path) -> None:
    dropbox_root = tmp_path / "db"
    db = LocalDropboxClient(dropbox_root)
    db.upload_bytes("Content Creation/04_My Footage/B-Roll/mine.mp4", b"user-vid")
    db.upload_bytes("Content Creation/04_My Footage/B-Roll/mine.jpg", b"user-jpg")

    class _FakeImgGen:
        def __init__(self) -> None:
            self.prompts: List[str] = []

        def generate_portrait(self, prompt: str, out_path: Path) -> Path:
            self.prompts.append(prompt)
            out_path.write_bytes(b"gen-img")
            return out_path

    class _FakeVidGen:
        def __init__(self) -> None:
            self.prompts: List[str] = []

        def generate_broll_video(self, prompt: str, duration_s: float, out_path: Path) -> Path:
            self.prompts.append(prompt)
            out_path.write_bytes(b"gen-vid")
            return out_path

    plan = EditPlan(
        segments=[CutSegment(start_s=0.0, end_s=10.0)],
        cutaway_cards=[
            CutawayCard(
                id="c1",
                card_type="photo_card",
                start_s=0.5,
                duration_s=2.0,
                broll_dropbox_path="Content Creation/04_My Footage/B-Roll/mine.jpg",
                image_prompt="should not run",
            ),
            CutawayCard(
                id="c2",
                card_type="photo_card",
                start_s=3.0,
                duration_s=2.0,
                image_prompt="needed editorial portrait",
            ),
        ],
        broll_clips=[
            VideoBrollOverlay(
                id="b1",
                start_s=1.0,
                duration_s=2.0,
                dropbox_path="Content Creation/04_My Footage/B-Roll/mine.mp4",
                video_prompt="should not run",
            ),
            VideoBrollOverlay(
                id="b2",
                start_s=5.0,
                duration_s=3.0,
                video_prompt="coffee shop exterior drone",
            ),
        ],
    )

    img_gen = _FakeImgGen()
    vid_gen = _FakeVidGen()
    updated, files = prepare_card_assets(plan, tmp_path / "assets", db, img_gen, video_gen=vid_gen)

    assert img_gen.prompts == ["needed editorial portrait"]
    assert vid_gen.prompts == ["coffee shop exterior drone"]
    assert files["c1.jpg"].read_bytes() == b"user-jpg"
    assert files["c2.png"].read_bytes() == b"gen-img"
    assert files["b1.mp4"].read_bytes() == b"user-vid"
    assert files["b2.mp4"].read_bytes() == b"gen-vid"
    assert updated.broll_clips[1].asset_filename == "b2.mp4"


def test_all_12_sfx_kinds_and_custom_folder_rotation(tmp_path: Path) -> None:
    kinds = (
        "whoosh",
        "pop",
        "click",
        "shutter",
        "paper_flip",
        "bass_hit",
        "cash_register",
        "keyboard",
        "riser",
        "chime",
        "notification",
        "rewind",
    )
    out_dir = tmp_path / "synth"
    for k in kinds:
        wav_path = synthesize_sfx(k, out_dir / f"{k}.wav")  # type: ignore[arg-type]
        assert wav_path.exists()
        with wave.open(str(wav_path), "rb") as wf:
            assert wf.getnchannels() == 2
            assert wf.getframerate() == 48000
            assert wf.getnframes() > 100

    # Custom SFX samples win and rotate variants deterministically
    sfx_dir = tmp_path / "custom_sfx"
    sfx_dir.mkdir()
    (sfx_dir / "whoosh_1.wav").write_bytes(b"w1")
    (sfx_dir / "whoosh_2.wav").write_bytes(b"w2")
    p0 = resolve_sfx_sample("whoosh", out_dir, cue_index=0, custom_sfx_dir=sfx_dir)
    p1 = resolve_sfx_sample("whoosh", out_dir, cue_index=1, custom_sfx_dir=sfx_dir)
    p2 = resolve_sfx_sample("whoosh", out_dir, cue_index=2, custom_sfx_dir=sfx_dir)
    assert [p0.name, p1.name, p2.name] == ["whoosh_1.wav", "whoosh_2.wav", "whoosh_1.wav"]


async def test_multi_reference_analyzer_and_guidelines_mcp(tmp_path: Path) -> None:
    v1 = _make_tiny_mp4(tmp_path / "r1.mp4", duration_s=2)
    v2 = _make_tiny_mp4(tmp_path / "r2.mp4", duration_s=2)

    class _FakeTranscriber:
        def transcribe(self, video_path: Path, work_dir: Path) -> AudioInfo:
            return AudioInfo(transcript="Business audit hook line", words=[])

    class _FakeVision:
        def analyze_shot(self, shot: Shot, frame_times: List[float]) -> ShotAnalysis:
            return ShotAnalysis(shot_type="talking-head", editor_notes="Punch in on hook")

        def synthesize_style(self, contact_sheet_path, shots, pacing_dict, audio_info) -> StyleSynthesisOutput:
            return StyleSynthesisOutput(style_summary="Single ref")

        def synthesize_multi_style(
            self, per_video_specs: Sequence[VideoStyleSpec], contact_sheet_paths: Sequence[Path]
        ) -> MultiStyleSynthesisOutput:
            assert len(per_video_specs) == 2
            assert len(contact_sheet_paths) == 2
            return MultiStyleSynthesisOutput(
                caption_style=CaptionStyleSpec(font_family="Inter", font_size_px=52),
                cutaway_card_style=CutawayCardStyleSpec(uses_cutaway_cards=True),
                audio_sfx_profile=AudioSfxProfile(
                    uses_music_bed=True,
                    music_vibe="minimal warm lo-fi",
                    sfx_density="moderate",
                    sfx_triggers=["shutter on receipt screenshots", "bass_hit on stat card"],
                ),
                editorial_devices=["Screenshot receipt zoom", "Red circle callout"],
                remotion_component_gaps=["ScreenshotReceiptZoom.tsx"],
                style_summary="Crisp business audit talking-head blueprint.",
                guidelines_markdown="## Visual Format & Pacing\nKeep shots around 2.5s.",
            )

    repo = InMemoryVideoEditorRepository()
    analyzer = StyleAnalyzer(vision_client=_FakeVision(), transcriber=_FakeTranscriber())
    svc = VideoEditorService(
        dropbox=LocalDropboxClient(tmp_path / "db"),
        repo=repo,
        analyzer=analyzer,
        transcriber=_FakeTranscriber(),
        planner=None,  # type: ignore[arg-type]
        image_gen=None,  # type: ignore[arg-type]
        qa_client=None,  # type: ignore[arg-type]
        renderers={},
        settings=Settings(work_dir=tmp_path / "work"),
    )

    md_path = tmp_path / "playbook.md"
    rec = svc.analyze_local_references(
        local_videos=[(v1, "ref/r1.mp4"), (v2, "ref/r2.mp4")],
        name="business-audits-talking",
        export_markdown_path=md_path,
        upload_sheet=False,
    )
    assert rec.source_dropbox_paths == ["ref/r1.mp4", "ref/r2.mp4"]
    assert md_path.exists()
    text = md_path.read_text(encoding="utf-8")
    assert "ScreenshotReceiptZoom.tsx" in text
    assert "shutter on receipt screenshots" in text

    mcp = create_mcp_server(service_factory=lambda: svc)
    tools = {t.name for t in await mcp.list_tools()}
    assert {"analyze_reference_folder", "get_style_guidelines"} <= tools
    guide_res = await mcp.call_tool("get_style_guidelines", {"name": "business-audits-talking"})
    assert "Keep shots around 2.5s" in guide_res.content[0].text
