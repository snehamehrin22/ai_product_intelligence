"""Hybrid RAG indexing & retrieval: tone backfill, pattern links, co-occurrence, pgvector."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from statistics import median
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .llm import EmbeddingClient, JSONLLMClient
from .prompts import TONE_BACKFILL_SYSTEM_PROMPT
from .repository import ScriptIntelRepository
from .schemas import (
    DIMENSIONS,
    DiscoveredPattern,
    MatchedPattern,
    MatchedReferenceReel,
    PatternRun,
    RAGContextBundle,
    ReelDissection,
    SourceReel,
    ToneBackfillBatchLLM,
    VoiceSample,
)


def _format_backfill_batch(items: Sequence[ReelDissection]) -> str:
    payload = [
        {
            "shortcode": d.shortcode,
            "creator_handle": d.creator_handle,
            "primary_pillar": d.primary_pillar,
            "delivery_style": d.delivery_style,
            "hook_move": d.hook_move,
            "narrative_shape": d.narrative_shape,
            "cta_move": d.cta_move,
            "tone_notes": d.tone_notes,
            "has_explicit_cta": d.has_explicit_cta,
        }
        for d in items
    ]
    return f"Classify all {len(payload)} reels:\n" + json.dumps(payload, indent=2)


def backfill_tone_and_goal(
    dissections: Sequence[ReelDissection],
    llm: JSONLLMClient,
    repo: ScriptIntelRepository,
    batch_size: int = 20,
    concurrency: int = 8,
    force: bool = False,
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> Tuple[Dict[str, Tuple[str, str]], List[str]]:
    """Classify missing `tone_mode` and `goal` in batches and persist to Supabase."""
    todo = [
        d for d in dissections if force or not d.tone_mode or not d.goal
    ]
    assigned: Dict[str, Tuple[str, str]] = {
        d.shortcode: (d.tone_mode, d.goal)
        for d in dissections
        if d.tone_mode and d.goal and not force
    }
    if not todo:
        return assigned, []

    batches = [todo[i : i + batch_size] for i in range(0, len(todo), batch_size)]
    errors: List[str] = []

    def _run_batch(batch: Sequence[ReelDissection]) -> List[Tuple[str, Dict[str, Any]]]:
        valid_scs = {d.shortcode for d in batch}
        resp = llm.complete_json(
            system_prompt=TONE_BACKFILL_SYSTEM_PROMPT,
            user_prompt=_format_backfill_batch(batch),
            response_model=ToneBackfillBatchLLM,
        )
        updates: List[Tuple[str, Dict[str, Any]]] = []
        for item in resp.items:
            if item.shortcode in valid_scs:
                updates.append(
                    (item.shortcode, {"tone_mode": item.tone_mode, "goal": item.goal})
                )
        return updates

    all_updates: List[Tuple[str, Dict[str, Any]]] = []
    workers = max(1, min(concurrency, len(batches)))
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        future_map = {pool.submit(_run_batch, b): idx for idx, b in enumerate(batches)}
        for fut in as_completed(future_map):
            try:
                batch_updates = fut.result()
                all_updates.extend(batch_updates)
                for sc, fields in batch_updates:
                    assigned[sc] = (fields["tone_mode"], fields["goal"])
            except Exception as exc:
                errors.append(f"batch {future_map[fut]}: {exc}")
            done += 1
            if on_progress is not None:
                on_progress(done, len(batches))

    if all_updates:
        repo.update_dissection_rag_fields(all_updates)

    return assigned, errors


def _qualifying_labels(counter: Counter, total: int, exclude: set = frozenset()) -> List[str]:
    if total <= 0:
        return []
    out: List[str] = []
    for label, count in counter.most_common():
        if not label or label in exclude:
            continue
        if count >= 3 or (count / total) >= 0.15:
            out.append(label)
    if not out:
        for label, _ in counter.most_common(1):
            if label and label not in exclude:
                out.append(label)
    return out


def compute_pattern_links_and_cooccurrence(
    patterns: Sequence[DiscoveredPattern],
    dissections: Sequence[ReelDissection],
    reels_by_shortcode: Dict[str, SourceReel],
    tone_goal_map: Dict[str, Tuple[str, str]],
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """Build dissection FK updates and pattern RAG metadata + co-occurrence."""
    dissections_by_sc = {d.shortcode: d for d in dissections}
    pattern_by_id = {p.id: p for p in patterns if p.id}

    sc_to_pat: Dict[str, Dict[str, str]] = defaultdict(dict)
    fk_updates: Dict[str, Dict[str, Any]] = defaultdict(dict)
    fk_col = {
        "hook": "hook_pattern_id",
        "body_framework": "body_pattern_id",
        "cta": "cta_pattern_id",
    }

    for p in patterns:
        if not p.id:
            continue
        col = fk_col[p.dimension]
        for sc in p.member_shortcodes:
            if sc in dissections_by_sc:
                sc_to_pat[sc][p.dimension] = p.id
                fk_updates[sc][col] = p.id

    pattern_updates: Dict[str, Dict[str, Any]] = {}
    for p in patterns:
        if not p.id:
            continue
        members = [dissections_by_sc[sc] for sc in p.member_shortcodes if sc in dissections_by_sc]
        n = len(members)
        tone_counts: Counter = Counter()
        goal_counts: Counter = Counter()
        delivery_counts: Counter = Counter()

        for d in members:
            tm = tone_goal_map.get(d.shortcode, (d.tone_mode, d.goal))[0] or d.tone_mode
            gl = tone_goal_map.get(d.shortcode, (d.tone_mode, d.goal))[1] or d.goal
            if tm:
                tone_counts[tm] += 1
            if gl:
                goal_counts[gl] += 1
            if d.delivery_style and d.delivery_style != "unclear":
                delivery_counts[d.delivery_style] += 1

        paired: Dict[str, List[Dict[str, Any]]] = {}
        for other_dim in DIMENSIONS:
            if other_dim == p.dimension:
                continue
            pair_outliers: Dict[str, List[float]] = defaultdict(list)
            pair_counts: Counter = Counter()
            for sc in p.member_shortcodes:
                other_id = sc_to_pat.get(sc, {}).get(other_dim)
                if not other_id:
                    continue
                pair_counts[other_id] += 1
                reel = reels_by_shortcode.get(sc)
                if reel and reel.outlier_ratio is not None:
                    pair_outliers[other_id].append(float(reel.outlier_ratio))
            top_pairs: List[Dict[str, Any]] = []
            for other_id, cnt in pair_counts.most_common(3):
                other_pat = pattern_by_id.get(other_id)
                if not other_pat:
                    continue
                outs = pair_outliers.get(other_id, [])
                top_pairs.append(
                    {
                        "id": other_id,
                        "slug": other_pat.slug,
                        "name": other_pat.name,
                        "count": cnt,
                        "median_outlier_ratio": round(float(median(outs)), 3) if outs else None,
                    }
                )
            paired[other_dim] = top_pairs

        pattern_updates[p.id] = {
            "tone_modes": _qualifying_labels(tone_counts, n),
            "delivery_styles": _qualifying_labels(delivery_counts, n, exclude=frozenset({"unclear"})),
            "goals": _qualifying_labels(goal_counts, n),
            "best_paired_with": paired,
        }

    return dict(fk_updates), pattern_updates


def build_pattern_embed_text(pattern: DiscoveredPattern, meta: Optional[Dict[str, Any]] = None) -> str:
    tone_modes = (meta or {}).get("tone_modes", pattern.tone_modes)
    deliveries = (meta or {}).get("delivery_styles", pattern.delivery_styles)
    blueprint = " -> ".join(pattern.beat_blueprint)
    return (
        f"Dimension: {pattern.dimension}\n"
        f"Name: {pattern.name}\n"
        f"Description: {pattern.description}\n"
        f"Template: {pattern.template}\n"
        f"Blueprint: {blueprint}\n"
        f"When to use: {pattern.when_to_use}\n"
        f"Pillars: {', '.join(pattern.pillars)}\n"
        f"Tone modes: {', '.join(tone_modes)}\n"
        f"Delivery styles: {', '.join(deliveries)}"
    )


def build_dissection_embed_text(
    dissection: ReelDissection,
    tone_mode: Optional[str] = None,
    goal: Optional[str] = None,
) -> str:
    tm = tone_mode or dissection.tone_mode or ""
    gl = goal or dissection.goal or ""
    devices = ", ".join(dissection.storytelling_devices)
    return (
        f"Pillar: {dissection.primary_pillar} {dissection.secondary_pillar or ''}\n"
        f"Tone mode: {tm} | Goal: {gl} | Delivery: {dissection.delivery_style}\n"
        f"Hook: {dissection.hook_move} ({dissection.hook_text[:180]})\n"
        f"Narrative shape: {dissection.narrative_shape}\n"
        f"Thesis: {dissection.thesis}\n"
        f"Devices: {devices}\n"
        f"CTA: {dissection.cta_move}\n"
        f"Tone notes: {dissection.tone_notes}"
    )


def build_voice_sample_embed_text(sample: VoiceSample) -> str:
    return (
        f"Title: {sample.title}\n"
        f"Pillar: {sample.pillar} | Tone mode: {sample.tone_mode or ''} | Delivery: {sample.delivery_style}\n"
        f"Notes: {sample.voice_notes}\n"
        f"Script:\n{sample.approved_script[:1200]}"
    )


def index_rag_data(
    run: PatternRun,
    patterns: Sequence[DiscoveredPattern],
    dissections: Sequence[ReelDissection],
    reels_by_shortcode: Dict[str, SourceReel],
    voice_samples: Sequence[VoiceSample],
    llm: JSONLLMClient,
    embedding_client: EmbeddingClient,
    repo: ScriptIntelRepository,
    force_backfill: bool = False,
    on_status: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Full Hybrid RAG index pass: tone/goal backfill -> FK links & co-occurrence -> embeddings."""
    def _log(msg: str) -> None:
        if on_status:
            on_status(msg)

    _log(f"Backfilling tone_mode & goal for up to {len(dissections)} dissections...")
    tone_goal_map, backfill_errors = backfill_tone_and_goal(
        dissections=dissections,
        llm=llm,
        repo=repo,
        force=force_backfill,
        on_progress=lambda done, total: _log(f"  Backfill batch {done}/{total}")
        if (done % 5 == 0 or done == total)
        else None,
    )
    _log(f"Tone/goal ready for {len(tone_goal_map)} reels (errors={len(backfill_errors)}).")

    _log("Linking patterns <-> reels and computing empirical co-occurrence...")
    fk_updates, pattern_meta = compute_pattern_links_and_cooccurrence(
        patterns=patterns,
        dissections=dissections,
        reels_by_shortcode=reels_by_shortcode,
        tone_goal_map=tone_goal_map,
    )

    _log(f"Embedding {len(patterns)} patterns...")
    pat_list = [p for p in patterns if p.id]
    pat_texts = [build_pattern_embed_text(p, pattern_meta.get(p.id or "")) for p in pat_list]
    pat_vecs = embedding_client.embed_texts(pat_texts)
    for p, vec in zip(pat_list, pat_vecs):
        assert p.id is not None
        fields = dict(pattern_meta.get(p.id, {}))
        fields["embedding"] = vec
        repo.update_pattern_rag_fields(p.id, fields)

    _log(f"Embedding {len(dissections)} reel dissections...")
    dis_texts = [
        build_dissection_embed_text(
            d,
            tone_mode=tone_goal_map.get(d.shortcode, (d.tone_mode, d.goal))[0],
            goal=tone_goal_map.get(d.shortcode, (d.tone_mode, d.goal))[1],
        )
        for d in dissections
    ]
    dis_vecs = embedding_client.embed_texts(dis_texts)
    dis_updates: List[Tuple[str, Dict[str, Any]]] = []
    for d, vec in zip(dissections, dis_vecs):
        fields: Dict[str, Any] = {"embedding": vec}
        fields.update(fk_updates.get(d.shortcode, {}))
        dis_updates.append((d.shortcode, fields))
    repo.update_dissection_rag_fields(dis_updates)

    _log(f"Embedding {len(voice_samples)} voice samples...")
    if voice_samples:
        sample_texts = [build_voice_sample_embed_text(s) for s in voice_samples]
        sample_vecs = embedding_client.embed_texts(sample_texts)
        for s, vec in zip(voice_samples, sample_vecs):
            repo.update_voice_sample_embedding(s.sample_key, vec)

    return {
        "run_id": run.id,
        "patterns_indexed": len(pat_list),
        "dissections_indexed": len(dissections),
        "voice_samples_indexed": len(voice_samples),
        "backfill_errors": backfill_errors,
    }


def _match_patterns_with_fallback(
    repo: ScriptIntelRepository,
    query_vec: Sequence[float],
    run_id: str,
    dimension: str,
    pillar: Optional[str],
    tone_mode: Optional[str],
    top_k: int,
    notes: List[str],
) -> List[MatchedPattern]:
    hits = repo.match_script_patterns(
        query_embedding=query_vec,
        run_id=run_id,
        dimension=dimension,
        pillar=pillar,
        tone_mode=tone_mode,
        match_count=top_k,
    )
    if len(hits) >= min(2, top_k) or (pillar is None and tone_mode is None):
        return hits

    if pillar and tone_mode:
        hits = repo.match_script_patterns(
            query_embedding=query_vec,
            run_id=run_id,
            dimension=dimension,
            pillar=None,
            tone_mode=tone_mode,
            match_count=top_k,
        )
        if len(hits) >= min(2, top_k):
            notes.append(f"{dimension}: relaxed pillar filter to match tone_mode={tone_mode}")
            return hits

    hits = repo.match_script_patterns(
        query_embedding=query_vec,
        run_id=run_id,
        dimension=dimension,
        pillar=None,
        tone_mode=None,
        match_count=top_k,
    )
    notes.append(f"{dimension}: relaxed filters to corpus-wide semantic match")
    return hits


def _match_reels_with_fallback(
    repo: ScriptIntelRepository,
    query_vec: Sequence[float],
    pillar: Optional[str],
    tone_mode: Optional[str],
    delivery_style: Optional[str],
    top_k: int,
    notes: List[str],
) -> List[MatchedReferenceReel]:
    hits = repo.match_reference_reels(
        query_embedding=query_vec,
        pillar=pillar,
        tone_mode=tone_mode,
        delivery_style=delivery_style,
        min_outlier=1.5,
        match_count=top_k,
    )
    if len(hits) >= min(2, top_k):
        return hits

    if delivery_style:
        hits = repo.match_reference_reels(
            query_embedding=query_vec,
            pillar=pillar,
            tone_mode=tone_mode,
            delivery_style=None,
            min_outlier=1.5,
            match_count=top_k,
        )
        if len(hits) >= min(2, top_k):
            notes.append("reference_reels: relaxed delivery_style filter")
            return hits

    if pillar and tone_mode:
        hits = repo.match_reference_reels(
            query_embedding=query_vec,
            pillar=pillar,
            tone_mode=None,
            delivery_style=None,
            min_outlier=1.2,
            match_count=top_k,
        )
        if len(hits) >= min(2, top_k):
            notes.append("reference_reels: relaxed tone_mode filter")
            return hits

    hits = repo.match_reference_reels(
        query_embedding=query_vec,
        pillar=None,
        tone_mode=tone_mode,
        delivery_style=None,
        min_outlier=1.2,
        match_count=top_k,
    )
    notes.append("reference_reels: relaxed pillar filter")
    return hits


def retrieve_script_rag(
    query_text: str,
    repo: ScriptIntelRepository,
    embedding_client: EmbeddingClient,
    pillar: Optional[str] = None,
    tone_mode: Optional[str] = None,
    delivery_style: Optional[str] = None,
    top_k: int = 4,
    profile_slug: str = "sneha",
) -> RAGContextBundle:
    """Retrieve a complete Hybrid RAG bundle (patterns + outlier reels + Voice OS)."""
    latest = repo.get_latest_pattern_run()
    if not latest:
        raise RuntimeError("No pattern run found in Supabase; run discovery first.")
    run, _ = latest
    assert run.id is not None

    search_text = query_text.strip()
    if pillar:
        search_text = f"Pillar: {pillar}. {search_text}"
    if tone_mode:
        search_text = f"Tone mode: {tone_mode}. {search_text}"
    query_vec = embedding_client.embed_texts([search_text])[0]

    notes: List[str] = []
    hooks = _match_patterns_with_fallback(
        repo, query_vec, run.id, "hook", pillar, tone_mode, top_k, notes
    )
    bodies = _match_patterns_with_fallback(
        repo, query_vec, run.id, "body_framework", pillar, tone_mode, top_k, notes
    )
    ctas = _match_patterns_with_fallback(
        repo, query_vec, run.id, "cta", pillar, tone_mode, min(3, top_k), notes
    )
    ref_reels = _match_reels_with_fallback(
        repo, query_vec, pillar, tone_mode, delivery_style, min(4, top_k), notes
    )
    voice_samples = repo.match_voice_samples(
        query_embedding=query_vec,
        profile_slug=profile_slug,
        pillar=pillar,
        tone_mode=tone_mode,
        match_count=3,
    )
    voice_profile = repo.get_voice_profile(slug=profile_slug)

    return RAGContextBundle(
        query=query_text,
        pillar=pillar,
        tone_mode=tone_mode,
        delivery_style=delivery_style,
        run_id=run.id,
        hooks=hooks,
        body_frameworks=bodies,
        ctas=ctas,
        reference_reels=ref_reels,
        voice_samples=voice_samples,
        voice_profile=voice_profile,
        notes=notes,
    )


def render_rag_bundle_markdown(bundle: RAGContextBundle) -> str:
    """Render a Hybrid RAG bundle as clean Markdown ready for Claude or inspection."""
    lines: List[str] = [
        "# Hybrid RAG Script Context",
        "",
        f"- **Filters:** pillar=`{bundle.pillar or 'any'}` · tone_mode=`{bundle.tone_mode or 'any'}` · delivery=`{bundle.delivery_style or 'any'}`",
        f"- **Run ID:** `{bundle.run_id}`",
    ]
    if bundle.notes:
        lines.append(f"- **Fallback notes:** {'; '.join(bundle.notes)}")

    if bundle.voice_profile:
        vp = bundle.voice_profile
        lines.extend(["", "## Voice OS", f"- **{vp.display_name}:** {vp.speaking_style.audience_stance}"])
        if bundle.tone_mode and bundle.tone_mode in vp.tone_modes:
            tm = vp.tone_modes[bundle.tone_mode]
            lines.append(
                f"- **Selected Tone (`{bundle.tone_mode}`):** {tm.sound} ({tm.target_wpm})"
            )
        if bundle.pillar and bundle.pillar in vp.pillar_registers:
            pr = vp.pillar_registers[bundle.pillar]
            lines.append(f"- **Selected Pillar (`{bundle.pillar}`):** {pr.goal} — {pr.opening_style}")
        lines.append(f"- **Banned phrases:** {', '.join(vp.banned_phrases[:12])}")

    def _fmt_patterns(title: str, items: Sequence[MatchedPattern]) -> None:
        lines.extend(["", f"## {title}", ""])
        if not items:
            lines.append("_None found._")
            return
        for p in items:
            out_str = f"{p.median_outlier_ratio:.2f}x" if p.median_outlier_ratio is not None else "n/a"
            lines.append(
                f"### {p.name} (`{p.slug}` · score `{p.hybrid_score:.2f}` · sim `{p.similarity:.2f}` · {out_str} · {p.creator_count} creators)"
            )
            lines.append(f"- **Template:** `{p.template}`")
            if p.beat_blueprint:
                lines.append(f"- **Blueprint:** {' → '.join(p.beat_blueprint)}")
            if p.tone_modes:
                lines.append(f"- **Tone modes:** {', '.join(p.tone_modes)}")
            if p.best_paired_with:
                pairs_txt = []
                for odim, plist in p.best_paired_with.items():
                    if plist:
                        top = ", ".join(f"{x['name']} ({x['count']}x)" for x in plist[:2])
                        pairs_txt.append(f"{odim}: {top}")
                if pairs_txt:
                    lines.append(f"- **Best paired with:** {' | '.join(pairs_txt)}")
            lines.append("")

    _fmt_patterns("Matched Hook Patterns", bundle.hooks)
    _fmt_patterns("Matched Body Frameworks", bundle.body_frameworks)
    _fmt_patterns("Matched CTA / Ending Patterns", bundle.ctas)

    lines.extend(["## Matched High-Outlier Reference Reels", ""])
    for r in bundle.reference_reels:
        out_str = f"{r.outlier_ratio:.1f}x" if r.outlier_ratio is not None else "n/a"
        lines.append(
            f"- **`@{r.creator_handle}/{r.shortcode}`** ({out_str}, `{r.primary_pillar}`, `{r.tone_mode or '-'}`, `{r.delivery_style}`, {r.wpm or '-'} WPM, score `{r.hybrid_score:.2f}`)"
        )
        lines.append(f"  - *Hook:* \"{r.hook_text}\"")
        lines.append(f"  - *Shape:* {r.narrative_shape}")

    lines.extend(["", "## Closest Voice OS Samples", ""])
    for s in bundle.voice_samples:
        lines.append(
            f"- **{s.title}** (`{s.sample_key}`, `{s.pillar}`, `{s.tone_mode or '-'}`, sim `{s.similarity:.2f}`)"
        )
        lines.append(f"  - *Notes:* {s.voice_notes}")

    return "\n".join(lines) + "\n"
