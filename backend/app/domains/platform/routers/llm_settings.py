"""Platform LLM settings router."""
import logging

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import DbSession, PlatformStaff
from app.core.tenant_settings_cache import invalidate_platform
from app.domains.agents.runtime.catalogue import EU_SOVEREIGN, FRONTIER, SovereigntyViolation, models_for_profile, validate_model_allowed
from app.domains.platform.schemas import (
    PlatformLLMSettingsOut,
    PlatformLLMSettingsUpdate,
    PlatformModelOption,
    PlatformModelOptions,
)
from app.models import PlatformLLMSettings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/platform/llm-settings", tags=["platform"])


async def _get_or_create(db: DbSession) -> PlatformLLMSettings:
    row = await db.scalar(select(PlatformLLMSettings))
    if row is None:
        row = PlatformLLMSettings()
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return row


@router.get("", response_model=PlatformLLMSettingsOut)
async def get_platform_llm_settings(user: PlatformStaff, db: DbSession) -> PlatformLLMSettingsOut:
    row = await _get_or_create(db)
    return PlatformLLMSettingsOut.model_validate(row)


@router.get("/models", response_model=PlatformModelOptions)
async def list_platform_models(user: PlatformStaff) -> PlatformModelOptions:
    """Every available model, split by sovereignty profile -- unfenced by any
    tenant's own settings, since this picks the models tenants' internal
    calls resolve to, not a model for one tenant's own use."""

    def _options(profile: str) -> list[PlatformModelOption]:
        return [
            PlatformModelOption(
                name=e.id,
                provider=e.litellm_model.split("/", 1)[0],
                label=e.label,
                jurisdiction=e.jurisdiction,
                status=e.status,
            )
            for e in models_for_profile(profile, only_available=True, include_deprecated=True)
        ]

    return PlatformModelOptions(
        eu_sovereign=_options(EU_SOVEREIGN),
        frontier=_options(FRONTIER),
    )


@router.put("", response_model=PlatformLLMSettingsOut)
async def update_platform_llm_settings(
    user: PlatformStaff,
    db: DbSession,
    body: PlatformLLMSettingsUpdate,
) -> PlatformLLMSettingsOut:
    row = await _get_or_create(db)
    try:
        validate_model_allowed(body.internal_model_eu_sovereign, EU_SOVEREIGN, allow_deprecated=body.internal_model_eu_sovereign == row.internal_model_eu_sovereign)
        if body.internal_model_frontier:
            validate_model_allowed(body.internal_model_frontier, FRONTIER, allow_deprecated=body.internal_model_frontier == row.internal_model_frontier)
        validate_model_allowed(body.eval_judge_model_eu_sovereign, EU_SOVEREIGN, allow_deprecated=body.eval_judge_model_eu_sovereign == row.eval_judge_model_eu_sovereign)
        if body.eval_judge_model_frontier:
            validate_model_allowed(body.eval_judge_model_frontier, FRONTIER, allow_deprecated=body.eval_judge_model_frontier == row.eval_judge_model_frontier)
        validate_model_allowed(body.vision_model_eu_sovereign, EU_SOVEREIGN, allow_deprecated=body.vision_model_eu_sovereign == row.vision_model_eu_sovereign)
        if body.vision_model_frontier:
            validate_model_allowed(body.vision_model_frontier, FRONTIER, allow_deprecated=body.vision_model_frontier == row.vision_model_frontier)
    except SovereigntyViolation as exc:
        logger.warning("Rejected platform model configuration: %s", exc)
        raise HTTPException(
            status_code=422,
            detail="The selected model does not satisfy the required sovereignty profile.",
        ) from exc

    row = await _get_or_create(db)
    row.internal_model_eu_sovereign = body.internal_model_eu_sovereign
    row.internal_model_frontier = body.internal_model_frontier
    row.eval_judge_model_eu_sovereign = body.eval_judge_model_eu_sovereign
    row.eval_judge_model_frontier = body.eval_judge_model_frontier
    row.vision_model_eu_sovereign = body.vision_model_eu_sovereign
    row.vision_model_frontier = body.vision_model_frontier
    await db.commit()
    await db.refresh(row)

    invalidate_platform()
    return PlatformLLMSettingsOut.model_validate(row)
