"""CLI entry point (`taste-studio`) for running the web server, MCP server, search, and exports."""

import argparse
import json

import uvicorn

from .mcp_server import create_mcp_server
from .service import build_service


def main() -> None:
    parser = argparse.ArgumentParser(prog="taste-studio", description="Taste Studio CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_serve = sub.add_parser("serve", help="Run the FastAPI web app and /mcp server")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8080)
    p_serve.add_argument("--reload", action="store_true")

    sub.add_parser("mcp", help="Run the stdio MCP server")

    p_search = sub.add_parser("search", help="Search saved taste moments")
    p_search.add_argument("query", nargs="?", default=None)
    p_search.add_argument("--aspect", action="append", default=None)
    p_search.add_argument("--limit", type=int, default=10)

    p_profile = sub.add_parser("profile", help="Refresh or print the latest Taste Profile")
    p_profile.add_argument("--refresh", action="store_true")
    p_profile.add_argument("--scope", default="all")

    p_export = sub.add_parser("export", help="Export a saved moment clip to Dropbox Taste Clips/")
    p_export.add_argument("moment_id")
    p_export.add_argument("--format", dest="fmt", choices=["mp4", "mp3", "jpg"], default="mp4")

    args = parser.parse_args()
    if args.cmd == "serve":
        uvicorn.run("taste_studio.api:app", host=args.host, port=args.port, reload=args.reload)
    elif args.cmd == "mcp":
        create_mcp_server().run()
    elif args.cmd == "search":
        svc = build_service()
        res = svc.search_moments(q=args.query, aspects=args.aspect, limit=args.limit)
        print(json.dumps([r.model_dump(mode="json") for r in res], indent=2))
    elif args.cmd == "profile":
        svc = build_service()
        rec = svc.refresh_taste_profile(args.scope) if args.refresh else svc.get_latest_taste_profile(args.scope)
        print(json.dumps(rec.model_dump(mode="json") if rec else None, indent=2))
    elif args.cmd == "export":
        svc = build_service()
        rec = svc.export_moment(args.moment_id, export_format=args.fmt)
        print(json.dumps(rec.model_dump(mode="json"), indent=2))


if __name__ == "__main__":
    main()
