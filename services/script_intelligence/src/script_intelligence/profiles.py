"""Stage 2 helper: deterministic + LLM creator profiling for pillar & craft scorecards."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .llm import JSONLLMClient
from .prompts import CREATOR_PROFILE_SYSTEM_PROMPT, format_creator_for_profiling
from .schemas import CreatorProfile, CreatorProfileLLMOutput, PILLARS, ReelDissection, SourceReel


def _mean_or_none(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    return round(float(np.mean(np.asarray(values, dtype=float))), 2)


def _compute_creator_aggregates(
    items: Sequence[ReelDissection],
    reels_by_shortcode: Dict[str, SourceReel],
) -> Dict[str, object]:
    n = len(items)
    pillar_counts = Counter(d.primary_pillar for d in items)
    # Break ties preferring non-'other' pillars first, then alphabetical for determinism
    sorted_pillars = sorted(
        pillar_counts.items(),
        key=lambda kv: (kv[1], 0 if kv[0] == "other" else 1, kv[0]),
        reverse=True,
    )
    primary_pillar = sorted_pillars[0][0]

    secondary_pillars: List[str] = []
    for pillar, count in sorted_pillars[1:]:
        if pillar in (primary_pillar, "other"):
            continue
        if count >= 2 or (count / n) >= 0.20:
            secondary_pillars.append(pillar)
        if len(secondary_pillars) >= 3:
            break

    delivery_counts = Counter(d.delivery_style for d in items if d.delivery_style != "unclear")
    dominant_delivery = "unclear"
    if delivery_counts:
        top_style, top_count = delivery_counts.most_common(1)[0]
        if (top_count / n) >= 0.40:
            dominant_delivery = top_style

    wpms = [float(d.wpm) for d in items if d.wpm is not None and d.wpm > 0]
    durations = [float(d.duration_seconds) for d in items if d.duration_seconds is not None and d.duration_seconds > 0]
    outliers = [
        float(reels_by_shortcode[d.shortcode].outlier_ratio)
        for d in items
        if d.shortcode in reels_by_shortcode and reels_by_shortcode[d.shortcode].outlier_ratio is not None
    ]
    top_outlier = round(max(outliers), 3) if outliers else None

    return {
        "primary_pillar": primary_pillar,
        "secondary_pillars": secondary_pillars,
        "dominant_delivery_style": dominant_delivery,
        "avg_wpm": _mean_or_none(wpms),
        "avg_duration_seconds": _mean_or_none(durations),
        "analyzed_reel_count": n,
        "top_outlier_ratio": top_outlier,
    }


def build_creator_profiles(
    dissections: Sequence[ReelDissection],
    reels_by_shortcode: Dict[str, SourceReel],
    llm: JSONLLMClient,
    concurrency: int = 10,
) -> Tuple[List[CreatorProfile], List[Tuple[str, str]]]:
    """Build creator profiles by aggregating dissections + synthesizing craft role via LLM."""
    by_creator: Dict[str, List[ReelDissection]] = defaultdict(list)
    for d in dissections:
        by_creator[d.creator_handle].append(d)

    def _profile_one(handle: str, items: List[ReelDissection]) -> CreatorProfile:
        agg = _compute_creator_aggregates(items, reels_by_shortcode)
        ranked = sorted(
            items,
            key=lambda d: (
                float(reels_by_shortcode[d.shortcode].outlier_ratio)
                if (d.shortcode in reels_by_shortcode and reels_by_shortcode[d.shortcode].outlier_ratio is not None)
                else -1.0
            ),
            reverse=True,
        )
        sample_items = [
            {
                "shortcode": d.shortcode,
                "outlier_ratio": reels_by_shortcode[d.shortcode].outlier_ratio
                if d.shortcode in reels_by_shortcode
                else None,
                "primary_pillar": d.primary_pillar,
                "hook_move": d.hook_move,
                "narrative_shape": d.narrative_shape,
                "cta_move": d.cta_move,
                "tone_notes": d.tone_notes,
            }
            for d in ranked[:6]
        ]
        user_prompt = format_creator_for_profiling(
            creator_handle=handle,
            primary_pillar=str(agg["primary_pillar"]),
            secondary_pillars=list(agg["secondary_pillars"]),  # type: ignore[arg-type]
            avg_wpm=agg["avg_wpm"],
            avg_duration_seconds=agg["avg_duration_seconds"],
            sample_items=sample_items,
        )
        llm_out = llm.complete_json(
            system_prompt=CREATOR_PROFILE_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            response_model=CreatorProfileLLMOutput,
        )
        return CreatorProfile(
            creator_handle=handle,
            primary_pillar=str(agg["primary_pillar"]),
            secondary_pillars=list(agg["secondary_pillars"]),  # type: ignore[arg-type]
            reference_role=llm_out.reference_role,
            dominant_delivery_style=str(agg["dominant_delivery_style"]),
            signature_moves=[m.strip() for m in llm_out.signature_moves if m.strip()][:4],
            avg_wpm=agg["avg_wpm"],  # type: ignore[arg-type]
            avg_duration_seconds=agg["avg_duration_seconds"],  # type: ignore[arg-type]
            analyzed_reel_count=int(agg["analyzed_reel_count"]),  # type: ignore[arg-type]
            top_outlier_ratio=agg["top_outlier_ratio"],  # type: ignore[arg-type]
            study_note=llm_out.study_note.strip(),
        )

    profiles: List[CreatorProfile] = []
    failures: List[Tuple[str, str]] = []
    if not by_creator:
        return profiles, failures

    workers = max(1, min(concurrency, len(by_creator)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        future_map = {
            pool.submit(_profile_one, handle, items): handle
            for handle, items in by_creator.items()
        }
        for future in as_completed(future_map):
            handle = future_map[future]
            try:
                profiles.append(future.result())
            except Exception as exc:
                failures.append((handle, str(exc)))

    profiles.sort(
        key=lambda p: (
            p.primary_pillar,
            -(p.top_outlier_ratio if p.top_outlier_ratio is not None else -1.0),
            p.creator_handle,
        )
    )
    failures.sort(key=lambda item: item[0])
    return profiles, failures


def render_creators_scorecard_markdown(profiles: Sequence[CreatorProfile]) -> str:
    """Render a creator & 6-pillar gap scorecard."""
    by_pillar: Dict[str, List[CreatorProfile]] = defaultdict(list)
    for p in profiles:
        by_pillar[p.primary_pillar].append(p)

    lines: List[str] = [
        "# Creator & 6-Pillar Coverage Scorecard",
        "",
        f"- **Total profiled creators:** {len(profiles)}",
        "",
        "## Pillar Summary",
        "",
        "| Pillar | Creators | Avg Reels/Creator | Top Outlier | Status |",
        "|---|---:|---:|---:|---|",
    ]
    for pillar in PILLARS:
        items = by_pillar.get(pillar, [])
        count = len(items)
        avg_reels = round(sum(p.analyzed_reel_count for p in items) / count, 1) if count else 0.0
        top_out = max((p.top_outlier_ratio for p in items if p.top_outlier_ratio is not None), default=None)
        top_out_str = f"{top_out:.1f}x" if top_out is not None else "-"
        if pillar == "other":
            status = "Misc"
        elif count >= 10:
            status = "Strong"
        elif count >= 5:
            status = "Needs a few more"
        else:
            status = "**GAP (add creators)**"
        lines.append(f"| `{pillar}` | {count} | {avg_reels} | {top_out_str} | {status} |")

    for pillar in PILLARS:
        items = by_pillar.get(pillar, [])
        if not items:
            continue
        lines.extend(["", f"## `{pillar}` ({len(items)} creators)", ""])
        ranked = sorted(
            items,
            key=lambda p: (-(p.top_outlier_ratio if p.top_outlier_ratio is not None else -1.0), p.creator_handle),
        )
        for p in ranked:
            out_str = f"{p.top_outlier_ratio:.1f}x" if p.top_outlier_ratio is not None else "n/a"
            wpm_str = f"{p.avg_wpm:.0f} WPM" if p.avg_wpm is not None else "-"
            lines.append(
                f"- **@{p.creator_handle}** (`{p.reference_role}`, {p.analyzed_reel_count} reels, top {out_str}, {wpm_str}): {p.study_note}"
            )
            if p.signature_moves:
                lines.append(f"  - *Moves:* {'; '.join(p.signature_moves)}")

    return "\n".join(lines) + "\n"


def write_creators_scorecard(profiles: Sequence[CreatorProfile], report_dir: Path) -> Path:
    report_dir.mkdir(parents=True, exist_ok=True)
    path = report_dir / "creators_scorecard.md"
    path.write_text(render_creators_scorecard_markdown(profiles), encoding="utf-8")
    return path
