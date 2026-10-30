# Agentic Company Platform

![alt text](image.png)

Internal AI platform for company use. A chat interface backed by LangGraph agents, a RAG pipeline over documents pulled from Notion, Google Drive and S3, a Jira integration for filing tickets from a conversation, and tools for admins to build, test and monitor agents.

## Stack

- **Backend:** FastAPI (Python 3.12), SQLAlchemy async ORM, Alembic migrations
- **Frontend:** React 19, Vite, TailwindCSS, Zustand
- **Agent engine:** LangGraph with PostgreSQL checkpointing
- **Vector store:** Qdrant (dense + sparse hybrid search, native RRF fusion)
- **Task queue:** Celery with Redis
- **LLMs:** Staff-managed OpenAI, Anthropic, Mistral and Scaleway models, plus tenant-owned OpenAI-compatible endpoints
- **Infra:** Docker Compose

## Staff Model Catalogue

Manage shared models in **Sovren staff platform > LLM settings > Manage models**.
Definitions, capabilities, base token rates and lifecycle states are stored in
PostgreSQL, not a runtime Python list. Existing agent selections are preserved.

- Discover models from configured OpenAI, Anthropic, Mistral and Scaleway accounts, or add an exact API ID manually.
- Review limits, capabilities, prices and the OpenAI Responses option before activation. Discovery creates pending records only.
- Deprecated models remain usable by existing bindings but cannot be newly selected. Retired models block new invocations, including previously constructed model instances.
- Opt-in daily discovery requires the Celery worker and Beat scheduler. It never changes reviewed prices, activates models or retires IDs missing from a response.
- Prices are versioned base-rate estimates. Historical usage keeps its recorded cost; cached-token, long-context and regional billing adjustments are not automatically inferred.

Mistral discovery and inference use `https://api.eu.mistral.ai/v1` to match the
EU-sovereign provider policy. The global endpoint does not guarantee inference
location. Mistral documents EU/EFTA-region processing, not France-only hosting
or regional storage for all control-plane data. Reviewed prices must include its
10% regional surcharge. Third-party weights hosted by Mistral use provider
`mistral` and `MISTRAL_API_KEY`, not the original model developer's API.

For an existing development database, keep Postgres running and apply the
repeatable, non-destructive upgrade with a one-off container. It also works when
the backend cannot start before the upgrade. Restart services when jobs are idle.
This retains revision `0001` and does not delete application data:

```bash
docker compose run --rm --no-deps backend uv run python -m scripts.upgrade_model_catalogue
docker compose restart backend celery-worker celery-beat
```

Cache-aware usage adds nullable counters to existing usage records. For an
already initialized development database, apply the additive upgrade before
restarting backend and workers:

```bash
docker compose exec backend uv run python -m scripts.upgrade_cache_usage
```

It retains revision `0001` and does not backfill or reprice historical usage.
In Sovren staff platform, review cached-read and cache-write prices under
LLM settings, Manage models. Rates use USD per million tokens in the editor
and must include applicable regional surcharges. Blank means unknown, not free.
Observed cache usage without its required reviewed price is marked unpriced
and excluded from credit totals until pricing is configured for future calls.
Existing rows are never recalculated automatically.

Platform usage shows cached-input share and reporting coverage. Historical
records with no cache counters are unknown, not cache misses. This share is
not total-bill savings. Coding requests preserve their initial prompt/history
prefix and append freshly authorized live context after history. Provider-native
hints use tenant/conversation-scoped opaque keys where supported; no generated
answer, terminal command or verification result is served from an application
response cache. Extended provider cache retention is not enabled.

Coding conversations include an on-demand **Session cost and prompt cache**
panel, with per-model totals and recent calls. It separates unknown cache data
and unpriced calls; only platform staff can see provider USD costs. Fixed coding
guidance stays at the start of the runtime prompt, repository instruction changes
remain chronological, and older history is bounded while the active turn is
preserved. Output and command receipts remain retrievable.
`coding_workspace(operation="read_output")` retrieves bounded saved command
output without executing or verifying anything again. The local
`docs/prompt-caching-and-cost-controls.md` guide records the request layout,
provider behavior, measurement steps and limitations.

Skill bundles and declarative extensions use the existing admin controls:

- **Admin → Skills** imports a root `SKILL.md` or ZIP bundle, previews resources,
  publishes immutable revisions, and restores earlier content as a new revision.
  **Agents → Skills** pins an assigned revision; published agents require publishing
  their assignment draft. Skill bodies/resources load through `read_skill` on demand.
- **Staff → Extensions** approves exact tool/MCP bundle versions and policy hooks.
  **Admin → Extensions** binds approved versions to existing tenant tools. No npm
  package or executable plugin is installed into the backend. Existing connector,
  secret, source and workspace permissions still apply; revocation stops old runs.
- Coding workspace controls offer **Continue in a new chat**, retaining files and
  the original workspace baseline. Pending operations and running jobs block
  transfer. Project repository cards offer **Create isolated worktree** in an
  updated desktop: it starts from `HEAD`, retaining uncommitted work in the original
  folder. Plain folders and unborn repositories are never initialized implicitly.

For an already initialized development database, also run:

```bash
docker compose exec backend uv run python -m scripts.upgrade_agent_flexibility
```

This additive upgrade preserves revision `0001`, rows and billing history, and
pins existing skill assignments to their current revision. Native worktree and
handoff features require rebuilding/restarting Sovren desktop; older desktops fail
closed with restart guidance.

`scripts.configure_cache_rates` previews the provider rates reviewed on
2026-10-30; `--apply` explicitly applies them once for future records. It checks
provider identities and refuses to overwrite manually entered cache rates. The
review includes Mistral EU surcharges and an explicit conversion of Scaleway's
published EUR prices using the configured USD/EUR estimate. Unknown Mistral and
Scaleway write tariffs remain unknown. Review current provider prices before
using this dated configuration in another environment.

Fresh databases receive the legacy compatibility seed through the initial
migration. The seed JSON is migration data, never a runtime fallback. Credentials
remain in deployment configuration; tenant-owned model endpoints stay separate.

## Architecture

### Backend (`backend/`)

**Agent runtime** (`app/agents/`): a compiled LangGraph that routes each message to an agent node. Agents are rows in the `agent_settings` table (slug, system prompt, model, tools, knowledge sources) and can be edited as a draft, then published. Every published version is kept, so an agent can be rolled back.

**Agent memory** (`app/services/memory.py`): optional, one switch per agent. The agent remembers facts, preferences and commitments about each user, merges duplicates, and updates a fact instead of contradicting itself when something changes (e.g. a job change keeps the old fact as history and marks it no longer current). Each memory keeps a link back to the exact message it came from, so the agent can quote the original conversation when asked to recall something specific. Old, unused memories fade over time through a weekly cleanup task. In the shared agent graph, the separate pre-send memory review has three per-agent policies: `always` (default), `skip_quick` (mid and deep only), and `deep_only`. Auto follows the effective response mode. Skipping review avoids a model call and possible revision while retaining memory recall and background storage. Configure it under an agent's Overview tab, save the draft, and publish. Deep reflection still runs in deep mode; a successful reflection continues to the selected memory policy. Dedicated deep-research WebSocket runs use their own pipeline.

Memory also guides work before the answer: authenticated account name/occupation are available to memory-enabled routing; the selected agent retrieves only its own memories for that user before planning/tool calls. Semantic memory search uses a 0.35 similarity floor, and the bounded SQL fallback requires topic overlap (or a response-style preference) instead of filling the prompt with unrelated important facts. Superseded entries appear only for possible look-back requests; memory dates remain visible, and current instructions override stored preferences. Search rewriting in mid/deep modes uses a bounded memory context; quick mode still skips rewriting and uses memory in its existing tool-planning call. Shared-graph deep-research agents receive that context for clarification and research planning. No new database or model call is added for the account profile.

Recall detection uses inexpensive English/French patterns first. Quick mode never calls a recall-classification model; mid/deep may classify ambiguous look-back phrasing only when a relevant memory has a source exchange to hydrate. Unrecognized quick-mode recall phrasing may receive the stored summary rather than an exact quote. The SQL fallback is lexical, so paraphrases depend on semantic retrieval; the similarity floor should be tuned with retrieval evaluations. Final verification remains separately configurable as described above. Memory contexts are cleared on each chat turn and when memory is unavailable; source and agent permissions are still enforced by the server.

**RAG pipeline** (`app/services/rag.py`): documents are split into chunks, embedded, and stored in Qdrant. A search combines a semantic (embedding) search and a keyword search, then reranks the combined results before handing them to the agent. Answers link back to the original document.

**Knowledge sources and connectors** (`app/services/gdrive.py`, `notion.py`, `s3.py`): a knowledge source is a named, syncable set of documents (a Drive folder, a Notion database or page tree, an S3 bucket/prefix) tied to one saved, encrypted connector credential. Syncing is incremental by default: only new or changed files are re-processed, and files removed from the source are removed from the index too. PDF, Word, text, Markdown, CSV and Excel files are supported; CSV/Excel rows are converted to plain text tables rather than dumped as raw data.

**Jira** (`app/services/jira.py`): not part of the RAG index. From a chat conversation, an admin can ask the agent to draft a ticket summary and description, review it, and create the real Jira issue through the Jira REST API.

**Agent workflows** (`app/api/agent_workflows.py`): an optional fixed pipeline for one agent, defined as a set of steps with explicit inputs and outputs (a step can reference the original message or the output of an earlier step). When enabled, the agent runs this pipeline instead of its normal free form reasoning.

**Skills** (`app/api/admin_skills.py`): reusable written instructions an agent can pull in on demand, shared across agents or private to one. The agent only sees a skill's name and short description in its prompt, and fetches the full instructions only when it decides they're relevant, keeping the prompt short.

**Agent evaluation** (`app/api/agent_eval.py`): question and expected answer pairs grouped into test sets per agent. Running a test set replays each question through the real agent and scores the answer for correctness, relevance and faithfulness to the retrieved sources. Runs can be triggered manually or on a schedule.

**Agent templates** (`app/data/agent_templates/`): ready made starting configurations (chat assistant, general router, finance, HR, IT support, deep research) an admin can deploy in one step to get a new, unpublished agent to review and adjust.

**Usage and budgets** (`app/services/token_tracker.py`): every LLM call is logged with token counts and estimated cost. Admins can set a monthly budget per user or per agent; going over it shows a warning in the chat but does not block the request.

**Feedback** (`app/api/feedback.py`): thumbs up or down on any assistant reply, with an optional comment and screenshot, snapshotting the conversation at the time.

**Health** (`app/api/health.py`, `admin_status.py`): checks that the database, Qdrant and Redis are reachable, and gives admins a combined view of that plus every knowledge source's sync status.

### Frontend (`frontend/`)

- **Pages:** chat, and admin screens for agents, agent templates, skills, connectors, knowledge sources, users, LLM models, usage and health.
- **Chat components:** agent switcher, composer, message list, and a memory panel where a user can see, search and delete what an agent remembers about them (only shown for agents with memory turned on).
- **State:** Zustand for auth and global state.
- **API client:** `src/lib/api.ts` handles REST calls and reads the SSE chat stream.

## Services (Docker Compose)

| Service | Role | Port |
|---|---|---|
| `postgres` | Primary database | 5433 |
| `qdrant` | Vector database | 6333 |
| `redis` | Celery broker/cache | 6379 |
| `backend` | FastAPI app | 8000 |
| `frontend` | Vite dev server | 5173 |
| `celery-worker` | Background task worker | - |
| `celery-beat` | Periodic task scheduler | - |

## Setup

1. **Copy environment variables:**
   ```bash
   cp .env.example .env
   # edit .env and fill in API keys (OpenAI and others)
   ```

2. **Run everything:**
   ```bash
   docker compose up --build
   ```
   In the local compose stack, backend Python changes reload automatically and
   frontend changes update through Vite hot-module reload.  A rebuild is only
   needed after changing an image dependency or Dockerfile.  Changes to Celery
   tasks or Beat scheduling require a worker restart instead:
   ```bash
   docker compose restart celery-worker celery-beat
   ```

3. **Run migrations (first time, or after pulling schema changes):**
   ```bash
   docker compose exec backend uv run alembic upgrade head
   ```
   This pre-launch development repo intentionally keeps one baseline migration, `backend/alembic/versions/0001_initial_schema.py`, and edits it in place. If your local database already applied the baseline before a schema change, `upgrade head` does not re-run it. For the memory verification policy column, update an existing database without resetting its data:
   ```bash
   docker compose exec backend uv run python -m scripts.upgrade_memory_verification_policy
   ```
   To rebuild a disposable dev database for other schema changes, reset it with:
   ```bash
   docker compose exec backend uv run alembic downgrade base
   docker compose exec backend uv run alembic upgrade head
   docker compose restart backend
   ```
   **Downgrading drops the application tables and their data.** If your dev database already has the customer-model tables from the short-lived `0002` migration and only its Alembic revision marker is stale, do not downgrade: after confirming those tables exist, run `docker compose exec backend uv run alembic stamp --purge 0001` to update the marker without changing the schema or data.

4. **Seed demo data (optional, first time only):**
   ```bash
   docker compose exec backend uv run python scripts/seed_users.py
   ```
   Creates the admin user from `ADMIN_EMAIL`/`ADMIN_PASSWORD` plus any demo accounts in `backend/scripts/demo_users.json` or the `DEMO_USERS` env var.

5. **Access the app:**
   - Frontend: http://localhost:5173
   - API docs: http://localhost:8000/api/docs

## Key Concepts

- **Agents:** rows in `agent_settings`. Each has a slug, system prompt, model, tools, and optional knowledge sources, and can act as a router or orchestrator that hands off to other agents.
- **Memory:** a single switch per agent (see Architecture above).
- **Knowledge sources:** synced document sets stored in Qdrant, scoped to specific agents.
- **Connectors:** saved, encrypted credentials for Notion, Google Drive, S3 and Jira.
- **Customer model endpoints:** tenant admins can connect a customer-operated OpenAI-compatible endpoint over public HTTPS with an API key, test it, and add its models to agent settings. Calls are restricted to HTTPS port 443. Before each outbound request, the backend resolves the configured hostname, rejects any private, loopback, link-local, or otherwise non-public answer, and pins the socket to the validated IP while preserving TLS hostname verification. Production networking should also deny outbound access to private and cloud-metadata address ranges as defense in depth. See the [LLM Models admin guide](/docs/admin/llm-models).
- **Context modes:** chat supports `quick`, `mid`, and `deep` modes, adjusting how much is retrieved and how large the token budget is.
- **Agent versioning:** agents are edited as a draft and published; every published version is kept and can be restored.

## Logs, traces, and audit (privacy policy & retention)

Three separate stores with three separate retention policies:

- **Application logs → Loki, 7 days** (`infra/loki/loki-config.yml`, `retention_period: 168h`). Logs carry identifiers, counts, durations, model IDs, and error categories only — never prompts, completions, retrieved document/memory content, tool output, SQL text, credentials, or signed URLs. Every emitted line passes through `scrub_log_text` (`app/core/log_safety.py`), which strips URL query strings and credential values even from rendered exception tracebacks. This holds for every tenant regardless of tracing mode — `masked`/`off` protects Langfuse, not just Loki.
- **Langfuse traces → `langfuse_trace_retention_days`, default 30 days** (`app/core/config.py`), purged daily by the `purge-old-traces` Celery task (`app/domains/usage/tasks.py`) and wiped on tenant deletion. Trace *content* is gated per tenant by `tracing_mode`: `full` records everything, `masked` keeps structure (latency, tokens, tool names) with content replaced by a placeholder, `off` writes nothing. If a Celery task can't load the tenant's runtime settings it fails closed to `masked`, never to `full`.
- **Audit log → Postgres `audit_log` table** (admin-visible, RLS-scoped). Records actor/action/resource metadata only; sensitive values like Snowflake SQL are stored as a SHA-256 fingerprint + length, not text.
