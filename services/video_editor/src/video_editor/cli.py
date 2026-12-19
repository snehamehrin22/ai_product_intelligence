"""CLI entry point (`video-editor`)."""

import argparse
import json
from pathlib import Path
from typing import List, Optional

import uvicorn

from .mcp_server import main as mcp_main
from .pipeline import build_service


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="video-editor", description="Cloud AI Video Editor CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_files = sub.add_parser("files", help="List Dropbox files in a folder")
    p_files.add_argument("--folder", default=None, help="Dropbox folder path")

    p_analyze = sub.add_parser("analyze", help="Analyze a reference reel into a saved style")
    p_analyze.add_argument("reference", help="Reference video path in Dropbox")
    p_analyze.add_argument("--name", required=True, help="Style name (e.g. little-ghosts)")
    p_analyze.add_argument("--shortcode", default=None, help="Optional Instagram shortcode")
    p_analyze.add_argument("--force", action="store_true", help="Re-analyze even if hash is cached")

    p_analyze_local = sub.add_parser(
        "analyze-local",
        help="Analyze one or more local reference videos into a composite saved style",
    )
    p_analyze_local.add_argument("videos", nargs="+", help="Local paths to reference videos")
    p_analyze_local.add_argument("--name", required=True, help="Style name (e.g. business-audits-talking)")
    p_analyze_local.add_argument(
        "--source-labels", nargs="*", default=[], help="Optional Dropbox labels matching each video"
    )
    p_analyze_local.add_argument(
        "--export-md", default=None, help="Optional path to write Markdown style playbook"
    )
    p_analyze_local.add_argument("--max-shots", type=int, default=12)

    p_guide = sub.add_parser("guidelines", help="Print Markdown style playbook for a saved style")
    p_guide.add_argument("name", help="Style name")

    p_styles = sub.add_parser("styles", help="List saved reference styles")
    p_styles.add_argument("--limit", type=int, default=20)

    p_edit = sub.add_parser("edit", help="Edit raw Dropbox clips using a style or reference")
    p_edit.add_argument("raw", nargs="+", help="Raw video Dropbox paths")
    p_edit.add_argument("--style", default=None, help="Saved style name")
    p_edit.add_argument("--style-id", default=None, help="Saved style UUID")
    p_edit.add_argument("--reference", default=None, help="Reference video Dropbox path")
    p_edit.add_argument("--instructions", default="", help="Editing instructions")
    p_edit.add_argument("--broll", nargs="*", default=[], help="Optional B-roll photo Dropbox paths")
    p_edit.add_argument("--backend", choices=["remotion", "ffmpeg"], default=None)
    p_edit.add_argument("--capcut-draft", action="store_true", help="Also export capcut_draft.zip")

    p_rev = sub.add_parser("revise", help="Revise an existing edit job")
    p_rev.add_argument("job_id", help="Parent job UUID")
    p_rev.add_argument("feedback", help="Revision instructions")
    p_rev.add_argument("--backend", choices=["remotion", "ffmpeg"], default=None)

    p_status = sub.add_parser("status", help="Inspect job status")
    p_status.add_argument("job_id")

    p_serve = sub.add_parser("serve", help="Run FastAPI HTTP + Streamable HTTP /mcp server")
    p_serve.add_argument("--host", default="0.0.0.0")
    p_serve.add_argument("--port", type=int, default=8080)

    sub.add_parser("mcp", help="Run stdio MCP server")
    return parser


def main(argv: Optional[List[str]] = None) -> None:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "mcp":
        mcp_main()
        return

    if args.command == "serve":
        uvicorn.run("video_editor.api:app", host=args.host, port=args.port)
        return

    svc = build_service()

    if args.command == "files":
        entries = svc.list_files(args.folder)
        print(json.dumps([e.model_dump(mode="json") for e in entries], indent=2))
    elif args.command == "analyze":
        rec = svc.analyze_style(
            reference_dropbox_path=args.reference,
            name=args.name,
            reference_reel_shortcode=args.shortcode,
            force=args.force,
        )
        print(rec.model_dump_json(indent=2))
    elif args.command == "analyze-local":
        paths = [Path(p) for p in args.videos]
        labels = list(args.source_labels)
        if len(labels) != len(paths):
            labels = [str(p) for p in paths]
        export_md = Path(args.export_md) if args.export_md else None
        rec = svc.analyze_local_references(
            local_videos=list(zip(paths, labels)),
            name=args.name,
            export_markdown_path=export_md,
            upload_sheet=False,
            max_shots_per_video=args.max_shots,
        )
        print(rec.model_dump_json(indent=2))
    elif args.command == "guidelines":
        print(svc.get_style_guidelines(args.name))
    elif args.command == "styles":
        print(json.dumps([s.model_dump(mode="json") for s in svc.list_styles(args.limit)], indent=2))
    elif args.command == "edit":
        job = svc.create_edit_job(
            raw_dropbox_paths=args.raw,
            style_id=args.style_id,
            style_name=args.style,
            reference_dropbox_path=args.reference,
            instructions=args.instructions,
            broll_dropbox_paths=args.broll,
            render_backend=args.backend,
            export_capcut_draft=args.capcut_draft,
        )
        done = svc.run_edit_job(job.id, reference_dropbox_path=args.reference)
        print(done.model_dump_json(indent=2))
    elif args.command == "revise":
        rev = svc.create_revision_job(
            parent_job_id=args.job_id,
            feedback=args.feedback,
            render_backend=args.backend,
        )
        done = svc.run_revision_job(rev.id)
        print(done.model_dump_json(indent=2))
    elif args.command == "status":
        job = svc.get_job(args.job_id)
        print(job.model_dump_json(indent=2) if job else json.dumps({"error": "not found"}))


if __name__ == "__main__":
    main()
