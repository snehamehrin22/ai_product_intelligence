"""CLI entry point for Script Intelligence pattern discovery."""

import argparse
from pathlib import Path
import sys
from typing import Optional

from .config import available_providers, get_settings, resolve_model_config
from .discover import discover_patterns
from .dissect import filter_dissectable_reels, run_dissection_batch, select_pilot_reels
from .llm import build_clients
from .profiles import build_creator_profiles, write_creators_scorecard
from .rag import index_rag_data, render_rag_bundle_markdown, retrieve_script_rag
from .repository import SupabaseScriptIntelRepository
from .voice import (
    build_voice_prompt_block,
    default_sneha_voice_profile,
    default_sneha_voice_samples,
    load_voice_os,
    save_voice_os_files,
)

_DEFAULT_REPORT_DIR = Path(__file__).resolve().parents[2] / "reports"
_DEFAULT_VOICE_DIR = Path(__file__).resolve().parents[2] / "voice"


def _progress_printer(prefix: str):
    def _cb(completed: int, total: int, succeeded: int, failed: int) -> None:
        print(
            f"{prefix} Progress: {completed}/{total} (succeeded={succeeded}, failed={failed})",
            flush=True,
        )

    return _cb


def _build_repo():
    settings = get_settings()
    return SupabaseScriptIntelRepository(
        url=settings.supabase_url,
        service_role_key=settings.supabase_service_role_key,
    )


def _cmd_check(args: argparse.Namespace) -> int:
    settings = get_settings()
    providers = available_providers(settings)
    print(f"Available LLM providers: {', '.join(providers) if providers else 'NONE'}")
    print(f"SUPABASE_URL configured: {bool(settings.supabase_url)}")
    print(f"SUPABASE_SERVICE_ROLE_KEY configured: {bool(settings.supabase_service_role_key)}")

    resolved = resolve_model_config(
        settings,
        cheap_override=args.cheap_model,
        embedding_override=args.embedding_model,
        frontier_override=args.frontier_model,
    )
    print(f"Cheap tier model:     {resolved.cheap.label}")
    print(f"Embedding tier model: {resolved.embedding.label}")
    print(f"Frontier tier model:  {resolved.frontier.label}")

    repo = _build_repo()
    reels = repo.list_transcribed_reels(min_words=25)
    creators = {r.creator_handle for r in reels}
    dissections = repo.list_dissections(analysis_version="v1")
    print(f"Transcribed reels (>=25 words): {len(reels)} across {len(creators)} creators")
    print(f"Existing v1 dissections:        {len(dissections)}")
    return 0


def _cmd_dissect(args: argparse.Namespace) -> int:
    settings = get_settings()
    repo = _build_repo()
    cheap_client, _, _, resolved = build_clients(settings, cheap_override=args.cheap_model)

    reels = repo.list_transcribed_reels(min_words=25)
    if args.all:
        targets = filter_dissectable_reels(reels, min_words=25)
    else:
        targets = select_pilot_reels(reels, limit=args.limit)

    print(
        f"Dissecting {len(targets)} reels using {resolved.cheap.label} "
        f"(concurrency={args.concurrency}, force={args.force})...",
        flush=True,
    )
    summary = run_dissection_batch(
        reels=targets,
        repo=repo,
        llm=cheap_client,
        model_used=resolved.cheap.label,
        concurrency=args.concurrency,
        force=args.force,
        on_progress=_progress_printer("[Dissect]"),
    )
    print(
        f"Done: succeeded={len(summary.succeeded)}, skipped={len(summary.skipped)}, "
        f"failed={len(summary.failed)}"
    )
    for sc, err in summary.failed[:10]:
        print(f"  FAIL {sc}: {err}", file=sys.stderr)
    return 0 if not summary.failed or len(summary.succeeded) + len(summary.skipped) > 0 else 1


def _cmd_discover(args: argparse.Namespace) -> int:
    settings = get_settings()
    repo = _build_repo()
    _, frontier_client, embedding_client, resolved = build_clients(
        settings,
        embedding_override=args.embedding_model,
        frontier_override=args.frontier_model,
    )
    reels = repo.list_transcribed_reels(min_words=25)
    reels_by_sc = {r.shortcode: r for r in reels}
    dissections = repo.list_dissections(analysis_version="v1")
    creator_profiles = repo.list_creator_profiles()

    report_dir = Path(args.out) if args.out else _DEFAULT_REPORT_DIR
    print(
        f"Running pattern discovery on {len(dissections)} dissections "
        f"(embedding={resolved.embedding.label}, frontier={resolved.frontier.label})...",
        flush=True,
    )
    run, patterns, report_path = discover_patterns(
        dissections=dissections,
        reels_by_shortcode=reels_by_sc,
        embedding_client=embedding_client,
        frontier_client=frontier_client,
        repo=repo,
        scope=args.scope,
        model_names=resolved,
        report_dir=report_dir,
        creator_profiles=creator_profiles or None,
    )
    print(f"Saved run {run.id} with {len(patterns)} patterns.")
    print(f"Playbook written to: {report_path}")
    return 0


def _cmd_profile_creators(args: argparse.Namespace) -> int:
    settings = get_settings()
    repo = _build_repo()
    cheap_client, _, _, resolved = build_clients(settings, cheap_override=args.cheap_model)
    reels = repo.list_transcribed_reels(min_words=25)
    reels_by_sc = {r.shortcode: r for r in reels}
    dissections = repo.list_dissections(analysis_version="v1")
    if not dissections:
        print("No dissections found; run dissect first.", file=sys.stderr)
        return 1

    print(
        f"Profiling creators from {len(dissections)} dissections using {resolved.cheap.label} "
        f"(concurrency={args.concurrency})...",
        flush=True,
    )
    profiles, failures = build_creator_profiles(
        dissections=dissections,
        reels_by_shortcode=reels_by_sc,
        llm=cheap_client,
        concurrency=args.concurrency,
    )
    saved = repo.upsert_creator_profiles(profiles)
    report_dir = Path(args.out) if args.out else _DEFAULT_REPORT_DIR
    scorecard_path = write_creators_scorecard(profiles, report_dir)
    print(f"Saved {saved} creator profiles (failed={len(failures)}).")
    for handle, err in failures[:10]:
        print(f"  FAIL @{handle}: {err}", file=sys.stderr)
    print(f"Scorecard written to: {scorecard_path}")
    return 0


def _cmd_run_full(args: argparse.Namespace) -> int:
    settings = get_settings()
    repo = _build_repo()
    cheap_client, frontier_client, embedding_client, resolved = build_clients(
        settings,
        cheap_override=args.cheap_model,
        embedding_override=args.embedding_model,
        frontier_override=args.frontier_model,
    )
    report_dir = Path(args.out) if args.out else _DEFAULT_REPORT_DIR

    reels = repo.list_transcribed_reels(min_words=25)
    reels_by_sc = {r.shortcode: r for r in reels}
    targets = filter_dissectable_reels(reels, min_words=25)
    print(
        f"[Full 1/3] Dissecting {len(targets)} English speech reels across "
        f"{len({r.creator_handle for r in targets})} creators using {resolved.cheap.label} "
        f"(concurrency={args.concurrency}, force={args.force})...",
        flush=True,
    )
    summary = run_dissection_batch(
        reels=targets,
        repo=repo,
        llm=cheap_client,
        model_used=resolved.cheap.label,
        concurrency=args.concurrency,
        force=args.force,
        on_progress=_progress_printer("[Full 1/3]"),
    )
    print(
        f"[Full 1/3] Done: succeeded={len(summary.succeeded)}, "
        f"skipped={len(summary.skipped)}, failed={len(summary.failed)}",
        flush=True,
    )
    for sc, err in summary.failed[:15]:
        print(f"  FAIL {sc}: {err}", file=sys.stderr)

    dissections = repo.list_dissections(analysis_version="v1")
    if not dissections:
        print("No dissections available; aborting.", file=sys.stderr)
        return 1

    print(
        f"[Full 2/3] Profiling {len({d.creator_handle for d in dissections})} creators "
        f"using {resolved.cheap.label}...",
        flush=True,
    )
    profiles, prof_failures = build_creator_profiles(
        dissections=dissections,
        reels_by_shortcode=reels_by_sc,
        llm=cheap_client,
        concurrency=max(4, min(args.concurrency, 12)),
    )
    saved_profiles = repo.upsert_creator_profiles(profiles)
    scorecard_path = write_creators_scorecard(profiles, report_dir)
    print(
        f"[Full 2/3] Done: saved={saved_profiles}, failed={len(prof_failures)} -> {scorecard_path}",
        flush=True,
    )
    for handle, err in prof_failures[:10]:
        print(f"  FAIL @{handle}: {err}", file=sys.stderr)

    print(
        f"[Full 3/3] Discovering full-corpus patterns on {len(dissections)} dissections "
        f"(embedding={resolved.embedding.label}, frontier={resolved.frontier.label})...",
        flush=True,
    )
    run, patterns, report_path = discover_patterns(
        dissections=dissections,
        reels_by_shortcode=reels_by_sc,
        embedding_client=embedding_client,
        frontier_client=frontier_client,
        repo=repo,
        scope="full",
        model_names=resolved,
        report_dir=report_dir,
        creator_profiles=profiles or None,
    )
    print(f"[Full 3/3] Saved run {run.id} with {len(patterns)} patterns.")
    print(f"[Full 3/3] Playbook written to: {report_path}")
    return 0


def _cmd_voice_init(args: argparse.Namespace) -> int:
    voice_dir = Path(args.dir) if args.dir else _DEFAULT_VOICE_DIR
    json_path = voice_dir / "voice_os.json"
    if json_path.exists() and not args.force:
        print(f"Already exists: {json_path} (pass --force to overwrite)")
        return 0
    j_path, m_path = save_voice_os_files(
        default_sneha_voice_profile(),
        default_sneha_voice_samples(),
        voice_dir,
    )
    print(f"Wrote Voice OS files:\n  {j_path}\n  {m_path}")
    return 0


def _cmd_voice_sync(args: argparse.Namespace) -> int:
    voice_dir = Path(args.dir) if args.dir else _DEFAULT_VOICE_DIR
    profile, samples = load_voice_os(voice_dir)
    _, md_path = save_voice_os_files(profile, samples, voice_dir)
    repo = _build_repo()
    saved_profile = repo.upsert_voice_profile(profile)
    sample_count = repo.upsert_voice_samples(samples)
    print(
        f"Synced Voice OS '{saved_profile.slug}' + {sample_count} samples to Supabase "
        f"and regenerated {md_path}"
    )
    return 0


def _cmd_voice_show(args: argparse.Namespace) -> int:
    voice_dir = Path(args.dir) if args.dir else _DEFAULT_VOICE_DIR
    profile, samples = load_voice_os(voice_dir)
    block = build_voice_prompt_block(
        profile, pillar=args.pillar, samples=samples, tone_mode=args.tone
    )
    print(block)
    return 0


def _cmd_rag_index(args: argparse.Namespace) -> int:
    settings = get_settings()
    repo = _build_repo()
    cheap_client, _, embedding_client, resolved = build_clients(
        settings,
        cheap_override=args.cheap_model,
        embedding_override=args.embedding_model,
    )
    latest = repo.get_latest_pattern_run()
    if not latest:
        print("No pattern run found in Supabase; run discovery first.", file=sys.stderr)
        return 1
    run, patterns = latest
    dissections = repo.list_dissections(analysis_version="v1")
    reels = repo.list_transcribed_reels(min_words=25)
    reels_by_sc = {r.shortcode: r for r in reels}
    voice_samples = repo.list_voice_samples("sneha")

    print(
        f"[RAG] Indexing run {run.id}: {len(patterns)} patterns, {len(dissections)} dissections, "
        f"{len(voice_samples)} voice samples (cheap={resolved.cheap.label}, emb={resolved.embedding.label})...",
        flush=True,
    )
    result = index_rag_data(
        run=run,
        patterns=patterns,
        dissections=dissections,
        reels_by_shortcode=reels_by_sc,
        voice_samples=voice_samples,
        llm=cheap_client,
        embedding_client=embedding_client,
        repo=repo,
        force_backfill=args.force_backfill,
        on_status=lambda msg: print(f"[RAG] {msg}", flush=True),
    )
    print(
        f"[RAG] Done: patterns={result['patterns_indexed']}, "
        f"dissections={result['dissections_indexed']}, "
        f"voice_samples={result['voice_samples_indexed']}, "
        f"backfill_errors={len(result['backfill_errors'])}"
    )
    for err in result["backfill_errors"][:10]:
        print(f"  ERR {err}", file=sys.stderr)
    return 0


def _cmd_rag_query(args: argparse.Namespace) -> int:
    settings = get_settings()
    repo = _build_repo()
    _, _, embedding_client, _ = build_clients(settings, embedding_override=args.embedding_model)
    bundle = retrieve_script_rag(
        query_text=args.query,
        repo=repo,
        embedding_client=embedding_client,
        pillar=args.pillar,
        tone_mode=args.tone,
        delivery_style=args.delivery,
        top_k=args.top_k,
    )
    print(render_rag_bundle_markdown(bundle))
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("script_intelligence.api:app", host=args.host, port=args.port)
    return 0


def _cmd_run_pilot(args: argparse.Namespace) -> int:
    settings = get_settings()
    repo = _build_repo()
    cheap_client, frontier_client, embedding_client, resolved = build_clients(
        settings,
        cheap_override=args.cheap_model,
        embedding_override=args.embedding_model,
        frontier_override=args.frontier_model,
    )

    reels = repo.list_transcribed_reels(min_words=25)
    reels_by_sc = {r.shortcode: r for r in reels}
    targets = select_pilot_reels(reels, limit=args.limit)

    print(
        f"[Pilot] Dissecting {len(targets)} reels from {len({r.creator_handle for r in targets})} distinct creators "
        f"using {resolved.cheap.label}..."
    )
    summary = run_dissection_batch(
        reels=targets,
        repo=repo,
        llm=cheap_client,
        model_used=resolved.cheap.label,
        concurrency=args.concurrency,
        force=args.force,
    )
    print(
        f"[Pilot] Dissection done: succeeded={len(summary.succeeded)}, "
        f"skipped={len(summary.skipped)}, failed={len(summary.failed)}"
    )
    for sc, err in summary.failed[:10]:
        print(f"  FAIL {sc}: {err}", file=sys.stderr)

    pilot_shortcodes = {r.shortcode for r in targets}
    all_dissections = repo.list_dissections(analysis_version="v1")
    pilot_dissections = [d for d in all_dissections if d.shortcode in pilot_shortcodes]
    if not pilot_dissections:
        print("No dissections succeeded for pilot; aborting discovery.", file=sys.stderr)
        return 1

    report_dir = Path(args.out) if args.out else _DEFAULT_REPORT_DIR
    print(
        f"[Pilot] Discovering patterns on {len(pilot_dissections)} reels "
        f"(embedding={resolved.embedding.label}, frontier={resolved.frontier.label})..."
    )
    run, patterns, report_path = discover_patterns(
        dissections=pilot_dissections,
        reels_by_shortcode=reels_by_sc,
        embedding_client=embedding_client,
        frontier_client=frontier_client,
        repo=repo,
        scope="pilot",
        model_names=resolved,
        report_dir=report_dir,
    )
    print(f"[Pilot] Saved run {run.id} with {len(patterns)} patterns.")
    print(f"[Pilot] Playbook written to: {report_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="script-intel")
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="Check provider keys, models, and Supabase counts.")
    p_check.add_argument("--cheap-model", default=None)
    p_check.add_argument("--embedding-model", default=None)
    p_check.add_argument("--frontier-model", default=None)
    p_check.set_defaults(func=_cmd_check)

    p_dissect = sub.add_parser("dissect", help="Run Stage 1 open-ended dissection.")
    group = p_dissect.add_mutually_exclusive_group()
    group.add_argument("--pilot", action="store_true", help="Select top outlier reels from distinct creators.")
    group.add_argument("--all", action="store_true", help="Dissect all transcribed reels.")
    p_dissect.add_argument("--limit", type=int, default=30)
    p_dissect.add_argument("--concurrency", type=int, default=12)
    p_dissect.add_argument("--force", action="store_true")
    p_dissect.add_argument("--cheap-model", default=None)
    p_dissect.set_defaults(func=_cmd_dissect)

    p_disc = sub.add_parser("discover", help="Run Stage 2 pattern discovery over stored dissections.")
    p_disc.add_argument("--scope", default="full")
    p_disc.add_argument("--embedding-model", default=None)
    p_disc.add_argument("--frontier-model", default=None)
    p_disc.add_argument("--out", default=None)
    p_disc.set_defaults(func=_cmd_discover)

    p_prof = sub.add_parser("profile-creators", help="Build and save creator pillar & craft profiles.")
    p_prof.add_argument("--concurrency", type=int, default=10)
    p_prof.add_argument("--cheap-model", default=None)
    p_prof.add_argument("--out", default=None)
    p_prof.set_defaults(func=_cmd_profile_creators)

    p_full = sub.add_parser("run-full", help="Run full-corpus dissection, creator profiling, and discovery.")
    p_full.add_argument("--concurrency", type=int, default=12)
    p_full.add_argument("--force", action="store_true")
    p_full.add_argument("--cheap-model", default=None)
    p_full.add_argument("--embedding-model", default=None)
    p_full.add_argument("--frontier-model", default=None)
    p_full.add_argument("--out", default=None)
    p_full.set_defaults(func=_cmd_run_full)

    p_voice = sub.add_parser("voice", help="Manage Sneha's Voice OS (JSON, Markdown, Supabase).")
    v_sub = p_voice.add_subparsers(dest="voice_command", required=True)

    pv_init = v_sub.add_parser("init", help="Write default voice_os.json and voice_os.md.")
    pv_init.add_argument("--dir", default=None)
    pv_init.add_argument("--force", action="store_true")
    pv_init.set_defaults(func=_cmd_voice_init)

    pv_sync = v_sub.add_parser("sync", help="Regenerate voice_os.md and sync Voice OS to Supabase.")
    pv_sync.add_argument("--dir", default=None)
    pv_sync.set_defaults(func=_cmd_voice_sync)

    pv_show = v_sub.add_parser("show", help="Print LLM-ready Voice OS prompt block.")
    pv_show.add_argument("--dir", default=None)
    pv_show.add_argument("--pillar", default=None)
    pv_show.add_argument("--tone", default=None)
    pv_show.set_defaults(func=_cmd_voice_show)

    p_rag = sub.add_parser("rag", help="Build and query the pgvector Hybrid RAG layer.")
    r_sub = p_rag.add_subparsers(dest="rag_command", required=True)

    pr_idx = r_sub.add_parser("index", help="Backfill tone/goal, link patterns, compute co-occurrence, embed.")
    pr_idx.add_argument("--force-backfill", action="store_true")
    pr_idx.add_argument("--cheap-model", default=None)
    pr_idx.add_argument("--embedding-model", default=None)
    pr_idx.set_defaults(func=_cmd_rag_index)

    pr_q = r_sub.add_parser("query", help="Run a Hybrid RAG lookup and print the context bundle.")
    pr_q.add_argument("query")
    pr_q.add_argument("--pillar", default=None)
    pr_q.add_argument("--tone", default=None)
    pr_q.add_argument("--delivery", default=None)
    pr_q.add_argument("--top-k", type=int, default=4)
    pr_q.add_argument("--embedding-model", default=None)
    pr_q.set_defaults(func=_cmd_rag_query)

    p_pilot = sub.add_parser("run-pilot", help="Run both Stage 1 dissection and Stage 2 discovery on pilot reels.")
    p_pilot.add_argument("--limit", type=int, default=30)
    p_pilot.add_argument("--concurrency", type=int, default=6)
    p_pilot.add_argument("--force", action="store_true")
    p_pilot.add_argument("--cheap-model", default=None)
    p_pilot.add_argument("--embedding-model", default=None)
    p_pilot.add_argument("--frontier-model", default=None)
    p_pilot.add_argument("--out", default=None)
    p_pilot.set_defaults(func=_cmd_run_pilot)

    p_serve = sub.add_parser("serve", help="Run FastAPI HTTP + Streamable HTTP /mcp server.")
    p_serve.add_argument("--host", default="0.0.0.0")
    p_serve.add_argument("--port", type=int, default=8080)
    p_serve.set_defaults(func=_cmd_serve)

    return parser


def main(argv: Optional[list[str]] = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
