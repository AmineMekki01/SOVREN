"""Database snapshots shared by HTTP, workers and synchronous model consumers."""
from contextlib import asynccontextmanager
from dataclasses import fields

from fastapi import HTTPException
from sqlalchemy import select

from app.clients.model_discovery import PROVIDER_ENDPOINTS
from app.domains.agents.runtime import catalogue
from app.models.model_catalogue import CatalogueModel, CatalogueSettings

PROVIDERS = {name: {**PROVIDER_ENDPOINTS[name], "profile": profile} for name, profile in {
    "openai": catalogue.FRONTIER, "anthropic": catalogue.FRONTIER,
    "mistral": catalogue.EU_SOVEREIGN, "scaleway": catalogue.EU_SOVEREIGN,
}.items()}
_cached = None


def clear_catalogue_cache():
    """Invalidate local metadata after a staff write; other workers check the DB generation."""
    global _cached
    _cached = None


def model_entry(row):
    """Build routing metadata only from reviewed fields and fixed provider routes."""
    provider = PROVIDERS[row.provider]
    allowed = {field.name for field in fields(catalogue.ModelEntry)}
    configuration = {key: value for key, value in row.configuration.items() if key in allowed}
    configuration["context_window"] = configuration.get("context_window") or 0
    configuration["cache_write_rates"] = tuple(sorted((configuration.get("cache_write_rates") or {}).items()))
    configuration["reasoning_efforts"] = tuple(dict.fromkeys(
        str(level) for level in (configuration.get("reasoning_efforts") or [])
        if str(level) in {"low", "medium", "high", "xhigh", "max"}
    ))
    route = "responses/" if row.provider == "openai" and row.configuration.get("use_responses_api") else ""
    return catalogue.ModelEntry(
        **{key: value for key, value in configuration.items()
           if key not in {"id", "litellm_model", "api_key_setting", "profile", "jurisdiction", "label", "status"}},
        id=row.id, litellm_model=f"{row.provider}/{route}{row.provider_model_id}",
        api_key_setting=provider["key"], profile=provider["profile"],
        jurisdiction=catalogue._L2 if provider["profile"] == catalogue.FRONTIER else catalogue._L3,
        label=row.label, status=row.status,
    )


async def load_catalogue(db):
    """Load an immutable snapshot, checking a DB generation before reusing cached rows."""
    global _cached
    for _ in range(2):
        state = (await db.execute(select(CatalogueSettings.generation, CatalogueSettings.default_model_id)
                                  .where(CatalogueSettings.id == 1))).first()
        if not state:
            raise HTTPException(503, "Model catalogue database is not initialized. Run the non-destructive catalogue upgrade.")
        key = (db.bind, state[0])
        if _cached and _cached[0] == key:
            return _cached[1]
        rows = list(await db.scalars(select(CatalogueModel).order_by(CatalogueModel.id).execution_options(populate_existing=True)))
        generation = await db.scalar(select(CatalogueSettings.generation).where(CatalogueSettings.id == 1))
        if generation != state[0]:
            continue
        snapshot = catalogue.CatalogueSnapshot(tuple(model_entry(row) for row in rows), state[1], generation)
        _cached = (key, snapshot)
        catalogue._last_loaded = snapshot
        return snapshot
    raise HTTPException(503, "Model catalogue changed during loading. Retry the request.")


@asynccontextmanager
async def catalogue_scope(db, *, force=False):
    """Pin rates and capabilities for an execution; provider calls still check retirement."""
    if catalogue._snapshot.get() is not None and not force:
        yield
        return
    token = catalogue._snapshot.set(await load_catalogue(db))
    try:
        yield
    finally:
        catalogue._snapshot.reset(token)


async def assert_model_runnable(model_id):
    """Recheck lifecycle immediately before inference, including in existing agent runs."""
    from app.db.session import async_session_factory
    async with async_session_factory() as db:
        snapshot = await load_catalogue(db)
    entry = snapshot.lookup(model_id)
    if entry is None or entry.status not in {"active", "deprecated"}:
        raise HTTPException(422, "The selected model is unavailable or retired. Ask Sovren staff to configure an active model.")


async def initialize_catalogue():
    """Pin database metadata for a standalone async process before synchronous lookups."""
    from app.db.session import async_session_factory
    async with async_session_factory() as db:
        catalogue._snapshot.set(await load_catalogue(db))
