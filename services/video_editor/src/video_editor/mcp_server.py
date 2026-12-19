"""MCP server exposing cloud video editing tools to Muse, Claude, and Antigravity."""

import json
import threading
from typing import Callable, List, Literal, Optional

from mcp.server.mcpserver import MCPServer

from .pipeline import VideoEditorService, build_service


def create_mcp_server(
    service_factory: Callable[[], VideoEditorService] = build_service,
) -> MCPServer:
    """Create an MCPServer instance bound to `service_factory`."""
    mcp = MCPServer("video-editor")

    @mcp.tool()
    def list_dropbox_videos(folder: str = "Content Creation/01_Raw") -> str:
        """List available video and asset files inside a Dropbox folder."""
        svc = service_factory()
        entries = svc.list_files(folder)
        return json.dumps([e.model_dump(mode="json") for e in entries], indent=2)

    @mcp.tool()
    def analyze_reference_style(
        reference_dropbox_path: str,
        name: str,
        reference_reel_shortcode: Optional[str] = None,
        force: bool = False,
    ) -> str:
        """Reverse-engineer a reference reel in Dropbox into a reusable saved StyleSpec."""
        svc = service_factory()
        rec = svc.analyze_style(
            reference_dropbox_path=reference_dropbox_path,
            name=name,
            reference_reel_shortcode=reference_reel_shortcode,
            force=force,
        )
        return rec.model_dump_json(indent=2)

    @mcp.tool()
    def analyze_reference_folder(
        folder_dropbox_path: str,
        name: str,
        max_shots_per_video: int = 12,
    ) -> str:
        """Analyze all reference videos in a Dropbox folder into one composite StyleSpec + playbook."""
        svc = service_factory()
        rec = svc.analyze_style_folder(
            folder_dropbox_path=folder_dropbox_path,
            name=name,
            max_shots_per_video=max_shots_per_video,
        )
        return rec.model_dump_json(indent=2)

    @mcp.tool()
    def get_style_guidelines(name: str) -> str:
        """Return the readable Markdown editing playbook for a saved style (for Claude Code)."""
        svc = service_factory()
        return svc.get_style_guidelines(name)

    @mcp.tool()
    def list_styles(limit: int = 20) -> str:
        """List saved reference video styles stored in Supabase."""
        svc = service_factory()
        styles = svc.list_styles(limit=limit)
        compact = [
            {
                "id": s.id,
                "name": s.name,
                "reference_dropbox_path": s.reference_dropbox_path,
                "style_summary": s.style_spec.style_summary,
                "caption_mode": s.style_spec.caption_style.mode.value,
                "uses_cutaway_cards": s.style_spec.cutaway_card_style.uses_cutaway_cards,
            }
            for s in styles
        ]
        return json.dumps(compact, indent=2)

    @mcp.tool()
    def create_video_edit(
        raw_dropbox_paths: List[str],
        instructions: str = "",
        style_id: Optional[str] = None,
        style_name: Optional[str] = None,
        reference_dropbox_path: Optional[str] = None,
        broll_dropbox_paths: Optional[List[str]] = None,
        render_backend: Optional[Literal["remotion", "ffmpeg"]] = None,
        export_capcut_draft: bool = False,
        sync: bool = False,
    ) -> str:
        """Start editing raw Dropbox footage in the style of a reference reel.

        Returns an EditJobRecord immediately (`status='queued'`) unless `sync=True`.
        Poll `get_edit_status(job_id)` to track progress and retrieve the Dropbox export path.
        """
        svc = service_factory()
        job = svc.create_edit_job(
            raw_dropbox_paths=raw_dropbox_paths,
            style_id=style_id,
            style_name=style_name,
            reference_dropbox_path=reference_dropbox_path,
            instructions=instructions,
            broll_dropbox_paths=broll_dropbox_paths or [],
            render_backend=render_backend,
            export_capcut_draft=export_capcut_draft,
        )
        if sync:
            done = svc.run_edit_job(job.id, reference_dropbox_path=reference_dropbox_path)
            return done.model_dump_json(indent=2)

        threading.Thread(
            target=svc.run_edit_job,
            args=(job.id,),
            kwargs={"reference_dropbox_path": reference_dropbox_path},
            daemon=True,
        ).start()
        return job.model_dump_json(indent=2)

    @mcp.tool()
    def get_edit_status(job_id: str) -> str:
        """Fetch current stage, QA report, contact sheet path, and output MP4 path for a job."""
        svc = service_factory()
        job = svc.get_job(job_id)
        if job is None:
            return json.dumps({"error": f"job {job_id!r} not found"})
        return job.model_dump_json(indent=2)

    @mcp.tool()
    def revise_video_edit(
        job_id: str,
        feedback: str,
        render_backend: Optional[Literal["remotion", "ffmpeg"]] = None,
        export_capcut_draft: Optional[bool] = None,
        sync: bool = False,
    ) -> str:
        """Revise a completed edit job using natural-language feedback without re-transcribing."""
        svc = service_factory()
        rev_job = svc.create_revision_job(
            parent_job_id=job_id,
            feedback=feedback,
            render_backend=render_backend,
            export_capcut_draft=export_capcut_draft,
        )
        if sync:
            done = svc.run_revision_job(rev_job.id)
            return done.model_dump_json(indent=2)

        threading.Thread(
            target=svc.run_revision_job,
            args=(rev_job.id,),
            daemon=True,
        ).start()
        return rev_job.model_dump_json(indent=2)

    return mcp


def main() -> None:
    """Run the MCP server over stdio transport."""
    create_mcp_server().run(transport="stdio")


if __name__ == "__main__":
    main()
