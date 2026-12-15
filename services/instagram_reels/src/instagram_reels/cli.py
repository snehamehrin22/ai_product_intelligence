"""CLI entrypoint (`ig-reels`) wrapping the pipeline, API server, and MCP server."""

import argparse
import json
import sys
from typing import List, Optional

import uvicorn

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

    svc = build_service()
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

    return 2


if __name__ == "__main__":
    sys.exit(main())
