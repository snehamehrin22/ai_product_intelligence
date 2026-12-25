"""MCP server exposing Taste Studio search, taste profile, and reference clip export tools."""

from typing import Callable, List, Optional

try:
    from mcp.server.mcpserver import MCPServer as _MCPServer
except ImportError:
    from mcp.server.fastmcp import FastMCP as _MCPServer  # type: ignore[no-redef]

from .schemas import ExportFormat
from .service import TasteStudioService, build_service


def create_mcp_server(service_factory: Callable[[], TasteStudioService] = build_service) -> _MCPServer:
    mcp = _MCPServer("taste-studio")

    @mcp.tool()
    def search_taste_references(
        query: Optional[str] = None,
        aspects: Optional[List[str]] = None,
        media_type: Optional[str] = None,
        limit: int = 10,
    ) -> list[dict]:
        """Search saved pause-annotated taste moments across videos and images."""
        svc = service_factory()
        results = svc.search_moments(q=query, aspects=aspects, media_type=media_type, limit=limit)
        return [r.model_dump(mode="json") for r in results]

    @mcp.tool()
    def get_taste_profile(scope: str = "all") -> dict:
        """Return the creator's latest synthesized Taste Profile and rules."""
        svc = service_factory()
        profile = svc.get_latest_taste_profile(scope=scope)
        if profile is None:
            return {"status": "empty", "message": "No taste profile generated yet."}
        return profile.model_dump(mode="json")

    @mcp.tool()
    def list_reviewed_assets(limit: int = 20) -> list[dict]:
        """List media assets reviewed in Taste Studio."""
        svc = service_factory()
        assets = svc.list_assets(limit=limit)
        return [a.model_dump(mode="json") for a in assets]

    @mcp.tool()
    def export_reference_clip(moment_id: str, export_format: ExportFormat = "mp4") -> dict:
        """Export one annotated moment as mp4, mp3, or jpg plus JSON sidecar into Dropbox Taste Clips/."""
        svc = service_factory()
        rec = svc.export_moment(moment_id=moment_id, export_format=export_format)
        return rec.model_dump(mode="json")

    return mcp


def main() -> None:
    server = create_mcp_server()
    server.run()


if __name__ == "__main__":
    main()
