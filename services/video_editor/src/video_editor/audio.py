"""12-cue studio SFX loader/synthesizer, ambient music bed, voice polish, and FFmpeg mixing."""

import math
import random
import struct
import subprocess
import wave
from pathlib import Path
from typing import Dict, List, Optional

from . import media
from .schemas import EditPlan, SfxCue, SfxKind

SAMPLE_RATE = 48000


def _write_stereo_wav(samples: List[float], out_wav: Path, sample_rate: int = SAMPLE_RATE) -> Path:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    buf = bytearray()
    for s in samples:
        clamped = max(-0.98, min(0.98, s))
        val = int(clamped * 32767)
        buf.extend(struct.pack("<hh", val, val))
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(buf))
    return out_wav


def synthesize_sfx(
    kind: SfxKind,
    out_wav: Path,
    sample_rate: int = SAMPLE_RATE,
) -> Path:
    """Generate a clean fallback WAV sound effect when no real sample is supplied."""
    if kind == "whoosh":
        dur = 0.35
        n = int(dur * sample_rate)
        rng = random.Random(42)
        lp = 0.0
        prev_lp = 0.0
        samples: List[float] = []
        for i in range(n):
            t = i / n
            env = math.sin(math.pi * t) ** 1.6
            alpha = 0.04 + 0.24 * math.sin(math.pi * t)
            noise = rng.uniform(-1.0, 1.0)
            lp = lp + alpha * (noise - lp)
            bp = lp - prev_lp * 0.75
            prev_lp = lp
            samples.append(bp * env * 0.75)
        return _write_stereo_wav(samples, out_wav, sample_rate)

    if kind == "pop":
        dur = 0.14
        n = int(dur * sample_rate)
        phase = 0.0
        samples = []
        for i in range(n):
            t = i / sample_rate
            norm = i / n
            freq = 680.0 * math.exp(-t * 14.0) + 180.0
            phase += 2.0 * math.pi * freq / sample_rate
            env = (1.0 - norm) ** 2.2 * min(1.0, i / 120.0)
            samples.append(math.sin(phase) * env * 0.65)
        return _write_stereo_wav(samples, out_wav, sample_rate)

    if kind == "click":
        dur = 0.05
        n = int(dur * sample_rate)
        rng = random.Random(7)
        samples = []
        for i in range(n):
            t = i / sample_rate
            env = math.exp(-t * 110.0)
            sig = 0.6 * math.sin(2.0 * math.pi * 2400.0 * t) + 0.4 * rng.uniform(-1.0, 1.0)
            samples.append(sig * env * 0.75)
        return _write_stereo_wav(samples, out_wav, sample_rate)

    if kind == "shutter":
        dur = 0.18
        n = int(dur * sample_rate)
        rng = random.Random(19)
        samples = []
        for i in range(n):
            t = i / sample_rate
            env1 = math.exp(-((t - 0.015) ** 2) / 0.00015)
            env2 = 0.7 * math.exp(-((t - 0.09) ** 2) / 0.0002)
            noise = rng.uniform(-1.0, 1.0)
            mech = math.sin(2.0 * math.pi * 1650.0 * t) * 0.35
            samples.append((noise * 0.65 + mech) * (env1 + env2) * 0.7)
        return _write_stereo_wav(samples, out_wav, sample_rate)

    if kind == "paper_flip":
        dur = 0.28
        n = int(dur * sample_rate)
        rng = random.Random(31)
        lp = 0.0
        samples = []
        for i in range(n):
            norm = i / n
            env = (math.sin(math.pi * norm) ** 1.2) * (0.6 + 0.4 * math.sin(2.0 * math.pi * 14.0 * norm))
            noise = rng.uniform(-1.0, 1.0)
            lp = lp + 0.22 * (noise - lp)
            samples.append((noise - lp) * env * 0.6)
        return _write_stereo_wav(samples, out_wav, sample_rate)

    if kind == "bass_hit":
        dur = 0.55
        n = int(dur * sample_rate)
        phase = 0.0
        samples = []
        for i in range(n):
            t = i / sample_rate
            freq = 120.0 * math.exp(-t * 6.0) + 42.0
            phase += 2.0 * math.pi * freq / sample_rate
            env = math.exp(-t * 5.2) * min(1.0, i / 120.0)
            samples.append(math.tanh(math.sin(phase) * 1.6) * env * 0.75)
        return _write_stereo_wav(samples, out_wav, sample_rate)

    if kind == "cash_register":
        dur = 0.50
        n = int(dur * sample_rate)
        samples = []
        for i in range(n):
            t = i / sample_rate
            env1 = math.exp(-t * 14.0) if t < 0.09 else 0.0
            env2 = math.exp(-(t - 0.09) * 6.5) if t >= 0.09 else 0.0
            bell1 = math.sin(2.0 * math.pi * 1568.0 * t) + 0.4 * math.sin(2.0 * math.pi * 3136.0 * t)
            bell2 = math.sin(2.0 * math.pi * 2093.0 * t) + 0.5 * math.sin(2.0 * math.pi * 4186.0 * t)
            samples.append((bell1 * env1 + bell2 * env2) * 0.35)
        return _write_stereo_wav(samples, out_wav, sample_rate)

    if kind == "keyboard":
        dur = 0.45
        n = int(dur * sample_rate)
        rng = random.Random(53)
        hit_times = (0.02, 0.11, 0.19, 0.29, 0.37)
        samples = []
        for i in range(n):
            t = i / sample_rate
            env = sum(math.exp(-max(0.0, t - ht) * 140.0) for ht in hit_times if t >= ht)
            noise = rng.uniform(-1.0, 1.0)
            samples.append((noise * 0.7 + 0.3 * math.sin(2.0 * math.pi * 1900.0 * t)) * env * 0.55)
        return _write_stereo_wav(samples, out_wav, sample_rate)

    if kind == "riser":
        dur = 0.65
        n = int(dur * sample_rate)
        phase1 = 0.0
        phase2 = 0.0
        samples = []
        for i in range(n):
            norm = i / n
            f1 = 160.0 + 360.0 * (norm**1.8)
            phase1 += 2.0 * math.pi * f1 / sample_rate
            phase2 += 2.0 * math.pi * (f1 * 1.5) / sample_rate
            env = (norm**1.5) * (1.0 if norm < 0.88 else max(0.0, (1.0 - norm) / 0.12))
            samples.append((0.6 * math.sin(phase1) + 0.3 * math.sin(phase2)) * env * 0.45)
        return _write_stereo_wav(samples, out_wav, sample_rate)

    if kind == "notification":
        dur = 0.32
        n = int(dur * sample_rate)
        samples = []
        for i in range(n):
            t = i / sample_rate
            if t < 0.11:
                sig = math.sin(2.0 * math.pi * 784.0 * t)
                env = math.exp(-t * 16.0) * min(1.0, i / 80.0)
            else:
                t2 = t - 0.11
                sig = math.sin(2.0 * math.pi * 1174.7 * t2)
                env = math.exp(-t2 * 10.0) * min(1.0, (t2 * sample_rate) / 80.0)
            samples.append(sig * env * 0.45)
        return _write_stereo_wav(samples, out_wav, sample_rate)

    if kind == "rewind":
        dur = 0.38
        n = int(dur * sample_rate)
        phase = 0.0
        samples = []
        for i in range(n):
            norm = i / n
            freq = 1600.0 * (1.0 - 0.72 * norm) + 120.0 * math.sin(2.0 * math.pi * 24.0 * norm)
            phase += 2.0 * math.pi * max(80.0, freq) / sample_rate
            env = math.sin(math.pi * norm) ** 0.8
            samples.append(math.sin(phase) * env * 0.42)
        return _write_stereo_wav(samples, out_wav, sample_rate)

    # chime
    dur = 0.45
    n = int(dur * sample_rate)
    samples = []
    for i in range(n):
        t = i / sample_rate
        env = math.exp(-t * 7.5) * min(1.0, i / 150.0)
        sig = (
            0.55 * math.sin(2.0 * math.pi * 880.0 * t)
            + 0.30 * math.sin(2.0 * math.pi * 1318.5 * t)
            + 0.15 * math.sin(2.0 * math.pi * 1760.0 * t)
        )
        samples.append(sig * env * 0.48)
    return _write_stereo_wav(samples, out_wav, sample_rate)


def resolve_sfx_sample(
    kind: SfxKind,
    audio_dir: Path,
    cue_index: int = 0,
    custom_sfx_dir: Optional[Path] = None,
) -> Path:
    """Resolve a real SFX sample from `custom_sfx_dir` (rotating variants), else synthesize."""
    if custom_sfx_dir is not None and custom_sfx_dir.is_dir():
        candidates: List[Path] = []
        for ext in ("wav", "mp3", "m4a"):
            exact = custom_sfx_dir / f"{kind}.{ext}"
            if exact.is_file():
                candidates.append(exact)
            candidates.extend(sorted(custom_sfx_dir.glob(f"{kind}_*.{ext}")))
        if candidates:
            # Deduplicate while preserving deterministic sort order
            seen: set[Path] = set()
            unique = [p for p in candidates if not (p in seen or seen.add(p))]
            return unique[cue_index % len(unique)]
    return synthesize_sfx(kind, audio_dir / f"sfx_{kind}.wav")


def synthesize_ambient_bed(
    duration_s: float,
    out_wav: Path,
    sample_rate: int = SAMPLE_RATE,
) -> Path:
    """Generate a subtle warm ambient chord pad bed for voiceover backing."""
    dur = max(1.0, duration_s)
    n = int(dur * sample_rate)
    freqs = (130.81, 196.00, 293.66, 329.63)
    fade_in_n = int(min(1.5, dur * 0.25) * sample_rate)
    fade_out_n = int(min(2.0, dur * 0.3) * sample_rate)
    samples: List[float] = []
    for i in range(n):
        t = i / sample_rate
        lfo = 0.85 + 0.15 * math.sin(2.0 * math.pi * 0.18 * t)
        val = sum(math.sin(2.0 * math.pi * f * t) for f in freqs) / len(freqs)
        env = 1.0
        if i < fade_in_n:
            env *= i / max(1, fade_in_n)
        if i > n - fade_out_n:
            env *= max(0.0, (n - i) / max(1, fade_out_n))
        samples.append(val * lfo * env * 0.35)
    return _write_stereo_wav(samples, out_wav, sample_rate)


def auto_generate_sfx_cues(plan: EditPlan) -> List[SfxCue]:
    """Build deterministic SFX cues aligned to cards, B-roll, titles, and CTA."""
    cues: List[SfxCue] = []
    total_dur = max(1.0, plan.total_duration_s)

    for card in plan.cutaway_cards:
        if card.card_type in ("notification_card",):
            cues.append(SfxCue(kind="notification", at_s=round(card.start_s, 3), volume=0.34))
        elif card.card_type == "checklist_card":
            cues.append(SfxCue(kind="pop", at_s=round(card.start_s, 3), volume=0.34))
        elif card.card_type == "stat_card":
            cues.append(SfxCue(kind="bass_hit", at_s=round(card.start_s, 3), volume=0.30))
        elif card.card_type == "photo_card":
            cues.append(SfxCue(kind="shutter", at_s=round(card.start_s, 3), volume=0.28))
        else:
            cues.append(SfxCue(kind="paper_flip", at_s=round(card.start_s, 3), volume=0.30))

    for broll in plan.broll_clips:
        cues.append(SfxCue(kind="whoosh", at_s=round(broll.start_s, 3), volume=0.28))

    for idx, title in enumerate(plan.title_overlays):
        kind: SfxKind = "riser" if idx == 0 and title.start_s < 1.0 else "click"
        cues.append(SfxCue(kind=kind, at_s=round(title.start_s, 3), volume=0.26))

    if total_dur >= 8.0:
        cues.append(SfxCue(kind="chime", at_s=round(max(0.5, total_dur - 4.0), 3), volume=0.22))

    cues.sort(key=lambda c: c.at_s)
    deduped: List[SfxCue] = []
    for cue in cues:
        if deduped and abs(cue.at_s - deduped[-1].at_s) < 0.12:
            continue
        deduped.append(cue)
    return deduped


def mix_audio_track(
    base_mp4: Path,
    plan: EditPlan,
    out_mp4: Path,
    work_dir: Path,
    custom_music_path: Optional[Path] = None,
    custom_sfx_dir: Optional[Path] = None,
) -> Path:
    """Polish speech, mix timed SFX (real samples first) + music bed, and remux with video."""
    probe = media.probe_video(base_mp4)
    if not probe["has_audio"]:
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        if base_mp4 != out_mp4:
            out_mp4.write_bytes(base_mp4.read_bytes())
        return out_mp4

    cues = list(plan.sfx_cues) if plan.sfx_cues else auto_generate_sfx_cues(plan)
    if not plan.voice_polish and not plan.music_enabled and not cues:
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        if base_mp4 != out_mp4:
            out_mp4.write_bytes(base_mp4.read_bytes())
        return out_mp4

    audio_dir = work_dir / "audio_mix"
    audio_dir.mkdir(parents=True, exist_ok=True)
    dur = float(probe["duration"])

    cmd: List[str] = ["ffmpeg", "-y", "-v", "error", "-i", str(base_mp4)]
    filter_parts: List[str] = []
    mix_labels: List[str] = []

    if plan.voice_polish:
        filter_parts.append(
            "[0:a]highpass=f=80,"
            "acompressor=threshold=-20dB:ratio=2.5:attack=10:release=120,"
            "loudnorm=I=-14:TP=-1.5:LRA=11[voice]"
        )
    else:
        filter_parts.append("[0:a]anull[voice]")
    mix_labels.append("[voice]")

    next_input = 1
    if plan.music_enabled:
        music_src = custom_music_path
        if music_src is None or not music_src.exists():
            music_src = synthesize_ambient_bed(dur, audio_dir / "ambient_bed.wav")
        cmd.extend(["-stream_loop", "-1", "-t", f"{dur:.3f}", "-i", str(music_src)])
        fade_out_start = max(0.0, dur - 1.5)
        filter_parts.append(
            f"[{next_input}:a]aresample={SAMPLE_RATE},aformat=channel_layouts=stereo,"
            f"volume={plan.music_volume_db:.1f}dB,"
            f"afade=t=in:st=0:d=1.2,afade=t=out:st={fade_out_start:.3f}:d=1.5[music]"
        )
        mix_labels.append("[music]")
        next_input += 1

    kind_counts: Dict[str, int] = {}
    for idx, cue in enumerate(cues[:24]):
        if cue.at_s >= dur - 0.1:
            continue
        cnt = kind_counts.get(cue.kind, 0)
        kind_counts[cue.kind] = cnt + 1
        sfx_path = resolve_sfx_sample(
            cue.kind, audio_dir, cue_index=cnt, custom_sfx_dir=custom_sfx_dir
        )
        cmd.extend(["-i", str(sfx_path)])
        delay_ms = max(0, int(round(cue.at_s * 1000)))
        filter_parts.append(
            f"[{next_input}:a]adelay={delay_ms}|{delay_ms},volume={cue.volume:.2f}[sfx{idx}]"
        )
        mix_labels.append(f"[sfx{idx}]")
        next_input += 1

    if len(mix_labels) == 1:
        filter_parts.append("[voice]anull[aout]")
    else:
        filter_parts.append(
            f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0,"
            "alimiter=limit=0.95[aout]"
        )

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd.extend(
        [
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "0:v",
            "-map",
            "[aout]",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            str(out_mp4),
        ]
    )
    subprocess.run(cmd, check=True)
    return out_mp4
