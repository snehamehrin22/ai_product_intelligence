"""Deterministic media operations using FFmpeg, FFprobe, and Pillow."""

import json
import math
import re
import statistics
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFont

from .schemas import CaptionWord, CutSegment, Pacing, WordTimestamp

FRAME_WIDTH = 720
OUTPUT_WIDTH = 1080
OUTPUT_HEIGHT = 1920
OUTPUT_FPS = 30


def probe_video(video: Path) -> Dict[str, object]:
    """Return duration, resolution, fps, and whether an audio stream exists."""
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,width,height,r_frame_rate:format=duration",
            "-of",
            "json",
            str(video),
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    data = json.loads(out)
    streams = data.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if v_stream is None:
        raise RuntimeError(f"No video stream found in {video}")
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    rate_str = str(v_stream.get("r_frame_rate", "30/1"))
    num_s, den_s = rate_str.split("/")
    fps = float(num_s) / float(den_s) if float(den_s) else 30.0
    duration = float(data["format"]["duration"])
    return {
        "duration": duration,
        "width": int(v_stream["width"]),
        "height": int(v_stream["height"]),
        "fps": round(fps, 3),
        "has_audio": a_stream is not None,
    }


def detect_cuts(video: Path, threshold: float = 0.25) -> List[float]:
    """Find cut timestamps via FFmpeg scene score on a downscaled stream."""
    proc = subprocess.run(
        [
            "ffmpeg",
            "-i",
            str(video),
            "-vf",
            f"scale=360:-2,select='gt(scene,{threshold})',showinfo",
            "-an",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    return [float(m) for m in re.findall(r"pts_time:([\d.]+)", proc.stderr)]


def build_shots(
    cuts: Sequence[float], duration: float, min_len: float = 0.35
) -> List[Tuple[float, float]]:
    """Convert cut timestamps into `(start, end)` intervals, merging flash slivers."""
    if duration <= 0:
        return []
    clean_cuts = sorted({round(c, 3) for c in cuts if 0.05 < c < duration - 0.05})
    bounds = [0.0] + clean_cuts + [round(duration, 3)]
    shots: List[Tuple[float, float]] = []
    for start, end in zip(bounds, bounds[1:]):
        if shots and (end - start) < min_len:
            shots[-1] = (shots[-1][0], end)
        elif end > start:
            shots.append((start, end))
    return shots or [(0.0, round(duration, 3))]


def extract_frame(video: Path, timestamp_s: float, out_path: Path, width: int = FRAME_WIDTH) -> Path:
    """Extract one downscaled JPEG frame at `timestamp_s`."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-ss",
            f"{max(0.0, timestamp_s):.3f}",
            "-i",
            str(video),
            "-frames:v",
            "1",
            "-vf",
            f"scale={width}:-2",
            "-q:v",
            "3",
            str(out_path),
        ],
        check=True,
    )
    return out_path


def extract_audio_mp3(video: Path, out_mp3: Path) -> Path:
    """Extract 16 kHz mono MP3 suitable for Whisper transcription."""
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(video),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-b:a",
            "48k",
            str(out_mp3),
        ],
        check=True,
    )
    return out_mp3


def detect_audio_levels_and_silences(
    video: Path, noise_db: str = "-35dB", min_silence_s: float = 0.4
) -> Dict[str, object]:
    """Measure mean/max volume and silent gaps using FFmpeg audio filters."""
    proc = subprocess.run(
        [
            "ffmpeg",
            "-i",
            str(video),
            "-vn",
            "-af",
            f"volumedetect,silencedetect=noise={noise_db}:d={min_silence_s}",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    err = proc.stderr
    mean = re.search(r"mean_volume:\s*(-?[\d.]+)", err)
    mx = re.search(r"max_volume:\s*(-?[\d.]+)", err)
    starts = [float(x) for x in re.findall(r"silence_start:\s*([\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*([\d.]+)", err)]
    return {
        "mean_volume_db": float(mean.group(1)) if mean else None,
        "max_volume_db": float(mx.group(1)) if mx else None,
        "silent_segments": [[round(s, 3), round(e, 3)] for s, e in zip(starts, ends)],
    }


def dominant_palette(image_path: Path, k: int = 4) -> List[str]:
    """Extract top `k` dominant hex colors using Pillow adaptive quantization."""
    with Image.open(image_path) as img:
        rgb = img.convert("RGB").resize((96, 170))
        quantized = rgb.quantize(colors=max(1, k), method=Image.Quantize.MEDIANCUT)
        raw_palette = quantized.getpalette() or []
        counts = quantized.getcolors() or []
    counts.sort(key=lambda pair: pair[0], reverse=True)
    hexes: List[str] = []
    for _, idx in counts[:k]:
        base = idx * 3
        if base + 2 < len(raw_palette):
            r, g, b = raw_palette[base], raw_palette[base + 1], raw_palette[base + 2]
            hexes.append(f"#{r:02X}{g:02X}{b:02X}")
    return hexes


def detect_solid_background(image_path: Path, tolerance: int = 18) -> Optional[str]:
    """Return hex color if all 4 corners share a nearly uniform solid background.

    Designed to catch cutaway cards (e.g. sky-blue `#ACDDFB` backgrounds) that
    naive whole-frame dominant-color extraction can miss when a large photo sits in the center.
    """
    with Image.open(image_path) as img:
        rgb = img.convert("RGB")
        w, h = rgb.size
        if w < 16 or h < 16:
            return None
        margin_x = max(4, int(w * 0.04))
        margin_y = max(4, int(h * 0.04))
        samples = [
            rgb.getpixel((margin_x, margin_y)),
            rgb.getpixel((w - margin_x - 1, margin_y)),
            rgb.getpixel((margin_x, h - margin_y - 1)),
            rgb.getpixel((w - margin_x - 1, h - margin_y - 1)),
        ]
    avg = tuple(int(sum(p[i] for p in samples) / 4) for i in range(3))
    for px in samples:
        if any(abs(px[i] - avg[i]) > tolerance for i in range(3)):
            return None
    return f"#{avg[0]:02X}{avg[1]:02X}{avg[2]:02X}"


def build_contact_sheet(
    frame_items: Sequence[Tuple[Path, str]],
    out_path: Path,
    cols: int = 4,
    thumb_width: int = 270,
    thumb_height: int = 480,
) -> Path:
    """Arrange labeled frame thumbnails into a single JPEG contact sheet."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not frame_items:
        sheet = Image.new("RGB", (thumb_width, thumb_height), (20, 20, 24))
        sheet.save(out_path, format="JPEG", quality=88)
        return out_path

    cols = max(1, min(cols, len(frame_items)))
    rows = math.ceil(len(frame_items) / cols)
    pad = 10
    label_h = 28
    cell_w = thumb_width + pad
    cell_h = thumb_height + label_h + pad
    canvas = Image.new("RGB", (cols * cell_w + pad, rows * cell_h + pad), (18, 18, 22))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()

    for idx, (frame_path, label) in enumerate(frame_items):
        r, c = divmod(idx, cols)
        x0 = pad + c * cell_w
        y0 = pad + r * cell_h
        with Image.open(frame_path) as img:
            thumb = img.convert("RGB").resize((thumb_width, thumb_height), Image.Resampling.LANCZOS)
            canvas.paste(thumb, (x0, y0))
        draw.rectangle([x0, y0 + thumb_height, x0 + thumb_width, y0 + thumb_height + label_h], fill=(32, 32, 38))
        draw.text((x0 + 6, y0 + thumb_height + 6), label[:36], fill=(240, 240, 245), font=font)

    canvas.save(out_path, format="JPEG", quality=88)
    return out_path


def compute_auto_cut_segments(
    duration_s: float,
    words: Sequence[WordTimestamp],
    min_pause_s: float = 0.45,
    pad_s: float = 0.08,
    punch_in_scale: float = 1.14,
    source_index: int = 0,
) -> List[CutSegment]:
    """Build jump-cut segments at natural speech pause gaps with alternating punch-ins.

    If `words` is empty, falls back to keeping the whole clip (or splitting at 2.5s
    sub-segments if longer than 5s) so silent B-roll still gets clean pacing.
    """
    if duration_s <= 0:
        raise ValueError("duration_s must be positive")

    if not words:
        if duration_s <= 5.0:
            return [CutSegment(source_index=source_index, start_s=0.0, end_s=round(duration_s, 3))]
        segs: List[CutSegment] = []
        cursor = 0.0
        idx = 0
        while cursor < duration_s - 0.3:
            nxt = min(duration_s, cursor + 2.5)
            segs.append(
                CutSegment(
                    source_index=source_index,
                    start_s=round(cursor, 3),
                    end_s=round(nxt, 3),
                    zoom_scale=punch_in_scale if idx % 2 == 1 else 1.0,
                )
            )
            cursor = nxt
            idx += 1
        return segs

    sorted_words = sorted(words, key=lambda w: w.start)
    raw_ranges: List[Tuple[float, float]] = []
    seg_start = max(0.0, sorted_words[0].start - pad_s)
    prev_end = min(duration_s, sorted_words[0].end)

    for w in sorted_words[1:]:
        gap = w.start - prev_end
        if gap >= min_pause_s:
            cut_end = min(duration_s, prev_end + pad_s)
            if cut_end - seg_start >= 0.35:
                raw_ranges.append((seg_start, cut_end))
            seg_start = max(cut_end, w.start - pad_s)
        prev_end = max(prev_end, min(duration_s, w.end))

    final_end = min(duration_s, prev_end + pad_s)
    if final_end - seg_start >= 0.35:
        raw_ranges.append((seg_start, final_end))

    if not raw_ranges:
        raw_ranges = [(0.0, round(duration_s, 3))]

    # Add sub-cuts inside long monologues (> 4.5s) at the closest small word gap
    refined: List[Tuple[float, float]] = []
    for s, e in raw_ranges:
        if e - s <= 4.5:
            refined.append((s, e))
            continue
        inner = [w for w in sorted_words if w.start >= s and w.end <= e]
        split_pt = None
        best_score = -1.0
        mid = (s + e) / 2.0
        for a, b in zip(inner, inner[1:]):
            gap = b.start - a.end
            cand = (a.end + b.start) / 2.0
            if cand - s >= 1.2 and e - cand >= 1.2:
                score = gap - 0.05 * abs(cand - mid)
                if score > best_score:
                    best_score = score
                    split_pt = cand
        if split_pt is not None:
            refined.append((s, split_pt))
            refined.append((split_pt, e))
        else:
            refined.append((s, e))

    segments: List[CutSegment] = []
    for idx, (s, e) in enumerate(refined):
        segments.append(
            CutSegment(
                source_index=source_index,
                start_s=round(s, 3),
                end_s=round(max(s + 0.2, e), 3),
                zoom_scale=punch_in_scale if idx % 2 == 1 else 1.0,
            )
        )
    return segments


def remap_word_timestamps(
    words: Sequence[WordTimestamp],
    segments: Sequence[CutSegment],
    source_index: int = 0,
) -> List[CaptionWord]:
    """Map raw Whisper word timestamps into post-jump-cut output timeline seconds."""
    remapped: List[CaptionWord] = []
    timeline_cursor = 0.0
    for seg in segments:
        if seg.source_index == source_index:
            for w in words:
                w_mid = (w.start + w.end) / 2.0
                if seg.start_s - 0.05 <= w_mid <= seg.end_s + 0.05:
                    rel_s = max(0.0, w.start - seg.start_s)
                    rel_e = min(seg.duration_s, max(rel_s + 0.08, w.end - seg.start_s))
                    text = w.word.strip()
                    if text:
                        remapped.append(
                            CaptionWord(
                                word=text,
                                start_s=round(timeline_cursor + rel_s, 3),
                                end_s=round(timeline_cursor + rel_e, 3),
                            )
                        )
        timeline_cursor += seg.duration_s
    return remapped


def summarize_pacing(shots: Sequence[Tuple[float, float]], duration: float) -> Pacing:
    """Compute shot pacing statistics."""
    if not shots or duration <= 0:
        return Pacing(
            shot_count=0,
            avg_shot_s=0.0,
            median_shot_s=0.0,
            shortest_s=0.0,
            longest_s=0.0,
            cuts_per_minute=0.0,
        )
    lens = [max(0.01, e - s) for s, e in shots]
    return Pacing(
        shot_count=len(lens),
        avg_shot_s=round(statistics.mean(lens), 2),
        median_shot_s=round(statistics.median(lens), 2),
        shortest_s=round(min(lens), 2),
        longest_s=round(max(lens), 2),
        cuts_per_minute=round(max(0, len(lens) - 1) / duration * 60.0, 1),
    )


def assemble_jump_cut_base(
    source_videos: Sequence[Path],
    segments: Sequence[CutSegment],
    out_mp4: Path,
    width: int = OUTPUT_WIDTH,
    height: int = OUTPUT_HEIGHT,
    fps: int = OUTPUT_FPS,
) -> Path:
    """Trim, punch-in scale/crop, and concatenate segments into one normalized base MP4."""
    if not source_videos:
        raise ValueError("source_videos cannot be empty")
    if not segments:
        raise ValueError("segments cannot be empty")

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    probes = [probe_video(p) for p in source_videos]
    any_audio = any(bool(p["has_audio"]) for p in probes)

    cmd: List[str] = ["ffmpeg", "-y", "-v", "error"]
    filter_parts: List[str] = []
    concat_inputs: List[str] = []

    for idx, seg in enumerate(segments):
        if seg.source_index >= len(source_videos):
            raise IndexError(f"CutSegment source_index {seg.source_index} out of range")

        cmd.extend(
            [
                "-ss",
                f"{seg.start_s:.3f}",
                "-t",
                f"{seg.duration_s:.3f}",
                "-i",
                str(source_videos[seg.source_index]),
            ]
        )

        v_chain = (
            f"[{idx}:v]"
            f"setpts=PTS-STARTPTS,"
            f"scale=w={width}:h={height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height}"
        )
        if seg.zoom_scale > 1.001:
            zw = max(width, int(round(width * seg.zoom_scale)) // 2 * 2)
            zh = max(height, int(round(height * seg.zoom_scale)) // 2 * 2)
            cx = int(max(0, min(zw - width, round((zw - width) * (0.5 + seg.offset_x)))))
            cy = int(max(0, min(zh - height, round((zh - height) * (0.5 + seg.offset_y)))))
            v_chain += f",scale={zw}:{zh},crop={width}:{height}:{cx}:{cy}"
        v_chain += f",fps={fps},setsar=1,format=yuv420p[v{idx}]"
        filter_parts.append(v_chain)
        concat_inputs.append(f"[v{idx}]")

        if any_audio:
            if probes[seg.source_index]["has_audio"]:
                a_chain = (
                    f"[{idx}:a]"
                    f"asetpts=PTS-STARTPTS,"
                    f"aresample=48000,aformat=channel_layouts=stereo[a{idx}]"
                )
            else:
                a_chain = f"anullsrc=r=48000:cl=stereo:d={seg.duration_s:.3f}[a{idx}]"
            filter_parts.append(a_chain)
            concat_inputs.append(f"[a{idx}]")

    if any_audio:
        filter_parts.append(f"{''.join(concat_inputs)}concat=n={len(segments)}:v=1:a=1[vout][aout]")
        map_args = ["-map", "[vout]", "-map", "[aout]", "-c:a", "aac", "-b:a", "192k"]
    else:
        filter_parts.append(f"{''.join(concat_inputs)}concat=n={len(segments)}:v=1:a=0[vout]")
        map_args = ["-map", "[vout]", "-an"]

    cmd.extend(["-filter_complex", ";".join(filter_parts)])
    cmd.extend(map_args)
    cmd.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(out_mp4),
        ]
    )
    subprocess.run(cmd, check=True)
    return out_mp4
