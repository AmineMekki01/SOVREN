# Upgrading and operator notes

Notes for people running an existing Sovren database: model catalogue management,
additive upgrade scripts and migrations.

## Migrations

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
not total-bill savings. Provider-native hints use tenant/conversation-scoped
opaque keys where supported; no generated answer is served from an application
response cache. Extended provider cache retention is not enabled. The local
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

For an already initialized development database, also run:

```bash
docker compose exec backend uv run python -m scripts.upgrade_agent_flexibility
```

This additive upgrade preserves revision `0001`, rows and billing history, and
pins existing skill assignments to their current revision.

The coding agent has been removed. A database created before that still holds
its tables; preview them, then drop them explicitly (chat history is kept):

```bash
docker compose exec backend uv run python -m scripts.drop_coding_tables          # preview
docker compose exec backend uv run python -m scripts.drop_coding_tables --apply  # drop
```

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
