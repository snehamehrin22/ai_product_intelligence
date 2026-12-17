"""Zero-Chrome FFmpeg + Pillow render backend for 1080x1920 vertical reels."""

import subprocess
import textwrap
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFont

from . import audio, media
from .schemas import (
    CaptionMode,
    CaptionStyleSpec,
    CaptionWord,
    CutawayCard,
    EditPlan,
    EmphasisStyle,
    RenderResult,
    TitleOverlay,
)

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]


def _hex_to_rgba(hex_str: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    s = hex_str.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        return (255, 255, 255, alpha)
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), alpha)
    except ValueError:
        return (255, 255, 255, alpha)


def _load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for candidate in FONT_CANDIDATES:
        p = Path(candidate)
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size=size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _format_case(text: str, case: str) -> str:
    if case == "upper":
        return text.upper()
    if case == "lower":
        return text.lower()
    if case == "title":
        return text.title()
    return text


def _draw_four_point_star(
    draw: ImageDraw.ImageDraw, cx: int, cy: int, radius: int, color: Tuple[int, int, int, int]
) -> None:
    inner = max(4, int(radius * 0.28))
    pts = [
        (cx, cy - radius),
        (cx + inner, cy - inner),
        (cx + radius, cy),
        (cx + inner, cy + inner),
        (cx, cy + radius),
        (cx - inner, cy + inner),
        (cx - radius, cy),
        (cx - inner, cy - inner),
    ]
    draw.polygon(pts, fill=color)


def _draw_text_with_emphasis(
    canvas: Image.Image,
    text: str,
    center_x: int,
    center_y: int,
    font_size: int,
    color_hex: str,
    outline_hex: str,
    emphasis: EmphasisStyle,
    max_chars_per_line: int = 18,
) -> None:
    draw = ImageDraw.Draw(canvas)
    font = _load_font(font_size)
    wrapped = textwrap.fill(text.strip(), width=max_chars_per_line)
    if not wrapped:
        return

    bbox = draw.multiline_textbbox((0, 0), wrapped, font=font, spacing=10, align="center")
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    tx = int(center_x - tw / 2)
    ty = int(center_y - th / 2)
    fill_rgba = _hex_to_rgba(color_hex)
    outline_rgba = _hex_to_rgba(outline_hex)

    if emphasis == EmphasisStyle.PILL:
        pad_x, pad_y = 22, 12
        draw.rounded_rectangle(
            [tx - pad_x, ty - pad_y, tx + tw + pad_x, ty + th + pad_y],
            radius=14,
            fill=(12, 12, 16, 228),
        )
        draw.multiline_text((tx, ty), wrapped, font=font, fill=fill_rgba, spacing=10, align="center")
    elif emphasis == EmphasisStyle.SHADOW:
        draw.multiline_text(
            (tx + 4, ty + 5),
            wrapped,
            font=font,
            fill=(0, 0, 0, 175),
            spacing=10,
            align="center",
        )
        draw.multiline_text((tx, ty), wrapped, font=font, fill=fill_rgba, spacing=10, align="center")
    elif emphasis == EmphasisStyle.OUTLINE:
        draw.multiline_text(
            (tx, ty),
            wrapped,
            font=font,
            fill=fill_rgba,
            stroke_width=max(3, font_size // 12),
            stroke_fill=outline_rgba,
            spacing=10,
            align="center",
        )
    else:
        draw.multiline_text((tx, ty), wrapped, font=font, fill=fill_rgba, spacing=10, align="center")


def _render_cutaway_card_png(
    card: CutawayCard,
    asset_files: Dict[str, Path],
    out_path: Path,
    width: int,
    height: int,
) -> Path:
    bg = _hex_to_rgba(card.background_hex, 255)
    canvas = Image.new("RGBA", (width, height), bg)
    draw = ImageDraw.Draw(canvas)
    photo_path = asset_files.get(card.asset_filename) if card.asset_filename else None

    if card.card_type == "photo_fullbleed" and photo_path and photo_path.exists():
        with Image.open(photo_path) as raw_img:
            photo = raw_img.convert("RGBA")
            scale = max(width / max(1, photo.width), height / max(1, photo.height))
            nw, nh = int(photo.width * scale), int(photo.height * scale)
            photo = photo.resize((nw, nh), Image.Resampling.LANCZOS)
            left = (nw - width) // 2
            top = (nh - height) // 2
            canvas.paste(photo.crop((left, top, left + width, top + height)), (0, 0))
        if card.badge_text or card.title:
            _draw_text_with_emphasis(
                canvas,
                text=card.badge_text or card.title,
                center_x=width // 2,
                center_y=int(height * 0.16),
                font_size=46,
                color_hex="#FFFFFF",
                outline_hex="#111111",
                emphasis=EmphasisStyle.PILL,
                max_chars_per_line=22,
            )
    elif card.card_type in ("stat_card", "comparison_card", "notification_card", "checklist_card"):
        if card.badge_text:
            _draw_text_with_emphasis(
                canvas,
                text=card.badge_text.upper(),
                center_x=width // 2,
                center_y=int(height * 0.14),
                font_size=34,
                color_hex="#FFFFFF",
                outline_hex="#111111",
                emphasis=EmphasisStyle.PILL,
                max_chars_per_line=24,
            )
        if card.title:
            _draw_text_with_emphasis(
                canvas,
                text=card.title,
                center_x=width // 2,
                center_y=int(height * 0.25),
                font_size=card.title_size_px,
                color_hex=card.title_color_hex,
                outline_hex="#000000",
                emphasis=EmphasisStyle.NONE,
                max_chars_per_line=18,
            )
        if card.card_type == "stat_card" and card.stat_value:
            _draw_text_with_emphasis(
                canvas,
                text=card.stat_value,
                center_x=width // 2,
                center_y=int(height * 0.48),
                font_size=110,
                color_hex="#16A34A",
                outline_hex="#000000",
                emphasis=EmphasisStyle.NONE,
                max_chars_per_line=12,
            )
        if card.subtitle:
            _draw_text_with_emphasis(
                canvas,
                text=card.subtitle,
                center_x=width // 2,
                center_y=int(height * 0.62),
                font_size=42,
                color_hex="#374151",
                outline_hex="#000000",
                emphasis=EmphasisStyle.NONE,
                max_chars_per_line=26,
            )
        y_box = int(height * 0.38)
        for item in card.items[:4]:
            draw.rounded_rectangle([90, y_box, width - 90, y_box + 150], radius=24, fill=(255, 255, 255, 245))
            _draw_text_with_emphasis(
                canvas,
                text=item,
                center_x=width // 2,
                center_y=y_box + 75,
                font_size=38,
                color_hex="#111827",
                outline_hex="#000000",
                emphasis=EmphasisStyle.NONE,
                max_chars_per_line=30,
            )
            y_box += 180
    else:
        # photo_card (default)
        if photo_path and photo_path.exists():
            with Image.open(photo_path) as raw_img:
                photo = raw_img.convert("RGBA")
                target_w = int(width * 0.68)
                ratio = target_w / max(1, photo.width)
                target_h = min(int(height * 0.56), int(photo.height * ratio))
                photo = photo.resize((target_w, max(1, target_h)), Image.Resampling.LANCZOS)
                px = (width - photo.width) // 2
                py = int(height * 0.34)
                canvas.paste(photo, (px, py), photo)

        if card.title:
            _draw_text_with_emphasis(
                canvas,
                text=card.title,
                center_x=width // 2,
                center_y=int(height * card.title_y),
                font_size=card.title_size_px,
                color_hex=card.title_color_hex,
                outline_hex="#000000",
                emphasis=EmphasisStyle.NONE,
                max_chars_per_line=18,
            )

    if card.show_star_doodle:
        _draw_four_point_star(
            draw,
            cx=int(width * 0.84),
            cy=max(120, int(height * card.title_y) - 35),
            radius=28,
            color=_hex_to_rgba(card.title_color_hex, 235),
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG")
    return out_path


def _render_title_overlay_png(
    overlay: TitleOverlay,
    out_path: Path,
    width: int,
    height: int,
) -> Path:
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    _draw_text_with_emphasis(
        canvas,
        text=overlay.text,
        center_x=int(width * overlay.x),
        center_y=int(height * overlay.y),
        font_size=overlay.font_size_px,
        color_hex=overlay.color_hex,
        outline_hex="#111111",
        emphasis=overlay.emphasis,
        max_chars_per_line=18,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG")
    return out_path


def _group_caption_cues(
    captions: Sequence[CaptionWord],
    style: CaptionStyleSpec,
) -> List[Tuple[str, float, float]]:
    """Build non-overlapping `(text, start_s, end_s)` caption cues."""
    if not captions or style.mode == CaptionMode.NONE:
        return []

    raw_cues: List[Tuple[str, float, float]] = []
    if style.mode == CaptionMode.WORD_POP:
        for w in captions:
            txt = _format_case(w.word.strip(), style.case)
            if txt:
                raw_cues.append((txt, w.start_s, max(w.start_s + 0.08, w.end_s)))
    else:
        chunk: List[CaptionWord] = []
        for w in captions:
            if chunk and (len(chunk) >= 4 or (w.start_s - chunk[-1].end_s) > 0.35):
                txt = _format_case(" ".join(c.word.strip() for c in chunk), style.case)
                raw_cues.append((txt, chunk[0].start_s, max(chunk[0].start_s + 0.15, chunk[-1].end_s)))
                chunk = []
            chunk.append(w)
        if chunk:
            txt = _format_case(" ".join(c.word.strip() for c in chunk), style.case)
            raw_cues.append((txt, chunk[0].start_s, max(chunk[0].start_s + 0.15, chunk[-1].end_s)))

    # Normalize against overlaps so concat demuxer durations stay strictly positive
    normalized: List[Tuple[str, float, float]] = []
    cursor = 0.0
    for txt, s, e in raw_cues:
        start = max(cursor, round(s, 3))
        end = round(max(start + 0.06, e), 3)
        normalized.append((txt, start, end))
        cursor = end
    return normalized


def _build_caption_concat_file(
    cues: Sequence[Tuple[str, float, float]],
    style: CaptionStyleSpec,
    total_duration_s: float,
    work_dir: Path,
    width: int,
    height: int,
) -> Optional[Path]:
    if not cues:
        return None

    cap_dir = work_dir / "captions_png"
    cap_dir.mkdir(parents=True, exist_ok=True)
    blank_path = cap_dir / "blank.png"
    Image.new("RGBA", (width, height), (0, 0, 0, 0)).save(blank_path, format="PNG")

    entries: List[Tuple[Path, float]] = []
    cursor = 0.0
    y_px = int(height * min(0.84, style.position_y))

    for idx, (txt, start_s, end_s) in enumerate(cues):
        if start_s - cursor >= 0.02:
            entries.append((blank_path, round(start_s - cursor, 3)))
        cue_path = cap_dir / f"cue_{idx:04d}.png"
        canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        _draw_text_with_emphasis(
            canvas,
            text=txt,
            center_x=width // 2,
            center_y=y_px,
            font_size=style.font_size_px,
            color_hex=style.color_hex,
            outline_hex=style.outline_color_hex,
            emphasis=style.emphasis,
            max_chars_per_line=22,
        )
        canvas.save(cue_path, format="PNG")
        dur = round(max(0.05, end_s - max(cursor, start_s)), 3)
        entries.append((cue_path, dur))
        cursor = max(cursor, start_s) + dur

    if total_duration_s > cursor + 0.02:
        entries.append((blank_path, round(total_duration_s - cursor, 3)))

    concat_file = cap_dir / "captions_concat.txt"
    lines: List[str] = []
    for img_path, dur in entries:
        lines.append(f"file '{img_path.resolve()}'")
        lines.append(f"duration {dur:.3f}")
    # Repeat final file per FFmpeg concat demuxer spec
    lines.append(f"file '{entries[-1][0].resolve()}'")
    concat_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return concat_file


def render_title_overlays(
    plan: EditPlan, overlays_dir: Path
) -> List[Tuple[Path, float, float]]:
    """Render all TitleOverlay items to transparent 1080x1920 PNGs."""
    items: List[Tuple[Path, float, float]] = []
    for idx, title in enumerate(plan.title_overlays):
        png = _render_title_overlay_png(
            title,
            out_path=overlays_dir / f"title_{idx:02d}.png",
            width=plan.width,
            height=plan.height,
        )
        items.append((png, title.start_s, title.start_s + title.duration_s))
    return items


def composite_overlays_and_captions(
    *,
    base_mp4: Path,
    video_overlays: Sequence[Tuple[Path, float, float, float]],
    image_overlays: Sequence[Tuple[Path, float, float]],
    plan: EditPlan,
    work_dir: Path,
    output_mp4: Path,
) -> Path:
    """Composite video/image overlays and top-layer captions onto `base_mp4`."""
    base_probe = media.probe_video(base_mp4)
    base_dur = float(base_probe["duration"])

    cues = _group_caption_cues(plan.captions, plan.caption_style)
    caption_concat = _build_caption_concat_file(
        cues=cues,
        style=plan.caption_style,
        total_duration_s=base_dur,
        work_dir=work_dir,
        width=plan.width,
        height=plan.height,
    )

    if not video_overlays and not image_overlays and caption_concat is None:
        output_mp4.write_bytes(base_mp4.read_bytes())
        return output_mp4

    cmd: List[str] = ["ffmpeg", "-y", "-v", "error", "-i", str(base_mp4)]
    next_idx = 1
    filter_parts: List[str] = []
    cur_v = "[0:v]"

    for mp4_path, start_s, end_s, clip_start_s in video_overlays:
        cmd.extend(["-itsoffset", f"{start_s:.3f}"])
        if clip_start_s > 0.0:
            cmd.extend(["-ss", f"{clip_start_s:.3f}", "-t", f"{max(0.2, end_s - start_s):.3f}"])
        cmd.extend(["-i", str(mp4_path)])
        scaled_v = f"[ovv_s{next_idx}]"
        out_v = f"[ov{next_idx}]"
        filter_parts.append(
            f"[{next_idx}:v]scale=w={plan.width}:h={plan.height}:force_original_aspect_ratio=increase,"
            f"crop={plan.width}:{plan.height},fps={plan.fps},setsar=1,format=yuv420p{scaled_v}"
        )
        filter_parts.append(
            f"{cur_v}{scaled_v}overlay=0:0:enable='between(t,{start_s:.3f},{end_s:.3f})':eof_action=pass{out_v}"
        )
        cur_v = out_v
        next_idx += 1

    for png_path, start_s, end_s in image_overlays:
        cmd.extend(["-i", str(png_path)])
        out_v = f"[ov{next_idx}]"
        filter_parts.append(
            f"{cur_v}[{next_idx}:v]overlay=0:0:enable='between(t,{start_s:.3f},{end_s:.3f})'{out_v}"
        )
        cur_v = out_v
        next_idx += 1

    if caption_concat is not None:
        cmd.extend(["-f", "concat", "-safe", "0", "-i", str(caption_concat)])
        out_v = "[vfinal]"
        filter_parts.append(f"{cur_v}[{next_idx}:v]overlay=0:0:eof_action=pass{out_v}")
        cur_v = out_v

    cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", cur_v])
    if base_probe["has_audio"]:
        cmd.extend(["-map", "0:a", "-c:a", "copy"])
    else:
        cmd.extend(["-an"])
    cmd.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-r",
            str(plan.fps),
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(output_mp4),
        ]
    )
    subprocess.run(cmd, check=True)
    return output_mp4


class FFmpegRenderBackend:
    """Pure FFmpeg + Pillow renderer producing 1080x1920 H.264 MP4 + contact sheet."""

    def render(
        self,
        plan: EditPlan,
        source_videos: Sequence[Path],
        asset_files: Dict[str, Path],
        work_dir: Path,
        output_mp4: Path,
    ) -> RenderResult:
        work_dir.mkdir(parents=True, exist_ok=True)
        output_mp4.parent.mkdir(parents=True, exist_ok=True)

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

        overlays_dir = work_dir / "overlays_png"
        video_overlays: List[Tuple[Path, float, float, float]] = []
        for br in plan.broll_clips:
            if br.asset_filename and br.asset_filename in asset_files:
                video_overlays.append(
                    (asset_files[br.asset_filename], br.start_s, br.start_s + br.duration_s, br.clip_start_s)
                )

        image_overlays: List[Tuple[Path, float, float]] = []
        for idx, card in enumerate(plan.cutaway_cards):
            png = _render_cutaway_card_png(
                card,
                asset_files=asset_files,
                out_path=overlays_dir / f"card_{idx:02d}.png",
                width=plan.width,
                height=plan.height,
            )
            image_overlays.append((png, card.start_s, card.start_s + card.duration_s))

        image_overlays.extend(render_title_overlays(plan, overlays_dir))

        composite_overlays_and_captions(
            base_mp4=base_mp4,
            video_overlays=video_overlays,
            image_overlays=image_overlays,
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
            backend="ffmpeg",
        )
