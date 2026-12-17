"""Tests for programmatic SFX synthesis, ambient bed, and FFmpeg audio mixing."""

from pathlib import Path

from conftest import generate_synthetic_clip
from video_editor import audio, media
from video_editor.schemas import CutawayCard, CutSegment, EditPlan, TitleOverlay


def test_synthesize_sfx_and_ambient_bed_produce_valid_wavs(tmp_path: Path) -> None:
    for kind in ("whoosh", "pop", "riser", "chime"):
        wav_path = audio.synthesize_sfx(kind, tmp_path / f"{kind}.wav")  # type: ignore[arg-type]
        assert wav_path.exists()
        assert wav_path.stat().st_size > 1000

    bed = audio.synthesize_ambient_bed(2.5, tmp_path / "bed.wav")
    assert bed.exists()
    assert bed.stat().st_size > 100_000


def test_mix_audio_track_polishes_speech_and_mixes_sfx_and_music(tmp_path: Path) -> None:
    clip = generate_synthetic_clip(tmp_path / "base.mp4", duration_s=2.4, with_audio=True)
    plan = EditPlan(
        segments=[CutSegment(source_index=0, start_s=0.0, end_s=2.4)],
        cutaway_cards=[
            CutawayCard(id="c1", card_type="stat_card", start_s=0.6, duration_s=1.0, title="Stat")
        ],
        title_overlays=[TitleOverlay(text="Hook", start_s=0.0, duration_s=0.7)],
        music_enabled=True,
        voice_polish=True,
    )
    out = audio.mix_audio_track(
        base_mp4=clip,
        plan=plan,
        out_mp4=tmp_path / "mixed.mp4",
        work_dir=tmp_path / "work",
    )
    assert out.exists()
    probe = media.probe_video(out)
    assert probe["has_audio"] is True
    assert 2.1 <= float(probe["duration"]) <= 2.6
