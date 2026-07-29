"""Admin LLM settings API."""

import httpx
from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.domains.agents.catalogue import SovereigntyViolation, validate_model_allowed
from app.api.deps import AIAdminUser, DbSession
from app.core.config import settings as app_settings
from app.models import LLMSettings
from app.domains.settings.schemas import (
    LLMSettingsOut,
    LLMSettingsUpdate,
)

router = APIRouter(prefix="/admin/llm-settings", tags=["admin"])


async def _get_or_create(db: DbSession) -> LLMSettings:
    row = await db.scalar(select(LLMSettings))
    if row is None:
        row = LLMSettings(
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return row


@router.get("", response_model=LLMSettingsOut)
async def get_llm_settings(user: AIAdminUser, db: DbSession) -> LLMSettingsOut:
    row = await _get_or_create(db)
    return LLMSettingsOut.model_validate(row)


@router.put("", response_model=LLMSettingsOut)
async def update_llm_settings(
    user: AIAdminUser,
    db: DbSession,
    body: LLMSettingsUpdate,
) -> LLMSettingsOut:
    if body.eval_judge_model:
        try:
            validate_model_allowed(
                body.eval_judge_model, body.sovereignty_profile, body.include_sovereign_models,
            )
        except SovereigntyViolation as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    row = await _get_or_create(db)
    row.tracing_mode = body.tracing_mode
    row.sovereignty_profile = body.sovereignty_profile
    row.include_sovereign_models = body.include_sovereign_models
    row.eval_judge_model = body.eval_judge_model
    await db.commit()
    await db.refresh(row)

    if row.tenant_id is not None:
        from app.core.tenant_settings_cache import invalidate

        invalidate(row.tenant_id)
    return LLMSettingsOut.model_validate(row)


