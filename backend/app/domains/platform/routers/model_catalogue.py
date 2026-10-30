"""Staff-only catalogue management; model discovery never activates or reprices a model."""
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import PlatformDb, PlatformStaff
from app.core.config import settings
from app.domains.agents.runtime.catalogue import EU_SOVEREIGN
from app.domains.platform.schemas import CatalogueControls, ModelWrite, Provider
from app.domains.platform.services.catalogue_store import PROVIDERS, clear_catalogue_cache
from app.domains.usage.services.audit import record_audit
from app.models.model_catalogue import CatalogueModel, CatalogueSettings

router = APIRouter(prefix="/platform/model-catalogue", tags=["platform"])


def describe(row):
    """Return reviewed metadata, never deployment credentials."""
    return {**row.configuration, "id": row.id, "provider": row.provider,
            "provider_model_id": row.provider_model_id, "label": row.label, "status": row.status,
            "revision": row.revision, "last_seen_at": row.last_seen_at, "updated_at": row.updated_at,
            "profile": PROVIDERS[row.provider]["profile"]}


async def locked_settings(db):
    row = await db.scalar(select(CatalogueSettings).where(CatalogueSettings.id == 1)
                          .with_for_update().execution_options(populate_existing=True))
    if row is None:
        raise HTTPException(503, "Initialize the catalogue database first.")
    return row


@router.get("")
async def list_catalogue(user: PlatformStaff, db: PlatformDb):
    state = await db.get(CatalogueSettings, 1)
    rows = await db.scalars(select(CatalogueModel).order_by(CatalogueModel.provider, CatalogueModel.id))
    return {"generation": state.generation, "default_model_id": state.default_model_id,
            "models": [describe(row) for row in rows],
            "providers": [{"id": name, "configured": bool(getattr(settings, definition["key"], "")),
                           **state.provider_sync.get(name, {})} for name, definition in PROVIDERS.items()]}


@router.post("/models", status_code=201)
async def create_model(body: ModelWrite, user: PlatformStaff, db: PlatformDb):
    state = await locked_settings(db)
    row = CatalogueModel(id=body.id, provider=body.provider, provider_model_id=body.provider_model_id,
                         label=body.label, status=body.status, configuration=_configuration(body),
                         revision=1, updated_by=str(user.id))
    db.add(row)
    state.generation += 1
    try:
        await record_audit(db, actor_email=user.email, actor_user_id=user.id, action="model_catalogue.create",
                           target_type="model_catalogue", target_id=row.id, after=body.model_dump(exclude={"expected_revision"}))
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, "This model ID or provider model already exists.") from exc
    clear_catalogue_cache()
    await db.refresh(row)
    return describe(row)


def _configuration(body):
    return body.model_dump(exclude={"id", "provider", "provider_model_id", "label", "status", "expected_revision"})


@router.put("/models/{model_id:path}")
async def update_model(model_id: str, body: ModelWrite, user: PlatformStaff, db: PlatformDb):
    state = await locked_settings(db)
    row = await db.get(CatalogueModel, model_id)
    if row is None:
        raise HTTPException(404, "Model not found.")
    if body.expected_revision != row.revision:
        raise HTTPException(409, "Model changed. Reload the catalogue before saving.")
    if (body.id, body.provider, body.provider_model_id) != (row.id, row.provider, row.provider_model_id):
        raise HTTPException(422, "Routing identity is immutable. Add another model instead.")
    if row.id == state.default_model_id and body.status != "active":
        raise HTTPException(409, "Choose another active default before deprecating or retiring this model.")
    before = describe(row)
    configuration = _configuration(body)
    for key in ("cost_per_1k_cache_read", "cost_per_1k_cache_write", "cache_write_rates"):
        if key not in body.model_fields_set and key in row.configuration:
            configuration[key] = row.configuration[key]
    row.label, row.status, row.configuration = body.label, body.status, configuration
    row.revision += 1
    row.updated_at, row.updated_by = datetime.now(UTC), str(user.id)
    state.generation += 1
    await record_audit(db, actor_email=user.email, actor_user_id=user.id, action="model_catalogue.update",
                       target_type="model_catalogue", target_id=row.id,
                       before={key: value for key, value in before.items() if key not in {"updated_at", "last_seen_at"}},
                       after=body.model_dump(exclude={"expected_revision"}))
    await db.commit()
    clear_catalogue_cache()
    return describe(row)


@router.put("/settings")
async def update_controls(body: CatalogueControls, user: PlatformStaff, db: PlatformDb):
    state = await locked_settings(db)
    if state.generation != body.generation:
        raise HTTPException(409, "Catalogue changed. Reload before saving controls.")
    row = await db.get(CatalogueModel, body.default_model_id)
    if row is None or row.status != "active" or PROVIDERS[row.provider]["profile"] != EU_SOVEREIGN:
        raise HTTPException(422, "The default must be an active EU-sovereign model.")
    if not getattr(settings, PROVIDERS[row.provider]["key"], ""):
        raise HTTPException(422, "Configure the provider credential before choosing this default.")
    state.default_model_id = row.id
    provider_sync = {name: dict(value) for name, value in state.provider_sync.items()}
    for name, enabled in body.automatic_sync.items():
        provider_sync.setdefault(name, {})["automatic_sync"] = enabled
    state.provider_sync = provider_sync
    state.generation += 1
    await record_audit(db, actor_email=user.email, actor_user_id=user.id, action="model_catalogue.settings",
                       target_type="model_catalogue", default_model_id=row.id, automatic_sync=body.automatic_sync)
    await db.commit()
    clear_catalogue_cache()
    return {"generation": state.generation}


@router.post("/providers/{provider}/sync")
async def discover_models(provider: Provider, user: PlatformStaff, db: PlatformDb):
    from app.domains.platform.services.catalogue_discovery import sync_provider
    return await sync_provider(db, provider, actor=user)
