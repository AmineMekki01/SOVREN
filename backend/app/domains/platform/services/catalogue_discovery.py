"""Bounded provider model discovery. IDs are observations, not approval or pricing."""
import hashlib
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select

from app.clients.model_discovery import provider_models
from app.domains.platform.services.catalogue_store import PROVIDERS, clear_catalogue_cache
from app.models.model_catalogue import CatalogueModel, CatalogueSettings

async def sync_provider(db, provider, *, actor=None):
    """Atomically save a complete discovery; preserve all reviewed metadata and missing IDs."""
    await db.commit()  # Release the connection before network IO.
    now = datetime.now(UTC)
    error = None
    try:
        observed = await provider_models(provider)
    except HTTPException as exc:
        error, observed = exc, {}
    state = await db.scalar(select(CatalogueSettings).where(CatalogueSettings.id == 1)
                            .with_for_update().execution_options(populate_existing=True))
    if state is None:
        raise HTTPException(503, "Catalogue database is not initialized.")
    sync = {name: dict(value) for name, value in state.provider_sync.items()}
    status = sync.setdefault(provider, {})
    status["last_attempt_at"] = now.isoformat()
    status["last_error"] = error.detail if error else None
    added = 0
    if not error:
        known = {(row.provider, row.provider_model_id): row
                 for row in await db.scalars(select(CatalogueModel))}
        ids = {row.id for row in known.values()}
        for external, label in observed.items():
            row = known.get((provider, external))
            if row is None:
                candidate = external.lower()
                if candidate in ids or candidate.startswith(("local:", "platform:", "openai/", "anthropic/", "mistral/", "scaleway/")) or len(candidate) > 100:
                    candidate = f"{provider}:{hashlib.sha256(external.encode()).hexdigest()[:32]}"
                row = CatalogueModel(id=candidate, provider=provider, provider_model_id=external, label=label,
                                     status="pending", configuration={}, revision=1)
                db.add(row)
                ids.add(candidate)
                added += 1
            row.last_seen_at = now
        status.update(last_sync_at=now.isoformat(), discovered_count=len(observed))
    state.provider_sync = sync
    state.generation += 1
    if actor:
        from app.domains.usage.services.audit import record_audit
        await record_audit(db, actor_email=actor.email, actor_user_id=actor.id,
                           action="model_catalogue.discovery", target_type="model_catalogue", target_id=provider,
                           added=added, failed=error is not None)
    await db.commit()
    clear_catalogue_cache()
    if error:
        raise error
    return {"added": added, "observed": len(observed)}


async def sync_enabled_providers():
    """Discover only providers explicitly enabled by staff; never activate new models."""
    from app.db.celery_session import get_celery_session_factory
    async with get_celery_session_factory()() as db:
        state = await db.get(CatalogueSettings, 1)
        enabled = [provider for provider, status in (state.provider_sync if state else {}).items()
                   if provider in PROVIDERS and status.get("automatic_sync") is True]
        results = {}
        for provider in enabled:
            try:
                results[provider] = await sync_provider(db, provider)
            except HTTPException as exc:
                results[provider] = {"failed": True, "status": exc.status_code}
        return results
