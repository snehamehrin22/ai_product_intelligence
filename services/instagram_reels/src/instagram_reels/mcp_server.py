"""MCP server exposing Instagram reel ingestion and script search tools."""

import json
from typing import Callable, List, Literal, Optional

from mcp.server.mcpserver import MCPServer

from .pipeline import ReelIngestionService, build_service


def create_mcp_server(
    service_factory: Callable[[], ReelIngestionService] = build_service,
) -> MCPServer:
    """Create an MCPServer instance bound to ``service_factory``."""
    mcp = MCPServer("instagram-reels")

    @mcp.tool()
    def ingest_reel(url: str, force: bool = False) -> str:
        """Download one Instagram reel to Dropbox, transcribe with Whisper, and store in Supabase."""
        svc = service_factory()
        result = svc.ingest_reel(url=url, force=force)
        return result.model_dump_json(indent=2)

    @mcp.tool()
    def ingest_creator(
        handle: str,
        top_n: int = 5,
        scan_limit: int = 20,
        force: bool = False,
    ) -> str:
        """Rank a creator's recent reels by outlier ratio and ingest the top N into Dropbox + Supabase."""
        svc = service_factory()
        result = svc.ingest_creator(
            handle=handle,
            top_n=top_n,
            scan_limit=scan_limit,
            force=force,
        )
        return result.model_dump_json(indent=2)

    @mcp.tool()
    def search_reels(
        query: Optional[str] = None,
        handle: Optional[str] = None,
        min_outlier_ratio: Optional[float] = None,
        limit: int = 20,
    ) -> str:
        """Search ingested reel scripts and captions stored in Supabase."""
        svc = service_factory()
        rows = svc.repo.search_reels(
            query=query,
            handle=handle,
            min_outlier_ratio=min_outlier_ratio,
            limit=limit,
        )
        return json.dumps([r.model_dump(mode="json") for r in rows], indent=2)

    @mcp.tool()
    def get_job_status(job_id: str) -> str:
        """Fetch status and results for an async ingestion job by UUID."""
        svc = service_factory()
        job = svc.repo.get_job(job_id)
        if job is None:
            return json.dumps({"error": f"job {job_id!r} not found"})
        return job.model_dump_json(indent=2)

    @mcp.tool()
    def sync_notion_references(
        mode: Literal["reels", "creators", "both"] = "reels",
        category: Optional[str] = None,
        limit: int = 10,
        top_n: int = 3,
        scan_limit: int = 20,
        database_id: Optional[str] = None,
        force: bool = False,
    ) -> str:
        """Read-only sync of saved Instagram reels and/or creator handles from Notion."""
        svc = service_factory()
        result = svc.sync_from_notion(
            database_id=database_id,
            mode=mode,
            category=category,
            limit=limit,
            top_n=top_n,
            scan_limit=scan_limit,
            force=force,
        )
        return result.model_dump_json(indent=2)

    @mcp.tool()
    def find_references(
        visual_format: Optional[str] = None,
        audio_format: Optional[str] = None,
        editing_patterns: Optional[List[str]] = None,
        caption_style: Optional[str] = None,
        primary_pillar: Optional[str] = None,
        topic: Optional[str] = None,
        handle: Optional[str] = None,
        min_outlier_ratio: Optional[float] = None,
        max_avg_shot_seconds: Optional[float] = None,
        reference_tier: Optional[str] = None,
        limit: int = 15,
    ) -> str:
        """Query the 3-layer Instagram reference library (format -> editing patterns -> topic)."""
        svc = service_factory()
        rows = svc.repo.find_references(
            visual_format=visual_format,
            audio_format=audio_format,
            editing_patterns=editing_patterns,
            caption_style=caption_style,
            primary_pillar=primary_pillar,
            topic=topic,
            handle=handle,
            min_outlier_ratio=min_outlier_ratio,
            max_avg_shot_seconds=max_avg_shot_seconds,
            reference_tier=reference_tier,
            limit=limit,
        )
        return json.dumps([r.model_dump(mode="json") for r in rows], indent=2)

    @mcp.tool()
    def tag_reel(
        shortcode: str,
        visual_format: Optional[str] = None,
        audio_format: Optional[str] = None,
        editing_patterns: Optional[List[str]] = None,
        caption_style: Optional[str] = None,
        setting: Optional[str] = None,
        primary_pillar: Optional[str] = None,
        topic_tags: Optional[List[str]] = None,
        topic_summary: Optional[str] = None,
        reference_tier: Optional[str] = None,
        user_notes: Optional[str] = None,
        editing_notes: Optional[str] = None,
    ) -> str:
        """Manually tag, override, or star (gold/silver/archive) a reference reel."""
        svc = service_factory()
        saved = svc.repo.tag_reel(
            shortcode,
            visual_format=visual_format,
            audio_format=audio_format,
            editing_patterns=editing_patterns,
            caption_style=caption_style,
            setting=setting,
            primary_pillar=primary_pillar,
            topic_tags=topic_tags,
            topic_summary=topic_summary,
            reference_tier=reference_tier,
            user_notes=user_notes,
            editing_notes=editing_notes,
        )
        return saved.model_dump_json(indent=2)

    @mcp.tool()
    def classify_reels(
        limit: int = 25,
        handle: Optional[str] = None,
        diverse_creators: bool = True,
        force: bool = False,
        reclassify_existing: bool = False,
        workers: int = 5,
    ) -> str:
        """Run vision + editing-pattern + topic classification on unclassified (or existing) reels."""
        svc = service_factory()
        result = svc.classify_batch(
            limit=limit,
            diverse_creators=diverse_creators,
            handle=handle,
            force=force,
            reclassify_existing=reclassify_existing,
            workers=workers,
        )
        return result.model_dump_json(indent=2)

    return mcp


def main() -> None:
    """Run the MCP server over stdio transport."""
    create_mcp_server().run(transport="stdio")


if __name__ == "__main__":
    main()
