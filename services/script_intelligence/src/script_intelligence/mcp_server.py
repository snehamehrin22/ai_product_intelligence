"""FastMCP server exposing Hybrid RAG script intelligence tools to Claude / Antigravity."""

from typing import Optional

from mcp.server.mcpserver import MCPServer

from .config import get_settings, resolve_model_config
from .llm import _make_embedding_client
from .rag import render_rag_bundle_markdown, retrieve_script_rag
from .repository import SupabaseScriptIntelRepository
from .voice import build_voice_prompt_block

mcp = MCPServer("script-intelligence")


def _get_repo_and_embedder():
    settings = get_settings()
    resolved = resolve_model_config(settings)
    repo = SupabaseScriptIntelRepository(
        url=settings.supabase_url,
        service_role_key=settings.supabase_service_role_key,
    )
    embedder = _make_embedding_client(resolved.embedding, settings)
    return repo, embedder


@mcp.tool()
def retrieve_script_context(
    draft_or_idea: str,
    pillar: Optional[str] = None,
    tone_mode: Optional[str] = None,
    delivery_style: Optional[str] = None,
    top_k: int = 4,
) -> str:
    """Hybrid RAG lookup returning matching Hooks, Body Frameworks, CTAs, co-occurring pairs,
    high-outlier reference reels, and Sneha's closest Voice OS samples.

    Valid pillars: business_audit, app_audit, growth_in_the_wild, data, ai, personal, other.
    Valid tone_mode values: personal_reflective, conversational_storyteller, calm_authoritative,
    over_the_shoulder_demo, playful_trojan_horse.
    """
    repo, embedder = _get_repo_and_embedder()
    bundle = retrieve_script_rag(
        query_text=draft_or_idea,
        repo=repo,
        embedding_client=embedder,
        pillar=pillar,
        tone_mode=tone_mode,
        delivery_style=delivery_style,
        top_k=top_k,
    )
    return render_rag_bundle_markdown(bundle)


@mcp.tool()
def list_patterns(
    dimension: Optional[str] = None,
    pillar: Optional[str] = None,
    tone_mode: Optional[str] = None,
) -> list[dict]:
    """List learned Hook, Body Framework, or CTA patterns from the latest discovery run."""
    repo, _ = _get_repo_and_embedder()
    latest = repo.get_latest_pattern_run()
    if not latest:
        return []
    run, _ = latest
    assert run.id is not None
    patterns = repo.list_patterns_for_run(
        run_id=run.id, dimension=dimension, pillar=pillar, tone_mode=tone_mode
    )
    return [
        {
            "id": p.id,
            "dimension": p.dimension,
            "name": p.name,
            "slug": p.slug,
            "template": p.template,
            "beat_blueprint": p.beat_blueprint,
            "pillars": p.pillars,
            "tone_modes": p.tone_modes,
            "reel_count": p.reel_count,
            "creator_count": p.creator_count,
            "median_outlier_ratio": p.median_outlier_ratio,
            "best_paired_with": p.best_paired_with,
        }
        for p in patterns
    ]


@mcp.tool()
def get_pattern_examples(pattern_slug: str, limit: int = 5) -> list[dict]:
    """Fetch top real outlier reels (hooks, narrative shapes, scripts, Dropbox paths) for a pattern slug."""
    repo, _ = _get_repo_and_embedder()
    latest = repo.get_latest_pattern_run()
    if not latest:
        return []
    run, _ = latest
    assert run.id is not None
    patterns = repo.list_patterns_for_run(run_id=run.id)
    match = next((p for p in patterns if p.slug == pattern_slug), None)
    if not match:
        return []
    shortcodes = match.example_shortcodes[:limit] or match.member_shortcodes[:limit]
    reels = repo.get_reels_by_shortcodes(shortcodes)
    return [
        {
            "shortcode": r.shortcode,
            "creator_handle": r.creator_handle,
            "url": r.url,
            "outlier_ratio": r.outlier_ratio,
            "duration_seconds": r.duration_seconds,
            "dropbox_path": r.dropbox_path,
            "script": r.script,
        }
        for r in reels
    ]


@mcp.tool()
def get_voice_os(
    pillar: Optional[str] = None,
    tone_mode: Optional[str] = None,
) -> str:
    """Return Sneha's Voice OS prompt block (core values, anti-slop rules, pillar/tone dials, samples)."""
    repo, _ = _get_repo_and_embedder()
    profile = repo.get_voice_profile("sneha")
    if not profile:
        return "Voice OS profile 'sneha' not found in Supabase. Run `script-intel voice sync`."
    samples = repo.list_voice_samples("sneha")
    return build_voice_prompt_block(
        profile=profile,
        pillar=pillar,  # type: ignore[arg-type]
        samples=samples,
        tone_mode=tone_mode,  # type: ignore[arg-type]
    )


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
