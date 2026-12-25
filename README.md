# AI Product Intelligence

AI services, research agents, and tools for researching consumer products and turning observations into content.

## Structure

```text
ai_product_intelligence/
├── services/                          # Reusable services (HTTP API, MCP, CLI)
│   ├── instagram_reels/               # Ingest IG reels / top creator outliers -> Dropbox + Supabase
│   ├── script_intelligence/           # Script dissection, Voice OS, and Hybrid RAG
│   ├── taste_studio/                  # Frame.io-style review web app, dual-vector search & clip export
│   └── video_editor/                  # Cloud AI video editor (Remotion + FFmpeg + Dropbox + MCP/HTTP)
├── agents/                            # Standalone AI agents (see agents/README.md)
│   ├── cafe-review-intelligence/      # Google reviews of Toronto cafes -> retention experiments
│   ├── reddit_sentiment_analyzer/     # Brand sentiment from Reddit
│   └── research_agent/                # Observation -> 10-15 research angles
├── tools/                             # Batch & teardown tools
│   ├── analytics_funnel_capture/      # Headless Chromium analytics & funnel teardown tool
│   └── reel_framework_library/        # Corpus of top Instagram reels -> script frameworks
├── shared/
│   ├── agent_utils/                   # Token calculator, validation helpers
│   └── project_bootstrap/             # CLI to scaffold new agent projects
├── docs/plans/                        # Design docs & implementation plans
└── CLAUDE.md                          # Repo conventions
```

## Quickstart (`services/instagram_reels`)

Ingests an Instagram reel URL or a creator's top outlier reels into Dropbox (`Instagram Reference/Reels/<handle>/`) and stores transcripts + performance metrics in Supabase. Invokable via CLI, MCP (Claude Code / Antigravity / remote `/mcp`), or HTTP API (Muse / webhooks).

```bash
cd services/instagram_reels
/usr/local/bin/python3.13 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
infisical run -- ig-reels reel "https://www.instagram.com/reel/<shortcode>/"
```

See [services/instagram_reels/README.md](file:///Users/snehamehrin/Desktop/ai_product_intelligence/services/instagram_reels/README.md) for Infisical secrets, Supabase migration, MCP config, and Railway / Cloud Run deployment.

## Conventions

- **Schemas first**: Pydantic models are the source of truth; never trust raw external or LLM output.
- **Secrets**: Managed via Infisical (`infisical run -- ...`); `.env` is never committed.
- **Tests**: Fast, offline `pytest` using dependency-injected fakes.

## Adding a project

- Reusable invokable service → `services/`
- Agent → `agents/`
- Batch/one-off research tool → `tools/`
- Reusable utility → `shared/`
