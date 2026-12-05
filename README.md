<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="frontend/public/Sovren_lockup_dark.svg">
  <img alt="Sovren" src="frontend/public/Sovren_lockup_light.svg" width="260">
</picture>

### AI agents for your company, on infrastructure you control.

Build agents that know your documents and can act in your tools, decide which
jurisdiction your prompts are processed in, and see exactly what every answer cost.

[What it does](#what-it-does) · [Sovereignty](#sovereignty) · [How it's built](#how-its-built) · [Run it](#run-it-locally) · [API](#call-an-agent-from-your-own-code)

</div>

<br>

![A Finance Assistant answer with numbered citations and the list of source documents](frontend/public/docs-images/user/getting-started/03-citations.jpg)

## Why I built this

Most companies want the same thing from AI: an assistant that has read the internal
documents, can look things up in the systems people already use, and doesn't send the
whole lot to a provider nobody chose. Getting there usually means stitching together a
chat UI, a vector database, a handful of connectors and a pile of scripts, then finding
out nobody can say what it costs or why an agent answered the way it did.

Sovren is that stack as one product. An admin sets up an agent in a few minutes, the
team chats with it, and everything in between (retrieval, tools, permissions, cost,
quality) is visible and configurable. It is multi-tenant, runs with Docker Compose, and
the interface is in English and French.

## What it does

### Chat that shows its sources

People pick an agent, or `@mention` one mid-conversation, and choose how hard it should
think: **Auto, Quick, Mid or Deep**. Answers carry numbered citations that link back to
the exact document. Conversations can be searched and organised in folders, files can be
attached to a question, and an agent with memory enabled remembers what you told it,
with a panel where you can see and delete what it knows about you.

### Agents you configure, not code

An agent is a model, a prompt, a set of knowledge sources and a set of tools. Admins
edit a draft, test it, and publish. Every published version is kept and can be restored.

- **Templates** for common roles: general assistant, HR, IT support, finance, legal,
  data analyst and deep research.
- **Routing**: an agent can hand a question to a more specialised one.
- **Skills**: written procedures an agent loads only when it needs them, so prompts stay
  short.
- **Deployment**: publish to everyone or to specific users.

### Knowledge from where it already lives

Connect **Notion, Google Drive or S3**, point at a folder, database or bucket, and sync.
Syncing is incremental: only new and changed files are processed, and files deleted at
the source disappear from the index. PDF, Word, Markdown, text, CSV and Excel are
supported. Search combines dense and sparse vectors in Qdrant, so both meaning and exact
terms match.

### Tools that act

| Tool | What the agent can do |
|---|---|
| Web search | Look up current public information |
| Code execution | Analyse data and draw charts in an isolated sandbox |
| Snowflake | Run read-only queries, limited to the schemas and tables you allow |
| Jira | Create a ticket, list and look up the user's tickets |
| Email | Send a message through your SMTP account |
| S3 | List, read and write objects in a bucket |
| MCP | Use any tool exposed by an MCP server you connect |

Credentials are stored once as encrypted secrets and reused by name. Each tool is marked
read-only or writing, so an admin can see at a glance what an agent is able to change.

### Workflows for the things that must happen in order

When a task shouldn't be left to free-form reasoning, build it as a diagram. Steps can
call an agent, a tool or an external API, reshape data, summarise, branch on a
condition, or pause to ask the user a question and resume with the answer.

![The workflow editor showing an employee offboarding flow with agent, HTTP, question and transform steps](frontend/public/docs-images/admin/workflows/03-editor-canvas.jpg)

### Knowing whether an agent is any good

- **Evaluation**: write questions with expected answers, replay them through the real
  agent, and score correctness, relevance and faithfulness to the sources. Run a test
  set before publishing, or on a schedule.
- **Feedback**: thumbs up or down on any reply, with a comment and a snapshot of the
  conversation.
- **Analytics**: per-agent adoption, retention, error rate and satisfaction.
- **Usage**: every model call is recorded with tokens and cost, with monthly budgets per
  user or per agent.

![The evaluation runs tab of an agent in the admin console](frontend/public/docs-images/admin/agents/13-evaluation-runs-tab.jpg)

### Built for a company, not a demo

Users are invited with a role (user, admin, AI admin or analyst) or sign in through your
identity provider with OIDC. Tenants are isolated in PostgreSQL with row-level security.
An audit log records who changed what, and a status page shows the health of the
database, the vector store, the queue and every knowledge source.

## Sovereignty

Each tenant chooses the jurisdiction its prompts are processed under, and that choice
fences which models its agents are allowed to use.

![The LLM Models settings page with the two sovereignty profiles](frontend/public/docs-images/admin/llm-models/01-settings-tab.jpg)

| Profile | Models | What it means |
|---|---|---|
| **EU Sovereign** | Models served by European providers (Scaleway in France, Mistral's EU endpoint) | EU jurisdiction, outside the reach of the US CLOUD Act |
| **Frontier (EU-resident)** | OpenAI and Anthropic models | Data stays in the EU and is not trained on, but the provider is a US company |

Documents are always embedded and indexed in France, whichever profile is selected. A
company that runs its own models can connect any OpenAI-compatible endpoint and use it
like a built-in model.

The same care applies to what the platform keeps about conversations. Tracing is set per
tenant to full, masked or off. Application logs carry identifiers, counts and durations,
never prompts, answers or document content.

## How it's built

```mermaid
flowchart LR
    U[Web app<br>React] --> API
    D[Desktop app<br>Electron] --> API
    X[Your systems<br>REST · MCP] --> API

    subgraph API[FastAPI]
        G[Agent runtime<br>LangGraph]
        R[Retrieval]
        T[Tools + workflows]
    end

    G --> LLM[Model providers<br>Scaleway · Mistral · OpenAI · Anthropic · your own]
    R --> Q[(Qdrant)]
    T --> SB[Sandbox runner]
    T --> EXT[Snowflake · Jira · S3 · SMTP · MCP]
    API --> PG[(PostgreSQL<br>row-level security)]
    API --> RD[(Redis)] --> W[Celery workers<br>sync · evals · cleanup]
    W --> SRC[Notion · Drive · S3]
    API -.-> OBS[Langfuse · Prometheus · Loki · Grafana]
```

| Layer | Stack |
|---|---|
| **Backend** | Python 3.12, FastAPI, SQLAlchemy (async), Alembic, Celery |
| **Agents** | LangGraph with PostgreSQL checkpointing, streamed to the browser over SSE |
| **Retrieval** | Qdrant hybrid search (dense + sparse, RRF fusion), scoped per tenant |
| **Frontend** | React 19, TypeScript, Vite, Tailwind CSS, Zustand |
| **Desktop** | Electron client with a global hotkey, floating overlay and screen capture |
| **Sandbox** | A separate service that runs analysis code in short-lived, resource-limited containers |
| **Observability** | Langfuse for traces, Prometheus and Grafana for metrics, Loki for logs |
| **Quality** | 180+ backend and 130+ frontend test files, run on every push with GitHub Actions |

```
backend/          FastAPI app, organised by domain: agents, chat, knowledge, connectors,
                  evals, gateway, identity, usage, platform
frontend/         React app: chat, admin console, staff console, built-in documentation
desktop/          Electron client
sandbox-runner/   Isolated code execution service
infra/            Prometheus, Loki, Promtail, Grafana and Postgres configuration
```

For more depth, see [ARCHITECTURE.md](ARCHITECTURE.md). The admin and user guides are
built into the app under `/docs`.

## Run it locally

You need Docker and an API key for at least one model provider.

```bash
cp .env.example .env          # add your provider keys, JWT_SECRET and FERNET_KEY
docker compose up --build
docker compose exec backend uv run alembic upgrade head
docker compose exec backend uv run python scripts/seed_users.py   # optional demo accounts
```

| | |
|---|---|
| App | http://localhost:5173 |
| API reference | http://localhost:8000/api/docs |
| Traces (Langfuse) | http://localhost:3000 |
| Dashboards (Grafana) | http://localhost:3001 |

Backend and frontend reload on change. If you already have a database from an earlier
version, read [UPGRADING.md](UPGRADING.md) first.

## Call an agent from your own code

Any published agent can be exposed with an API key scoped to that one agent.

```bash
curl -X POST https://your-platform.example.com/api/gateway/agents/hr_specialist-1/invoke \
  -H "Authorization: Bearer sovren_sk_..." \
  -H "Content-Type: application/json" \
  -d '{"message":"What is the remote work policy?"}'
```

There is a streaming endpoint as well, and the same key exposes the agent as an MCP
tool, so it can be called from any MCP client.

## Status

Sovren is in active development and has not had an external security audit. Schema and
APIs can still change between versions.

## License

Source available for reference. All rights reserved.
