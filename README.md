# Agentic Company Platform

![alt text](image.png)

Internal AI platform for company use. A chat interface backed by LangGraph agents, a RAG pipeline over documents pulled from Notion, Google Drive and S3, a Jira integration for filing tickets from a conversation, and tools for admins to build, test and monitor agents.

## Stack

- **Backend:** FastAPI (Python 3.12), SQLAlchemy async ORM, Alembic migrations
- **Frontend:** React 19, Vite, TailwindCSS, Zustand
- **Agent engine:** LangGraph with PostgreSQL checkpointing
- **Vector store:** Qdrant (dense + sparse hybrid search, native RRF fusion)
- **Task queue:** Celery with Redis
- **LLMs:** OpenAI models plus tenant-configured, OpenAI-compatible customer endpoints
- **Infra:** Docker Compose

## Architecture

### Backend (`backend/`)

**Agent runtime** (`app/agents/`): a compiled LangGraph that routes each message to an agent node. Agents are rows in the `agent_settings` table (slug, system prompt, model, tools, knowledge sources) and can be edited as a draft, then published. Every published version is kept, so an agent can be rolled back.

**Agent memory** (`app/services/memory.py`): optional, one switch per agent. The agent remembers facts, preferences and commitments about each user, merges duplicates, and updates a fact instead of contradicting itself when something changes (e.g. a job change keeps the old fact as history and marks it no longer current). Each memory keeps a link back to the exact message it came from, so the agent can quote the original conversation when asked to recall something specific. Old, unused memories fade over time through a weekly cleanup task. When memory is on, the agent also checks its own draft reply against what it knows before sending, and rewrites it if it contradicts itself.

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
   This pre-launch development repo intentionally keeps one baseline migration, `backend/alembic/versions/0001_initial_schema.py`, and edits it in place. If your local database already applied the baseline before a schema change, `upgrade head` does not re-run it. To rebuild a disposable dev database, reset it with:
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
