# Script Intelligence

Bottom-up **Learn First** script pattern discovery, **Voice OS**, and **pgvector Hybrid RAG** over Sneha's Instagram reel corpus in Supabase (`public.ig_reels`).

## What We Have Built So Far

### 1. Supabase Schema (all `si_*` tables have RLS enabled, `service_role` only)
Migrations under `supabase/migrations/`:
- `001_script_intelligence.sql`:
  - `public.si_reel_dissections` — open-ended per-reel dissections (Whisper-aligned beats, deterministic pacing `wpm` / `hook_seconds` / `first_turn_seconds` / `pause_ratio`, hook/body/CTA moves & formulas, 6 pillars, delivery style)
  - `public.si_pattern_runs` — metadata + empirical top-quartile stats + frontier insights for each discovery run
  - `public.si_patterns` — modular discovered patterns across 3 independent dimensions (`hook`, `body_framework`, `cta`), ranked by `median_outlier_ratio` and flagged `is_creator_signature` (`creator_count < 2`)
  - `public.si_creator_profiles` — creator-level rollup (`primary_pillar`, `secondary_pillars`, `reference_role`, signature moves, WPM, `study_note`)
- `002_voice_os.sql`:
  - `public.si_voice_profiles` — Sneha's core identity, values, speaking cadence, 21+ banned phrases, jargon → plain-human translations, structural rules, 6 pillar registers, and 5 explicit `tone_modes`
  - `public.si_voice_samples` — raw draft/yap → approved script pairs (6 seeded samples from Sneha's real drafts)
- `003_rag_pgvector.sql`:
  - Enables `vector` extension in `extensions` schema
  - Adds `tone_mode`, `goal`, pattern FK links (`hook_pattern_id`, `body_pattern_id`, `cta_pattern_id`), and `embedding extensions.vector(1536)` + HNSW cosine indexes across `si_reel_dissections`, `si_patterns`, and `si_voice_samples`
  - Adds `tone_modes`, `delivery_styles`, `goals`, and empirical `best_paired_with` co-occurrence on `si_patterns`
  - Adds 3 `SECURITY INVOKER` Hybrid RAG RPCs (`service_role` execute only):
    - `public.match_script_patterns` (semantic similarity + `outlier_ratio` boost + pillar/tone filters)
    - `public.match_reference_reels` (semantic similarity + `outlier_ratio` boost + pillar/tone/delivery filters)
    - `public.match_voice_samples` (semantic similarity + pillar/tone bonuses)

### 2. Current Corpus Status
- **Source corpus (`ig_reels`)**: grew to **~2,141 English transcribed reels across 159 creators** (legacy `ig_*` tables still have RLS disabled — separate decision).
- **Dissected (`si_reel_dissections`)**: **1,205 reels across 130 creators** (pilot 30 + full batch 1,173; ~63 transient Cloudflare 400 stragglers + ~936 newly scraped reels can be processed anytime with `dissect --all`, which skips already-analyzed v1 reels).
- **Latest discovery run (`004cb884-0022-45c2-b0ea-fecd9c6dacad`)**: **46 multi-creator patterns** (`20` Hooks, `17` Body Frameworks, `9` CTAs; 0 dropped reels — 1 body cluster of 78 reels preserved as `Unclustered`).
- **Creator profiles (`si_creator_profiles`)**: **130 creators profiled**.
  - Pillar coverage gap: `personal` (53), `business_audit` (31), `growth_in_the_wild` (22), `ai` (11), `app_audit` (6 — thin), **`data` (2 — biggest gap)**.
- **Voice OS (`voice/voice_os.json` & `voice/voice_os.md`)**: 5 Tone Modes (`personal_reflective`, `conversational_storyteller`, `calm_authoritative`, `over_the_shoulder_demo`, `playful_trojan_horse`) + 6 approved samples (`toronto_intro_vo`, `ai_four_bets`, `steal_from_apps_phone_numbers`, `vu_forno_phone_numbers`, `apple_wifi_two_users_vo`, `agatha_christie_house_of_cards_vo`).

### 3. Tiered Model Strategy (`config.py`)
Automatically resolves keys injected by Infisical:
- **Cheap tier**: `gemini-2.5-flash` if `GEMINI_API_KEY`/`GOOGLE_API_KEY` set, else `openai:gpt-4.1-mini`
- **Embedding tier**: `openai:text-embedding-3-small` if `OPENAI_API_KEY` set, else `gemini-embedding-001`
- **Frontier tier**: `gemini-2.5-pro` if Gemini key set, else `openai:gpt-4.1`
- Infisical currently injects `OPENAI_API_KEY` only (override anytime via `SI_CHEAP_MODEL`, `SI_EMBEDDING_MODEL`, `SI_FRONTIER_MODEL` or CLI flags).

### 4. Commands (CLI & MCP)
> Note: if editable `.pth` resolution fails in a shell, prefix with `PYTHONPATH=services/script_intelligence/src`.

```bash
# Offline unit tests
services/script_intelligence/.venv/bin/pytest services/script_intelligence/tests

# Check keys, resolved models, and DB counts
infisical run -- env PYTHONPATH=services/script_intelligence/src services/script_intelligence/.venv/bin/script-intel check

# Dissect remaining / new reels & re-run full discovery + creator scorecard
infisical run -- env PYTHONPATH=services/script_intelligence/src services/script_intelligence/.venv/bin/script-intel run-full --concurrency 14

# Sync Voice OS edits from voice/voice_os.json -> voice_os.md + Supabase
infisical run -- env PYTHONPATH=services/script_intelligence/src services/script_intelligence/.venv/bin/script-intel voice sync

# Print Voice OS prompt block
PYTHONPATH=services/script_intelligence/src services/script_intelligence/.venv/bin/script-intel voice show --pillar personal --tone personal_reflective

# Build/refresh Hybrid RAG (tone/goal backfill + pattern links + co-occurrence + pgvector embeddings)
infisical run -- env PYTHONPATH=services/script_intelligence/src services/script_intelligence/.venv/bin/script-intel rag index

# Query Hybrid RAG from CLI
infisical run -- env PYTHONPATH=services/script_intelligence/src services/script_intelligence/.venv/bin/script-intel rag query "café regulars phone numbers" --pillar business_audit --tone conversational_storyteller

# Start FastMCP server (stdio) for local Claude / Antigravity
infisical run -- env PYTHONPATH=services/script_intelligence/src services/script_intelligence/.venv/bin/script-intel-mcp

# Start FastAPI HTTP + Streamable HTTP /mcp server (Railway / Cloud Run / remote Claude.ai)
infisical run -- env PYTHONPATH=services/script_intelligence/src services/script_intelligence/.venv/bin/script-intel serve --port 8080
```

MCP tools exposed in `src/script_intelligence/mcp_server.py` (and mounted at `/mcp` and optional `/mcp/<MCP_PATH_TOKEN>` in `src/script_intelligence/api.py`):
- `retrieve_script_context(draft_or_idea, pillar, tone_mode, delivery_style, top_k)`
- `list_patterns(dimension, pillar, tone_mode)`
- `get_pattern_examples(pattern_slug, limit)`
- `get_voice_os(pillar, tone_mode)`

HTTP REST routes in `src/script_intelligence/api.py`:
- `GET /health` (unauthenticated)
- `POST /v1/rag/query`
- `GET /v1/patterns`
- `GET /v1/patterns/{pattern_slug}/examples`
- `GET /v1/voice`

Env vars for remote deployment: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `OPENAI_API_KEY` (or Gemini key), `SERVICE_API_KEY` (Bearer auth for `/v1/*` and `/mcp`), and optional `MCP_PATH_TOKEN` (secret URL suffix for Claude.ai custom connectors).

## Bugs Found & Lessons Learned
| Issue | Root cause | Fix / rule |
|---|---|---|
| Silent truncation at 1,000 rows | PostgREST default row limit | Paginate every read with `.range(offset, offset + 999)` in `repository.py` |
| Pilot `delivery_style` tagged 30/30 as `talking_head` | Whisper transcripts carry no visual framing | Explicitly default to `unclear` unless transcript/caption gives concrete cues |
| Giant snowball clusters under `average` linkage | Average cosine linkage absorbs loosely related reels | Use Ward linkage on L2-normalized vectors + silhouette scoring on cosine distance |
| `insights_markdown` wrapped in code fence | LLM output formatting drift | Strip outer fences and leading `## insights_markdown` headings before saving |
| SaaS/tutorial voice on informational reels | Listing "Step 1, Step 2, Step 3" sounds robotic | Anti-lecturing rule in Voice OS: lead with empathy, real-life scene, or over-the-shoulder demo |
| Infisical & pip in sandbox | Sandbox blocks keychain/network | Run only `infisical run` / `pip install` outside sandbox; keep `pytest` offline |
| Editable `.pth` skipped in some shells | macOS / venv `.pth` lookup quirk | Always document `PYTHONPATH=services/script_intelligence/src` fallback |
| Brief Cloudflare 400 burst on concurrent upserts | `supabase-py` sync HTTP/2 client (`hpack` header table) is NOT thread-safe across worker threads, causing corrupted frames / `deque mutated during iteration` | Serialize all PostgREST calls with `threading.Lock` inside `SupabaseScriptIntelRepository._with_retry` (LLM calls stay parallel) |
