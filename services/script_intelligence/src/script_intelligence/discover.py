"""Stage 2: embedding clustering + frontier synthesis of modular script patterns."""

from collections import Counter, defaultdict
from pathlib import Path
import re
from statistics import median
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from sklearn.cluster import AgglomerativeClustering
from sklearn.metrics import silhouette_score

from .config import ResolvedModels
from .llm import EmbeddingClient, JSONLLMClient
from .prompts import (
    INSIGHTS_SYSTEM_PROMPT,
    build_synthesis_system_prompt,
    format_clusters_for_synthesis,
)
from .repository import ScriptIntelRepository
from .schemas import (
    ClusterInputSummary,
    ClusterMemberExample,
    CreatorProfile,
    DIMENSIONS,
    DimensionLiteral,
    DimensionSynthesisLLM,
    DiscoveredPattern,
    PILLARS,
    PatternRun,
    ReelDissection,
    SourceReel,
)

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_OUTER_MD_FENCE_RE = re.compile(r"^\s*```(?:markdown|md)?\s*\n(.*?)\n\s*```\s*$", re.DOTALL | re.IGNORECASE)
_LEADING_INSIGHTS_HEADING_RE = re.compile(r"^\s*#{1,3}\s*insights_markdown\s*\n+", re.IGNORECASE)


def _clean_insights_markdown(text: str) -> str:
    cleaned = (text or "").strip()
    match = _OUTER_MD_FENCE_RE.match(cleaned)
    if match:
        cleaned = match.group(1).strip()
    cleaned = _LEADING_INSIGHTS_HEADING_RE.sub("", cleaned).strip()
    return cleaned


def _slugify(name: str) -> str:
    return _SLUG_RE.sub("-", name.lower()).strip("-") or "pattern"


def _percentile(values: Sequence[float], q: float) -> Optional[float]:
    if not values:
        return None
    return round(float(np.percentile(np.asarray(values, dtype=float), q)), 3)


def _mean_or_none(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    return round(float(np.mean(np.asarray(values, dtype=float))), 2)


def _median_or_none(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    return round(float(median(values)), 3)


def build_dimension_text(dissection: ReelDissection, dimension: DimensionLiteral) -> str:
    """Build the text embedded for clustering on one independent dimension."""
    if dimension == "hook":
        return (
            f"Move: {dissection.hook_move}\n"
            f"Formula: {dissection.hook_formula}\n"
            f"Open loop: {dissection.hook_open_loop}"
        )
    if dimension == "body_framework":
        beat_seq = " -> ".join(b.role_label for b in dissection.beats)
        transitions = "; ".join(dissection.transition_mechanics)
        devices = ", ".join(dissection.storytelling_devices)
        return (
            f"Shape: {dissection.narrative_shape}\n"
            f"Beats: {beat_seq}\n"
            f"Transitions: {transitions}\n"
            f"Devices: {devices}"
        )
    return (
        f"Explicit CTA: {dissection.has_explicit_cta}\n"
        f"Move: {dissection.cta_move}\n"
        f"Formula: {dissection.cta_formula}"
    )


def _excerpt_for_dimension(dissection: ReelDissection, dimension: DimensionLiteral) -> str:
    if dimension == "hook":
        text = dissection.hook_text
    elif dimension == "cta":
        text = dissection.cta_text or dissection.cta_move
    else:
        text = dissection.narrative_shape
    return text if len(text) <= 200 else text[:197].rstrip() + "..."


def cluster_embeddings(
    vectors: Sequence[Sequence[float]],
    min_k: int = 4,
    max_k: int = 12,
) -> List[int]:
    """Cluster L2-normalized vectors using Ward linkage (spherical cosine variance).

    Minimizes cluster snowballing and guarantees every item receives a cluster ID.
    """
    n = len(vectors)
    if n == 0:
        return []
    if n == 1:
        return [0]
    if n <= 3:
        return list(range(n))

    mat = np.asarray(vectors, dtype=float)
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms = np.where(norms == 0.0, 1.0, norms)
    normed = mat / norms

    low_k = max(2, min(min_k, n - 1))
    high_k = max(low_k, min(max_k, n - 1))

    best_k = low_k
    best_score = -2.0
    best_labels: List[int] = [0] * n

    for k in range(low_k, high_k + 1):
        model = AgglomerativeClustering(n_clusters=k, metric="euclidean", linkage="ward")
        labels = model.fit_predict(normed)
        unique_count = len(set(labels.tolist()))
        if unique_count < 2 or unique_count >= n:
            continue
        score = float(silhouette_score(normed, labels, metric="cosine"))
        if score > best_score:
            best_score = score
            best_k = k
            best_labels = [int(x) for x in labels.tolist()]

    if best_score == -2.0:
        model = AgglomerativeClustering(n_clusters=best_k, metric="euclidean", linkage="ward")
        best_labels = [int(x) for x in model.fit_predict(normed).tolist()]

    # Re-index cluster IDs compactly 0..M-1 in order of first appearance
    remap: Dict[int, int] = {}
    out: List[int] = []
    for raw_id in best_labels:
        if raw_id not in remap:
            remap[raw_id] = len(remap)
        out.append(remap[raw_id])
    return out


def _choose_k_bounds(n: int, dimension: DimensionLiteral = "hook") -> Tuple[int, int]:
    if n <= 12:
        return (2, max(2, n - 2))
    if n <= 45:
        return (5, min(12, max(5, n // 2)))
    if n <= 200:
        if dimension == "cta":
            return (5, 11)
        return (8, 16)
    if dimension == "cta":
        return (6, 14)
    return (12, 24)


def _compute_pattern_stats(
    member_dissections: Sequence[ReelDissection],
    reels_by_shortcode: Dict[str, SourceReel],
) -> Dict[str, Any]:
    creators = sorted({d.creator_handle for d in member_dissections})
    outliers = [
        float(reels_by_shortcode[d.shortcode].outlier_ratio)
        for d in member_dissections
        if d.shortcode in reels_by_shortcode and reels_by_shortcode[d.shortcode].outlier_ratio is not None
    ]
    durations = [float(d.duration_seconds) for d in member_dissections if d.duration_seconds]
    wpms = [float(d.wpm) for d in member_dissections if d.wpm]
    pillar_counts = Counter(d.primary_pillar for d in member_dissections)
    pillars = [p for p, _ in pillar_counts.most_common()]

    ranked = sorted(
        member_dissections,
        key=lambda d: (
            reels_by_shortcode[d.shortcode].outlier_ratio
            if (d.shortcode in reels_by_shortcode and reels_by_shortcode[d.shortcode].outlier_ratio is not None)
            else -1.0
        ),
        reverse=True,
    )
    examples: List[str] = []
    seen_creators = set()
    for d in ranked:
        if d.creator_handle not in seen_creators:
            examples.append(d.shortcode)
            seen_creators.add(d.creator_handle)
        if len(examples) >= 5:
            break
    if len(examples) < 5:
        for d in ranked:
            if d.shortcode not in examples:
                examples.append(d.shortcode)
            if len(examples) >= 5:
                break

    return {
        "reel_count": len(member_dissections),
        "creator_count": len(creators),
        "is_creator_signature": len(creators) < 2,
        "median_outlier_ratio": _median_or_none(outliers),
        "p75_outlier_ratio": _percentile(outliers, 75),
        "avg_duration_seconds": _mean_or_none(durations),
        "avg_wpm": _mean_or_none(wpms),
        "pillars": pillars,
        "example_shortcodes": examples,
        "member_shortcodes": [d.shortcode for d in ranked],
    }


def _pick_diverse_examples(
    ranked: Sequence[ReelDissection], limit: int = 8
) -> List[ReelDissection]:
    """Select top-ranked dissections preferring distinct creators first."""
    chosen: List[ReelDissection] = []
    seen_creators = set()
    for d in ranked:
        if d.creator_handle not in seen_creators:
            chosen.append(d)
            seen_creators.add(d.creator_handle)
        if len(chosen) >= limit:
            return chosen
    chosen_scs = {d.shortcode for d in chosen}
    for d in ranked:
        if d.shortcode not in chosen_scs:
            chosen.append(d)
            chosen_scs.add(d.shortcode)
        if len(chosen) >= limit:
            break
    return chosen


def _synthesize_dimension(
    dimension: DimensionLiteral,
    dissections: Sequence[ReelDissection],
    reels_by_shortcode: Dict[str, SourceReel],
    embedding_client: EmbeddingClient,
    frontier_client: JSONLLMClient,
) -> List[DiscoveredPattern]:
    texts = [build_dimension_text(d, dimension) for d in dissections]
    vectors = embedding_client.embed_texts(texts)
    min_k, max_k = _choose_k_bounds(len(dissections), dimension=dimension)
    cluster_ids = cluster_embeddings(vectors, min_k=min_k, max_k=max_k)

    clusters_map: Dict[int, List[ReelDissection]] = defaultdict(list)
    for d, cid in zip(dissections, cluster_ids):
        clusters_map[cid].append(d)

    summaries: List[ClusterInputSummary] = []
    for cid in sorted(clusters_map.keys()):
        members = clusters_map[cid]
        ranked = sorted(
            members,
            key=lambda d: (
                reels_by_shortcode[d.shortcode].outlier_ratio
                if (d.shortcode in reels_by_shortcode and reels_by_shortcode[d.shortcode].outlier_ratio is not None)
                else -1.0
            ),
            reverse=True,
        )
        outliers = [
            float(reels_by_shortcode[d.shortcode].outlier_ratio)
            for d in members
            if d.shortcode in reels_by_shortcode and reels_by_shortcode[d.shortcode].outlier_ratio is not None
        ]
        diverse_ranked = _pick_diverse_examples(ranked, limit=8)
        examples = [
            ClusterMemberExample(
                shortcode=d.shortcode,
                creator_handle=d.creator_handle,
                outlier_ratio=reels_by_shortcode[d.shortcode].outlier_ratio
                if d.shortcode in reels_by_shortcode
                else None,
                primary_pillar=d.primary_pillar,
                observation_text=build_dimension_text(d, dimension),
                excerpt=_excerpt_for_dimension(d, dimension),
                beat_sequence=[b.role_label for b in d.beats] if dimension == "body_framework" else [],
            )
            for d in diverse_ranked
        ]
        summaries.append(
            ClusterInputSummary(
                cluster_id=cid,
                reel_count=len(members),
                creator_count=len({d.creator_handle for d in members}),
                median_outlier_ratio=_median_or_none(outliers),
                examples=examples,
            )
        )

    valid_cids = set(clusters_map.keys())
    synth = frontier_client.complete_json(
        system_prompt=build_synthesis_system_prompt(dimension),
        user_prompt=format_clusters_for_synthesis(dimension, summaries),
        response_model=DimensionSynthesisLLM,
    )

    # Zero-dropped-reels invariant: map source_cluster_ids deterministically in Python.
    claimed_cids = set()
    patterns: List[DiscoveredPattern] = []
    for pat in synth.patterns:
        unique_cids = []
        for cid in pat.source_cluster_ids:
            if cid in valid_cids and cid not in claimed_cids:
                unique_cids.append(cid)
                claimed_cids.add(cid)
        if not unique_cids:
            continue
        members: List[ReelDissection] = []
        for cid in unique_cids:
            members.extend(clusters_map[cid])
        stats = _compute_pattern_stats(members, reels_by_shortcode)
        patterns.append(
            DiscoveredPattern(
                dimension=dimension,
                name=pat.name.strip(),
                slug=_slugify(pat.name),
                description=pat.description.strip(),
                template=pat.template.strip(),
                beat_blueprint=[b.strip() for b in pat.beat_blueprint if b.strip()],
                when_to_use=pat.when_to_use.strip(),
                **stats,
            )
        )

    leftover_cids = sorted(valid_cids - claimed_cids)
    if leftover_cids:
        leftover_members: List[ReelDissection] = []
        for cid in leftover_cids:
            leftover_members.extend(clusters_map[cid])
        stats = _compute_pattern_stats(leftover_members, reels_by_shortcode)
        patterns.append(
            DiscoveredPattern(
                dimension=dimension,
                name="Unclustered",
                slug="unclustered",
                description=f"Cluster(s) {leftover_cids} were not assigned by the synthesis step and were preserved visibly.",
                template="(Review individual reels to determine whether this is a distinct pattern.)",
                beat_blueprint=[],
                when_to_use="Manual review",
                **stats,
            )
        )

    # Sort multi-creator patterns first, then by median outlier ratio DESC, then reel count DESC
    patterns.sort(
        key=lambda p: (
            0 if p.is_creator_signature else 1,
            p.median_outlier_ratio if p.median_outlier_ratio is not None else -1.0,
            p.reel_count,
        ),
        reverse=True,
    )
    return patterns


def compute_corpus_summary_stats(
    dissections: Sequence[ReelDissection],
    reels_by_shortcode: Dict[str, SourceReel],
) -> Dict[str, Any]:
    """Compare top-quartile outlier reels vs the rest on deterministic metrics."""
    def _group_stats(items: Sequence[ReelDissection]) -> Dict[str, Any]:
        if not items:
            return {}
        return {
            "count": len(items),
            "median_outlier_ratio": _median_or_none(
                [
                    float(reels_by_shortcode[d.shortcode].outlier_ratio)
                    for d in items
                    if d.shortcode in reels_by_shortcode and reels_by_shortcode[d.shortcode].outlier_ratio is not None
                ]
            ),
            "avg_duration_seconds": _mean_or_none([d.duration_seconds for d in items if d.duration_seconds]),
            "avg_wpm": _mean_or_none([d.wpm for d in items if d.wpm]),
            "avg_hook_seconds": _mean_or_none([d.hook_seconds for d in items if d.hook_seconds is not None]),
            "avg_first_turn_seconds": _mean_or_none(
                [d.first_turn_seconds for d in items if d.first_turn_seconds is not None]
            ),
            "avg_pause_ratio": _mean_or_none([d.pause_ratio for d in items if d.pause_ratio is not None]),
            "explicit_cta_rate": round(
                sum(1 for d in items if d.has_explicit_cta) / len(items), 3
            ),
        }

    ranked = sorted(
        dissections,
        key=lambda d: (
            float(reels_by_shortcode[d.shortcode].outlier_ratio)
            if (d.shortcode in reels_by_shortcode and reels_by_shortcode[d.shortcode].outlier_ratio is not None)
            else -1.0
        ),
        reverse=True,
    )
    q_size = max(1, len(ranked) // 4)
    top_q = ranked[:q_size]
    rest = ranked[q_size:]

    pillar_counts = Counter(d.primary_pillar for d in dissections)
    delivery_counts = Counter(d.delivery_style for d in dissections)

    return {
        "overall": _group_stats(dissections),
        "top_quartile": _group_stats(top_q),
        "remaining": _group_stats(rest),
        "pillar_distribution": {p: pillar_counts.get(p, 0) for p in PILLARS},
        "delivery_distribution": dict(delivery_counts.most_common()),
    }


def render_playbook_markdown(
    run: PatternRun,
    patterns: Sequence[DiscoveredPattern],
    dissections_by_shortcode: Dict[str, ReelDissection],
    reels_by_shortcode: Dict[str, SourceReel],
    creator_profiles: Optional[Sequence[CreatorProfile]] = None,
) -> str:
    """Render a human-readable Markdown playbook for inspecting discovered patterns."""
    lines: List[str] = [
        f"# Script Intelligence Playbook ({run.scope})",
        "",
        f"- **Run ID:** `{run.id or 'unsaved'}`",
        f"- **Analyzed:** {run.reel_count} reels across {run.creator_count} distinct creators",
        f"- **Models:** cheap=`{run.cheap_model}` · embedding=`{run.embedding_model}` · frontier=`{run.frontier_model}`",
        "",
        "## Corpus Summary & Empirical Stats",
        "",
    ]

    overall = run.summary_stats.get("overall", {})
    top_q = run.summary_stats.get("top_quartile", {})
    rest = run.summary_stats.get("remaining", {})
    lines.extend(
        [
            "| Metric | Overall | Top Quartile | Remaining |",
            "|---|---|---|---|",
            f"| Reels | {overall.get('count', '-')} | {top_q.get('count', '-')} | {rest.get('count', '-')} |",
            f"| Median Outlier | {overall.get('median_outlier_ratio', '-')}x | {top_q.get('median_outlier_ratio', '-')}x | {rest.get('median_outlier_ratio', '-')}x |",
            f"| Avg Duration (s) | {overall.get('avg_duration_seconds', '-')} | {top_q.get('avg_duration_seconds', '-')} | {rest.get('avg_duration_seconds', '-')} |",
            f"| Avg WPM | {overall.get('avg_wpm', '-')} | {top_q.get('avg_wpm', '-')} | {rest.get('avg_wpm', '-')} |",
            f"| Avg Hook (s) | {overall.get('avg_hook_seconds', '-')} | {top_q.get('avg_hook_seconds', '-')} | {rest.get('avg_hook_seconds', '-')} |",
            f"| Avg First Turn (s) | {overall.get('avg_first_turn_seconds', '-')} | {top_q.get('avg_first_turn_seconds', '-')} | {rest.get('avg_first_turn_seconds', '-')} |",
            f"| Avg Pause Ratio | {overall.get('avg_pause_ratio', '-')} | {top_q.get('avg_pause_ratio', '-')} | {rest.get('avg_pause_ratio', '-')} |",
            f"| Explicit CTA Rate | {overall.get('explicit_cta_rate', '-')} | {top_q.get('explicit_cta_rate', '-')} | {rest.get('explicit_cta_rate', '-')} |",
            "",
            "### Pillar Distribution",
            "",
        ]
    )
    pillar_dist = run.summary_stats.get("pillar_distribution", {})
    for pillar, count in pillar_dist.items():
        lines.append(f"- **{pillar}**: {count}")

    lines.extend(["", "### Delivery Style Distribution", ""])
    for style, count in run.summary_stats.get("delivery_distribution", {}).items():
        lines.append(f"- **{style}**: {count}")

    dim_titles = {
        "hook": "Discovered Hook Structures",
        "body_framework": "Discovered Body / Storytelling Frameworks",
        "cta": "Discovered CTA / Ending Patterns",
    }

    for dim in DIMENSIONS:
        dim_pats = [p for p in patterns if p.dimension == dim]
        cross_creator = [p for p in dim_pats if not p.is_creator_signature]
        signatures = [p for p in dim_pats if p.is_creator_signature]

        lines.extend(["", f"## {dim_titles[dim]}", ""])
        if not cross_creator:
            lines.append("_No multi-creator patterns found in this sample._")
        for p in cross_creator:
            outlier_str = f"{p.median_outlier_ratio}x" if p.median_outlier_ratio is not None else "n/a"
            lines.extend(
                [
                    f"### {p.name}",
                    f"- **Reels / Creators:** {p.reel_count} reels · {p.creator_count} creators | **Median Outlier:** {outlier_str} | **Avg Dur:** {p.avg_duration_seconds or '-'}s | **Avg WPM:** {p.avg_wpm or '-'}",
                    f"- **Pillars:** {', '.join(p.pillars) if p.pillars else 'none'}",
                    f"- **Description:** {p.description}",
                    f"- **Template:** `{p.template}`",
                ]
            )
            if p.beat_blueprint:
                lines.append(f"- **Blueprint:** {' → '.join(p.beat_blueprint)}")
            if p.when_to_use:
                lines.append(f"- **When to use:** {p.when_to_use}")
            ex_lines = []
            for sc in p.example_shortcodes[:3]:
                d = dissections_by_shortcode.get(sc)
                r = reels_by_shortcode.get(sc)
                if d:
                    out_lbl = f"{r.outlier_ratio:.1f}x" if (r and r.outlier_ratio is not None) else "n/a"
                    ex_lines.append(f"`@{d.creator_handle}/{sc}` ({out_lbl})")
            if ex_lines:
                lines.append(f"- **Examples:** {', '.join(ex_lines)}")
            lines.append("")

        if signatures:
            lines.extend([f"### Creator Signatures ({dim}, 1 creator)", ""])
            for p in signatures:
                outlier_str = f"{p.median_outlier_ratio}x" if p.median_outlier_ratio is not None else "n/a"
                lines.append(
                    f"- **{p.name}** ({p.reel_count} reel, {outlier_str}): {p.description} — Template: `{p.template}`"
                )

    if creator_profiles:
        by_pillar: Dict[str, List[CreatorProfile]] = defaultdict(list)
        for cp in creator_profiles:
            by_pillar[cp.primary_pillar].append(cp)

        lines.extend(
            [
                "",
                "## Creator & Pillar Coverage Scorecard",
                "",
                "| Pillar | Creators | Status | Top Reference Creators |",
                "|---|---:|---|---|",
            ]
        )
        for pillar in PILLARS:
            c_items = sorted(
                by_pillar.get(pillar, []),
                key=lambda c: -(c.top_outlier_ratio if c.top_outlier_ratio is not None else -1.0),
            )
            cnt = len(c_items)
            if pillar == "other":
                status = "Misc"
            elif cnt >= 10:
                status = "Strong"
            elif cnt >= 5:
                status = "Thin"
            else:
                status = "**GAP**"
            top_names = ", ".join(f"`@{c.creator_handle}`" for c in c_items[:4]) or "—"
            lines.append(f"| `{pillar}` | {cnt} | {status} | {top_names} |")
        lines.append("")

    if run.insights_markdown.strip():
        lines.extend(["", "## Frontier Strategy Insights & Playbook", "", _clean_insights_markdown(run.insights_markdown), ""])

    return "\n".join(lines) + "\n"


def discover_patterns(
    dissections: Sequence[ReelDissection],
    reels_by_shortcode: Dict[str, SourceReel],
    embedding_client: EmbeddingClient,
    frontier_client: JSONLLMClient,
    repo: ScriptIntelRepository,
    scope: str,
    model_names: ResolvedModels,
    report_dir: Path,
    creator_profiles: Optional[Sequence[CreatorProfile]] = None,
) -> Tuple[PatternRun, List[DiscoveredPattern], Path]:
    """Run full Stage 2 pattern discovery across hook, body_framework, and cta."""
    if not dissections:
        raise ValueError("No dissections available to run pattern discovery")

    all_patterns: List[DiscoveredPattern] = []
    for dim in DIMENSIONS:
        dim_patterns = _synthesize_dimension(
            dimension=dim,
            dissections=dissections,
            reels_by_shortcode=reels_by_shortcode,
            embedding_client=embedding_client,
            frontier_client=frontier_client,
        )
        all_patterns.extend(dim_patterns)

    summary_stats = compute_corpus_summary_stats(dissections, reels_by_shortcode)
    creator_count = len({d.creator_handle for d in dissections})

    compact_patterns_for_insights = [
        {
            "dimension": p.dimension,
            "name": p.name,
            "is_creator_signature": p.is_creator_signature,
            "reel_count": p.reel_count,
            "creator_count": p.creator_count,
            "median_outlier_ratio": p.median_outlier_ratio,
            "avg_duration_seconds": p.avg_duration_seconds,
            "avg_wpm": p.avg_wpm,
            "pillars": p.pillars,
            "template": p.template,
            "beat_blueprint": p.beat_blueprint,
            "when_to_use": p.when_to_use,
        }
        for p in all_patterns
    ]

    import json

    insights_user_prompt = (
        f"Scope: {scope} ({len(dissections)} reels across {creator_count} distinct creators)\n\n"
        f"Corpus Stats:\n{json.dumps(summary_stats, indent=2)}\n\n"
        f"Discovered Patterns:\n{json.dumps(compact_patterns_for_insights, indent=2)}"
    )
    insights_markdown = _clean_insights_markdown(
        frontier_client.complete_text(
            system_prompt=INSIGHTS_SYSTEM_PROMPT,
            user_prompt=insights_user_prompt,
        )
    )

    run = PatternRun(
        scope=scope,
        reel_count=len(dissections),
        creator_count=creator_count,
        cheap_model=model_names.cheap.label,
        embedding_model=model_names.embedding.label,
        frontier_model=model_names.frontier.label,
        insights_markdown=insights_markdown,
        summary_stats=summary_stats,
    )
    saved_run, saved_patterns = repo.save_pattern_run(run, all_patterns)

    dissections_by_sc = {d.shortcode: d for d in dissections}
    markdown = render_playbook_markdown(
        saved_run,
        saved_patterns,
        dissections_by_sc,
        reels_by_shortcode,
        creator_profiles=creator_profiles,
    )
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"playbook_{scope}.md"
    report_path.write_text(markdown, encoding="utf-8")

    return saved_run, saved_patterns, report_path
