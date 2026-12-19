"""CLI entrypoint (`ig-reels`) wrapping the pipeline, API server, and MCP server."""

import argparse
import json
import sys
from typing import List, Optional

import uvicorn

from .config import get_settings
from .mcp_server import main as run_mcp_stdio
from .pipeline import build_service


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ig-reels",
        description="Ingest Instagram reels or top creator outliers to Dropbox + Supabase.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_reel = sub.add_parser("reel", help="Ingest a single Instagram reel URL")
    p_reel.add_argument("url", help="Instagram reel URL or shortcode")
    p_reel.add_argument("--force", action="store_true", help="Re-ingest even if already saved")

    p_creator = sub.add_parser("creator", help="Ingest top outlier reels for a creator")
    p_creator.add_argument("handle", help="Instagram handle (with or without @) or profile URL")
    p_creator.add_argument("--top", type=int, default=5, help="Top N outliers to ingest (default: 5)")
    p_creator.add_argument(
        "--scan-limit", type=int, default=20, help="Recent reels to scan for baseline (default: 20)"
    )
    p_creator.add_argument("--force", action="store_true", help="Re-ingest even if already saved")

    p_search = sub.add_parser("search", help="Search ingested reel scripts in Supabase")
    p_search.add_argument("--handle", default=None, help="Filter by creator handle")
    p_search.add_argument("--q", default=None, help="Keyword search in script or caption")
    p_search.add_argument("--min-outlier", type=float, default=None, help="Minimum outlier ratio")
    p_search.add_argument("--limit", type=int, default=20, help="Max results (default: 20)")

    p_serve = sub.add_parser("serve", help="Run FastAPI HTTP + Streamable HTTP /mcp server")
    p_serve.add_argument("--host", default="0.0.0.0")
    p_serve.add_argument("--port", type=int, default=8080)

    p_notion = sub.add_parser("notion", help="Sync saved reels/creators from Notion (read-only)")
    p_notion.add_argument("--mode", choices=["reels", "creators", "both"], default="reels")
    p_notion.add_argument("--category", default=None, help="Filter by Notion Category select")
    p_notion.add_argument("--limit", type=int, default=10, help="Max unique items to process")
    p_notion.add_argument("--top", type=int, default=3, help="Top outliers per creator (creators/both)")
    p_notion.add_argument("--scan-limit", type=int, default=20, help="Recent reels to scan per creator")
    p_notion.add_argument("--database-id", default=None, help="Override Notion database ID/URL")
    p_notion.add_argument("--force", action="store_true", help="Re-ingest even if already saved")

    p_classify = sub.add_parser(
        "classify", help="Classify reels into 3-layer format/editing/topic tags"
    )
    p_classify.add_argument("--limit", type=int, default=25, help="Max reels to classify (default: 25)")
    p_classify.add_argument("--handle", default=None, help="Only classify reels from this creator")
    p_classify.add_argument("--shortcode", default=None, help="Classify a single reel shortcode/URL")
    p_classify.add_argument(
        "--no-diverse", action="store_true", help="Do not round-robin across distinct creators"
    )
    p_classify.add_argument("--force", action="store_true", help="Re-classify even if already tagged")
    p_classify.add_argument(
        "--reclassify-existing",
        action="store_true",
        help="Re-classify already vision_auto-tagged reels (preserving manual overrides unless --force)",
    )
    p_classify.add_argument(
        "--workers", type=int, default=5, help="Concurrent classification workers (default: 5)"
    )
    p_classify.add_argument(
        "--model", dest="vision_model", default=None, help="Override VISION_MODEL (e.g. gpt-4o, gpt-4o-mini)"
    )
    p_classify.add_argument(
        "--dropbox-mode", choices=["api", "local"], default=None, help="Override DROPBOX_MODE"
    )

    p_refs = sub.add_parser("refs", help="Query the 3-layer Instagram reference library")
    p_refs.add_argument("--format", dest="visual_format", default=None)
    p_refs.add_argument("--audio", dest="audio_format", default=None)
    p_refs.add_argument(
        "--pattern", dest="editing_patterns", action="append", default=None, help="Repeatable editing pattern"
    )
    p_refs.add_argument("--caption", dest="caption_style", default=None)
    p_refs.add_argument("--pillar", dest="primary_pillar", default=None)
    p_refs.add_argument("--topic", default=None)
    p_refs.add_argument("--handle", default=None)
    p_refs.add_argument("--tier", dest="reference_tier", default=None)
    p_refs.add_argument("--max-shot-sec", type=float, default=None)
    p_refs.add_argument("--min-outlier", type=float, default=None)
    p_refs.add_argument("--limit", type=int, default=20)

    p_tag = sub.add_parser("tag", help="Manually tag or star a reference reel")
    p_tag.add_argument("shortcode", help="Instagram reel shortcode")
    p_tag.add_argument("--format", dest="visual_format", default=None)
    p_tag.add_argument("--audio", dest="audio_format", default=None)
    p_tag.add_argument("--patterns", default=None, help="Comma-separated editing_patterns")
    p_tag.add_argument("--caption", dest="caption_style", default=None)
    p_tag.add_argument("--setting", default=None)
    p_tag.add_argument("--pillar", dest="primary_pillar", default=None)
    p_tag.add_argument("--topics", default=None, help="Comma-separated topic_tags")
    p_tag.add_argument("--summary", dest="topic_summary", default=None)
    p_tag.add_argument("--tier", dest="reference_tier", choices=["gold", "silver", "archive"], default=None)
    p_tag.add_argument("--notes", dest="user_notes", default=None)
    p_tag.add_argument("--editing-notes", dest="editing_notes", default=None)

    sub.add_parser("mcp", help="Run stdio MCP server (for Claude Code / Antigravity)")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "mcp":
        run_mcp_stdio()
        return 0

    if args.command == "serve":
        uvicorn.run("instagram_reels.api:app", host=args.host, port=args.port)
        return 0

    cfg = get_settings()
    if getattr(args, "dropbox_mode", None):
        cfg = cfg.model_copy(update={"dropbox_mode": args.dropbox_mode})
    if getattr(args, "vision_model", None):
        cfg = cfg.model_copy(update={"vision_model": args.vision_model})
    svc = build_service(settings=cfg)
    if args.command == "reel":
        res = svc.ingest_reel(url=args.url, force=args.force)
        print(res.model_dump_json(indent=2))
        return 1 if res.status == "failed" else 0

    if args.command == "creator":
        res = svc.ingest_creator(
            handle=args.handle,
            top_n=args.top,
            scan_limit=args.scan_limit,
            force=args.force,
        )
        print(res.model_dump_json(indent=2))
        return 1 if (res.failed and not res.ingested and not res.skipped) else 0

    if args.command == "search":
        rows = svc.repo.search_reels(
            query=args.q,
            handle=args.handle,
            min_outlier_ratio=args.min_outlier,
            limit=args.limit,
        )
        print(json.dumps([r.model_dump(mode="json") for r in rows], indent=2))
        return 0

    if args.command == "notion":
        res = svc.sync_from_notion(
            database_id=args.database_id,
            mode=args.mode,
            category=args.category,
            limit=args.limit,
            top_n=args.top,
            scan_limit=args.scan_limit,
            force=args.force,
        )
        print(res.model_dump_json(indent=2))
        return 1 if (res.reels_failed or res.creator_errors) and not (res.reels_ingested or res.reels_skipped or res.creators) else 0

    if args.command == "classify":
        if args.shortcode:
            outcome = svc.classify_reel(args.shortcode, force=args.force)
            print(outcome.model_dump_json(indent=2))
            return 1 if outcome.status == "failed" else 0
        res = svc.classify_batch(
            limit=args.limit,
            diverse_creators=not args.no_diverse,
            handle=args.handle,
            force=args.force,
            reclassify_existing=args.reclassify_existing,
            workers=args.workers,
        )
        print(res.model_dump_json(indent=2))
        return 1 if (res.failed_count and not res.classified_count and not res.skipped_count) else 0

    if args.command == "refs":
        rows = svc.repo.find_references(
            visual_format=args.visual_format,
            audio_format=args.audio_format,
            editing_patterns=args.editing_patterns,
            caption_style=args.caption_style,
            primary_pillar=args.primary_pillar,
            topic=args.topic,
            handle=args.handle,
            min_outlier_ratio=args.min_outlier,
            max_avg_shot_seconds=args.max_shot_sec,
            reference_tier=args.reference_tier,
            limit=args.limit,
        )
        print(json.dumps([r.model_dump(mode="json") for r in rows], indent=2))
        return 0

    if args.command == "tag":
        patterns = (
            [p.strip() for p in args.patterns.split(",") if p.strip()]
            if args.patterns is not None
            else None
        )
        topics = (
            [t.strip() for t in args.topics.split(",") if t.strip()]
            if args.topics is not None
            else None
        )
        saved = svc.repo.tag_reel(
            args.shortcode,
            visual_format=args.visual_format,
            audio_format=args.audio_format,
            editing_patterns=patterns,
            caption_style=args.caption_style,
            setting=args.setting,
            primary_pillar=args.primary_pillar,
            topic_tags=topics,
            topic_summary=args.topic_summary,
            reference_tier=args.reference_tier,
            user_notes=args.user_notes,
            editing_notes=args.editing_notes,
        )
        print(saved.model_dump_json(indent=2))
        return 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
