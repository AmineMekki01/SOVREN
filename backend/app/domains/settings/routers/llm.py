"""Admin LLM settings API."""

import httpx
from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import AIAdminUser, DbSession
from app.core.config import settings as app_settings
from app.models import LLMSettings
from app.domains.settings.schemas import (
    LLMSettingsOut,
    LLMSettingsUpdate,
)
from app.domains.usage.services.audit import record_audit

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
    row = await _get_or_create(db)
    from_profile = row.sovereignty_profile
    profile_changed = (
        row.sovereignty_profile != body.sovereignty_profile
        or row.include_sovereign_models != body.include_sovereign_models
    )
    row.tracing_mode = body.tracing_mode
    row.sovereignty_profile = body.sovereignty_profile
    row.include_sovereign_models = body.include_sovereign_models

    drifted: list[str] = []
    if row.tenant_id is not None and profile_changed:
        from app.domains.agents.services.sovereignty import find_noncompliant_agents

        drifted = await find_noncompliant_agents(db, row.sovereignty_profile, row.include_sovereign_models)
        await record_audit(
            db, actor_email=user.email, actor_user_id=user.id,
            action="llm_settings.sovereignty_profile_change", target_type="tenant", target_id=str(row.tenant_id),
            from_profile=from_profile, to_profile=row.sovereignty_profile,
            include_sovereign_models=row.include_sovereign_models, drifted_agents=drifted,
        )

    await db.commit()
    await db.refresh(row)

    if row.tenant_id is not None:
        from app.core.tenant_settings_cache import invalidate

        invalidate(row.tenant_id)

        if profile_changed:
            from app.domains.agents.services.sovereignty import notify_sovereignty_drift

            await notify_sovereignty_drift(row.tenant_id, drifted)

    return LLMSettingsOut.model_validate(row)


