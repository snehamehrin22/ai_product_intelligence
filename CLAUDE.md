# AI Product Intelligence

Conventions for agents, services, and research tools in this repository.

## Structure
- `services/` — Reusable invokable services (HTTP API, MCP, CLI). Primary: `services/instagram_reels/`.
- `agents/` — Standalone research agents (`cafe-review-intelligence`, `reddit_sentiment_analyzer`, `research_agent`).
- `tools/` — Batch / one-off research tools (`analytics_funnel_capture`, `reel_framework_library`).
- `shared/` — Shared helpers (`agent_utils`, `project_bootstrap`).
- `docs/plans/` — Architecture designs and implementation plans.

## Engineering Rules
- **Schemas first**: Pydantic models are the single source of truth; validate all external API and LLM outputs.
- **Logic vs execution**: Keep pure/injectable logic under `src/<pkg>/`; entry points live in `api.py`, `mcp_server.py`, `cli.py`, or `scripts/`.
- **Secrets via Infisical**: Never commit `.env` or API keys. Run services and scripts with `infisical run -- <command>`.
- **Offline tests first**: Depend on Protocols/dependency injection so `pytest` runs fast, offline, and at \$0 spend using fakes.
- **Apify Instagram quirks**:
  - Always read `videoPlayCount` for views (`videoViewCount` is returned as `None`).
  - Never hardcode per-reel Apify prices; check remaining monthly credit before scraping runs.
  - Handle normalization: lowercase, strip `@` and URLs, validate `^[a-z0-9._]{1,30}$`.
