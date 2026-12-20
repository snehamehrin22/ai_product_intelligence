# Script Intelligence

Bottom-up **Learn First** pattern discovery, **Voice OS**, and **pgvector Hybrid RAG** over transcribed Instagram reels in Supabase (`public.ig_reels`).

Invokable via **CLI**, **local stdio MCP**, or **remote HTTP API + Streamable HTTP `/mcp`** (for Claude.ai web/mobile, Claude Code, Antigravity, and Muse).

## Quickstart

```bash
cd services/script_intelligence
/usr/local/bin/python3.13 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## Run Locally with Infisical

```bash
infisical run -- script-intel check
infisical run -- script-intel run-pilot --limit 30

# Start FastAPI HTTP + remote Streamable HTTP /mcp server
infisical run -- script-intel serve --port 8080
```

## Remote Deployment (Railway or Cloud Run)

Build from [`Dockerfile`](./Dockerfile) and configure these environment variables:

- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- `OPENAI_API_KEY` *(or `GEMINI_API_KEY` / `GOOGLE_API_KEY`)*
- `SERVICE_API_KEY` *(Bearer token protecting `/v1/*` and `/mcp` — e.g. `openssl rand -hex 32`)*
- `MCP_PATH_TOKEN` *(optional secret URL suffix for `/mcp/<MCP_PATH_TOKEN>` so clients without custom Bearer headers, like Claude.ai custom connectors, can connect safely — e.g. `openssl rand -hex 24`)*

## Connect From Anywhere

### 1. Claude.ai Web & iPhone (Custom Connector)
Go to **Settings → Connectors → Add custom connector** and paste:
```text
https://<your-deployed-host>/mcp/<MCP_PATH_TOKEN>
```
*(No OAuth server or custom header required when `MCP_PATH_TOKEN` is set.)*

### 2. Claude Code / Cursor / Antigravity (Remote MCP with Bearer Auth)
```json
{
  "mcpServers": {
    "script-intelligence": {
      "type": "http",
      "url": "https://<your-deployed-host>/mcp",
      "headers": {
        "Authorization": "Bearer <SERVICE_API_KEY>"
      }
    }
  }
}
```

### 3. Muse / Webhooks (HTTP REST)
All `/v1/*` routes require `Authorization: Bearer <SERVICE_API_KEY>` when `SERVICE_API_KEY` is set:
- `GET /health` *(unauthenticated)*
- `POST /v1/rag/query` — `{"draft_or_idea": "...", "pillar": "business_audit", "tone_mode": "conversational_storyteller", "delivery_style": null, "top_k": 4}`
- `GET /v1/patterns?dimension=&pillar=&tone_mode=`
- `GET /v1/patterns/{pattern_slug}/examples?limit=5`
- `GET /v1/voice?pillar=&tone_mode=`
