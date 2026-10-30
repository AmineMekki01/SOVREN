"""Admin agent settings API."""

import json
import logging
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import noload

from app.domains.agents.runtime.catalogue import (
    CATALOGUE,
    DEFAULT_MODEL,
    SovereigntyViolation,
    cheapest_model_id,
    effective_max_output_tokens,
    get_entry,
    is_available,
    models_for_profile,
    validate_model_allowed,
)

from app.domains.settings.routers.llm_connections import parse_local_model_key
from app.domains.agents.services.sovereignty import agent_sovereignty_status
from app.api.deps import AIAdminUser, AnalystUser, DbSession
from app.core.config import settings
from app.domains.agents.runtime.singleton_agents import SINGLETON_AGENT_SLUGS
from app.models import AgentSettings, AgentSkill, AgentVersion, AgentWorkflow, Connector, LLMSettings, LLMConnection, LLMConnectionModel, Skill, UploadSettings
from app.domains.usage.services.audit import record_audit
from app.domains.evals.services.runner import get_latest_eval_status, snapshot_agent_config
from app.domains.agents.schemas.settings import (
    AgentDraftSave,
    AgentPublishRequest,
    AgentSettingCreate,
    AgentSettingOut,
    AgentSettingUpdate,
    AgentVersionOut,
    ModelCostEstimate,
    ModelOption,
)
from app.core.pricing import estimate_message_credits
from app.domains.chat.services.parsers import parse_upload, read_capped

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin/agents", tags=["admin"])

MAX_LEGAL_CONFIG_UPLOAD_BYTES = 20 * 1024 * 1024

MAX_SUGGESTED_PROMPTS = 6
MAX_SUGGESTED_PROMPT_LENGTH = 300

_RESEARCH_MODEL_FIELDS = (
    "clarification_model", "research_model", "compression_model", "final_report_model",
)

def _normalize_suggested_prompts(prompts: list[str] | None) -> list[str] | None:
    """Trim whitespace and drop empty entries; reject anything over the cap
    or per-prompt length limit. Defense-in-depth behind the admin UI's own
    6-prompt cap and 300-char input limit -- a caller bypassing the UI
    (or a stale client) must not be able to write an unbounded list."""
    if prompts is None:
        return None
    cleaned = [p.strip() for p in prompts if p and p.strip()]
    if len(cleaned) > MAX_SUGGESTED_PROMPTS:
        raise HTTPException(
            status_code=422,
            detail=f"At most {MAX_SUGGESTED_PROMPTS} suggested prompts are allowed.",
        )
    for p in cleaned:
        if len(p) > MAX_SUGGESTED_PROMPT_LENGTH:
            raise HTTPException(
                status_code=422,
                detail=f"Suggested prompts must be at most {MAX_SUGGESTED_PROMPT_LENGTH} characters.",
            )
    return cleaned


async def _fetch_agent_settings(db: DbSession, slug: str | None = None) -> list[AgentSettings]:
    query = select(AgentSettings).options(noload(AgentSettings.versions))
    query = query.where(AgentSettings.slug == slug) if slug is not None else query.order_by(AgentSettings.slug)
    return list((await db.scalars(query)).all())

async def _get_llm_settings(db: DbSession) -> LLMSettings | None:
    return await db.scalar(select(LLMSettings))


async def _default_llm_model(db: DbSession) -> str:
    """The model a newly created agent should start with: the cheapest
    option in the tenant's own sovereignty profile, not left unset -- an
    unset llm_model resolves to the platform's single global default at
    runtime, which is an EU-sovereign model regardless of the tenant's
    profile, so a frontier tenant's new agent would silently run on it."""
    llm_settings = await _get_llm_settings(db)
    profile = getattr(llm_settings, "sovereignty_profile", None) or "eu_sovereign"
    return cheapest_model_id(profile)


def _fill_missing_model_defaults(data: dict, default_model: str) -> None:
    """Stamp `default_model` into any per-step model field a deep-research or
    legal config leaves unset.

    Templates like deep_research.json don't set clarification_model/
    research_model/compression_model/final_report_model at all -- left unset,
    DeepResearchConfig's own dataclass defaults kick in at run time, which is
    the single global EU-sovereign DEFAULT_MODEL regardless of the tenant's
    sovereignty profile. Same story for legal_config's review_model. Mutates
    `data` in place; a no-op for any field the caller already set explicitly.
    """
    research_config = data.get("research_config")
    if isinstance(research_config, dict):
        for field in _RESEARCH_MODEL_FIELDS:
            if not research_config.get(field):
                research_config[field] = default_model
    legal_config = data.get("legal_config")
    if isinstance(legal_config, dict) and not legal_config.get("review_model"):
        legal_config["review_model"] = default_model


async def _enforce_sovereignty(
    db: DbSession, model_id: str | None, research_config: dict | None, existing=None, legal_config=None,
) -> None:
    """Validate primary, research and legal model references against tenant policy.

    The models-list endpoint only ever offers compliant choices. This is
    the actual guard, called wherever a model id gets persisted, so a stale
    profile change or a caller bypassing the UI dropdown can't put a
    non-compliant model into a live config.
    Deprecated models may only be retained from the agent's existing configuration.
    """
    candidates = [model_id] if model_id else []
    if research_config:
        candidates.extend(research_config.get(f) for f in _RESEARCH_MODEL_FIELDS)
    if legal_config:
        candidates.append(legal_config.get("review_model"))
    candidates = [candidate for candidate in candidates if candidate is not None and candidate != ""]
    if not candidates:
        return

    llm_settings = await _get_llm_settings(db)
    profile = getattr(llm_settings, "sovereignty_profile", None) or "eu_sovereign"
    include_sovereign = getattr(llm_settings, "include_sovereign_models", False)
    for candidate in candidates:
        if not isinstance(candidate, str) or len(candidate) > 100:
            raise HTTPException(422, "Model references must be catalogue IDs of at most 100 characters.")
        local_id = parse_local_model_key(candidate)
        if local_id is not None:
            local_model = await db.scalar(
                select(LLMConnectionModel)
                .join(LLMConnection, LLMConnection.id == LLMConnectionModel.connection_id)
                .where(
                    LLMConnectionModel.id == local_id,
                    LLMConnectionModel.enabled.is_(True),
                    LLMConnection.enabled.is_(True),
                )
            )
            if local_model is None:
                raise HTTPException(status_code=422, detail="The selected customer-hosted model is unavailable.")
            continue
        try:
            retained = {value for value in (
                existing.llm_model, *((existing.research_config or {}).get(field) for field in _RESEARCH_MODEL_FIELDS),
                (existing.legal_config or {}).get("review_model"),
            ) if isinstance(value, str)} if existing else set()
            validate_model_allowed(candidate, profile, include_sovereign, allow_deprecated=candidate in retained)
        except SovereigntyViolation as exc:
            logger.warning("Rejected agent model configuration: %s", exc)
            raise HTTPException(
                status_code=422,
                detail=str(exc),
            ) from exc


@router.get("/models", response_model=list[ModelOption])
async def list_models(user: AIAdminUser, db: DbSession, all: bool = False) -> list[ModelOption]:
    """Models this tenant may select, fenced by its sovereignty profile.

    Fencing here is a UI affordance; `get_chat_model` enforces it for real by
    refusing ids outside the catalogue. Both layers matter -- this one stops an
    admin choosing a model that breaches their own commitment, that one stops a
    stale agent row doing the same after a profile change.

    `only_available=True` also drops models whose API key is unset, so an admin
    is never offered a choice that would 500 on first use.

    `all=True` (the model-guide page) ignores the sovereignty fence and
    returns every available model across both profiles, so an admin can
    compare Frontier and EU-Sovereign options before deciding whether to
    change their tenant's profile -- each option still carries `selectable`
    so the guide can show which ones are actually pickable today.
    """
    llm_settings = await _get_llm_settings(db)
    profile = getattr(llm_settings, "sovereignty_profile", None) or "eu_sovereign"
    include_sovereign = getattr(llm_settings, "include_sovereign_models", False)

    selectable_ids = {
        e.id for e in models_for_profile(profile, only_available=True, include_sovereign=include_sovereign)
    }

    entries = (
        tuple(e for e in CATALOGUE if is_available(e))
        if all
        else tuple(e for e in CATALOGUE if e.id in selectable_ids)
    )
    default_entry = get_entry(DEFAULT_MODEL)
    entries = sorted(entries, key=lambda e: (e.id != (default_entry.id if default_entry else DEFAULT_MODEL), e.label))

    fx_rate = settings.usd_to_eur_rate
    options = [
        ModelOption(
            name=e.id,
            provider=e.litellm_model.split("/", 1)[0],
            label=e.label,
            jurisdiction=e.jurisdiction,
            context_window=e.context_window,
            max_output_tokens=effective_max_output_tokens(e),
            selectable=e.id in selectable_ids,
            status=e.status,
            cost_estimate=ModelCostEstimate(
                quick=estimate_message_credits(e.id, "quick", fx_rate),
                mid=estimate_message_credits(e.id, "mid", fx_rate),
                deep=estimate_message_credits(e.id, "deep", fx_rate),
                quick_with_search=estimate_message_credits(e.id, "quick", fx_rate, with_search=True),
                mid_with_search=estimate_message_credits(e.id, "mid", fx_rate, with_search=True),
                deep_with_search=estimate_message_credits(e.id, "deep", fx_rate, with_search=True),
            ),
        )
        for e in entries
    ]

    local_rows = (await db.execute(
        select(LLMConnectionModel, LLMConnection)
        .join(LLMConnection, LLMConnection.id == LLMConnectionModel.connection_id)
        .where(LLMConnectionModel.enabled.is_(True), LLMConnection.enabled.is_(True))
        .order_by(LLMConnection.name, LLMConnectionModel.label)
    )).all()
    options.extend(
        ModelOption(
            name=f"local:{model.id}", provider=f"Your model · {connection.name}",
            label=model.label, jurisdiction="Customer-hosted (tenant-declared)",
            context_window=model.context_window, max_output_tokens=model.context_window,
            selectable=True, cost_estimate=None,
        )
        for model, connection in local_rows
    )


    return options


@router.post("/legal-config/parse-upload")
async def parse_legal_config_upload(user: AIAdminUser, file: UploadFile) -> dict[str, str]:
    """Extract plain text from an uploaded legal-agent reference document (PDF, DOCX, TXT).

    Reuses the same parser as chat attachments, but only returns the extracted
    text -- unlike a chat upload, legal_config never needs the original file
    preserved in S3, since the review pipeline only ever reads the text.
    """
    content = await read_capped(file, MAX_LEGAL_CONFIG_UPLOAD_BYTES)
    filename = file.filename or "upload"
    text = await parse_upload(content, file.content_type, filename)
    return {"text": text, "filename": filename}


class AgentLabelOut(BaseModel):
    id: uuid.UUID
    slug: str
    name: str | None


@router.get("/labels", response_model=list[AgentLabelOut])
async def list_agent_labels(user: AnalystUser, db: DbSession) -> list[AgentLabelOut]:
    """Slug/name only, for anything that just needs to label a chart or
    dropdown by agent -- not the full config. Deliberately lighter-weight
    than list_agent_settings so it's safe to expose to the read-only
    analyst role without leaking system prompts / research config / etc."""
    rows = await _fetch_agent_settings(db)
    return [AgentLabelOut(id=r.id, slug=r.slug, name=r.name) for r in rows]


@router.get("", response_model=list[AgentSettingOut])
async def list_agent_settings(user: AIAdminUser, db: DbSession) -> list[AgentSettingOut]:
    """
    List all agent settings.

    Args:
        user: Admin user
        db: Database session

    Returns:
        List of agent settings
    """
    rows = await _fetch_agent_settings(db)
    llm_settings = await _get_llm_settings(db)
    profile = getattr(llm_settings, "sovereignty_profile", None) or "eu_sovereign"
    include_sovereign = getattr(llm_settings, "include_sovereign_models", False)

    out = [AgentSettingOut.model_validate(r) for r in rows]
    for o, r in zip(out, rows):
        o.sovereignty_status = agent_sovereignty_status(r, profile, include_sovereign)
    return out


@router.get("/{slug}", response_model=AgentSettingOut)
async def get_agent_setting(slug: str, user: AIAdminUser, db: DbSession) -> AgentSettingOut:
    """
    Get a single agent setting.
    
    Args:
        slug: Agent slug
        user: Admin user
        db: Database session
        
    Returns:
        Agent setting
    """
    rows = await _fetch_agent_settings(db, slug=slug)
    if not rows:
        raise HTTPException(status_code=404, detail="Agent not found")
    llm_settings = await _get_llm_settings(db)
    profile = getattr(llm_settings, "sovereignty_profile", None) or "eu_sovereign"
    include_sovereign = getattr(llm_settings, "include_sovereign_models", False)

    out = AgentSettingOut.model_validate(rows[0])
    out.sovereignty_status = agent_sovereignty_status(rows[0], profile, include_sovereign)
    return out


@router.post("", response_model=AgentSettingOut, status_code=201)
async def create_agent_setting(
    user: AIAdminUser,
    db: DbSession,
    request: Request,
    body: AgentSettingCreate,
) -> AgentSettingOut:
    """
    Create a new agent setting.

    Args:
        user: Admin user
        db: Database session
        request: FastAPI request to access runtime
        body: Agent setting creation data

    Returns:
        Created agent setting

    Raises:
        HTTPException: If slug already exists, or a singleton agent_type
            (deep_research/legal/data_analysis) already has an instance
    """
    data = body.model_dump(exclude_unset=True)
    agent_type = data.get("agent_type") or "standard"
    if agent_type in SINGLETON_AGENT_SLUGS:
        existing_of_type = await db.scalar(select(AgentSettings).where(AgentSettings.agent_type == agent_type))
        if existing_of_type:
            raise HTTPException(
                status_code=409,
                detail=f"An agent of type '{agent_type}' already exists ('{existing_of_type.slug}') -- only one is allowed per tenant.",
            )
        data["slug"] = SINGLETON_AGENT_SLUGS[agent_type]

    existing = await db.scalar(select(AgentSettings).where(AgentSettings.slug == data["slug"]))
    if existing:
        raise HTTPException(status_code=409, detail="Agent slug already exists")
    if "suggested_prompts" in data:
        data["suggested_prompts"] = _normalize_suggested_prompts(data["suggested_prompts"])
    await _validate_upload_settings(db, data.get("allow_uploads", True))
    if not data.get("llm_model"):
        data["llm_model"] = await _default_llm_model(db)
    _fill_missing_model_defaults(data, data["llm_model"])
    await _enforce_sovereignty(db, data.get("llm_model"), data.get("research_config"), legal_config=data.get("legal_config"))
    data["retrieval_enabled"] = bool(data.get("connected_sources"))
    data["created_by"] = (data.get("created_by") or user.email).strip().lower()
    if data.get("visibility") == "restricted":
        allowed_users = [str(email).strip().lower() for email in (data.get("allowed_users") or []) if str(email).strip()]
        if data["created_by"] not in allowed_users:
            allowed_users.insert(0, data["created_by"])
        data["allowed_users"] = allowed_users
    row = AgentSettings(**data)
    row.updated_by = user.email
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        if agent_type in SINGLETON_AGENT_SLUGS:
            raise HTTPException(
                status_code=409,
                detail=f"An agent of type '{agent_type}' already exists -- only one is allowed per tenant.",
            )
        raise HTTPException(status_code=409, detail="Agent slug already exists")
    await db.refresh(row)

    runtime = getattr(request.app.state, "runtime", None)
    if runtime:
        await runtime.refresh_graph()

    created = await _fetch_agent_settings(db, slug=data["slug"])
    if not created:
        raise HTTPException(status_code=500, detail="Failed to load created agent")
    return AgentSettingOut.model_validate(created[0])


@router.put("/{slug}", response_model=AgentSettingOut)
async def update_agent_setting(
    slug: str,
    user: AIAdminUser,
    db: DbSession,
    request: Request,
    body: AgentSettingUpdate,
) -> AgentSettingOut:
    """
    Update agent settings.

    If the agent is published, changes are saved to draft_config only.
    If unpublished, changes go directly to live fields.

    Args:
        slug: Agent slug
        user: Admin user
        db: Database session
        request: FastAPI request to access runtime
        body: Agent setting update data

    Returns:
        Updated agent setting
    """
    row = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))
    if row is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    data = body.model_dump(exclude_unset=True)
    if "suggested_prompts" in data:
        data["suggested_prompts"] = _normalize_suggested_prompts(data["suggested_prompts"])
    if "allow_uploads" in data:
        await _validate_upload_settings(db, data["allow_uploads"])
    await _enforce_sovereignty(db, data.get("llm_model"), data.get("research_config"), existing=row, legal_config=data.get("legal_config"))

    if data.get("agent_type") and data["agent_type"] != "standard":
        enabled_workflows = await db.scalars(
            select(AgentWorkflow).where(AgentWorkflow.enabled == True)  # noqa: E712
        )
        existing_workflow = next(
            (wf for wf in enabled_workflows if slug in (wf.assigned_agent_slugs or [])), None,
        )
        if existing_workflow:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Cannot change agent_type while an enabled workflow exists -- "
                    "disable or delete the workflow first."
                ),
            )
        if data["agent_type"] in SINGLETON_AGENT_SLUGS:
            existing_of_type = await db.scalar(
                select(AgentSettings).where(
                    AgentSettings.agent_type == data["agent_type"],
                    AgentSettings.slug != slug,
                )
            )
            if existing_of_type:
                raise HTTPException(
                    status_code=409,
                    detail=f"An agent of type '{data['agent_type']}' already exists ('{existing_of_type.slug}') -- only one is allowed per tenant.",
                )

    if "connected_sources" in data:
        data["retrieval_enabled"] = bool(data["connected_sources"])
    if "created_by" in data and data["created_by"] is not None:
        data["created_by"] = data["created_by"].strip().lower()
    final_visibility = data.get("visibility", row.visibility)
    final_owner = data.get("created_by") or row.created_by or user.email
    if final_visibility == "restricted":
        allowed_users = [str(email).strip().lower() for email in (data.get("allowed_users") or row.allowed_users or []) if str(email).strip()]
        final_owner = final_owner.strip().lower()
        if final_owner not in allowed_users:
            allowed_users.insert(0, final_owner)
        data["allowed_users"] = allowed_users

    live_fields = {"beta_users", "visibility", "allowed_users"}
    live_data = {k: v for k, v in data.items() if k in live_fields}
    draft_data = {k: v for k, v in data.items() if k not in live_fields}

    for key, value in live_data.items():
        setattr(row, key, value)

    if row.is_published and draft_data:
        existing_draft = dict(row.draft_config or {})
        for key, value in draft_data.items():
            live_value = getattr(row, key)
            if live_value == value or (live_value is None and (value is None or value == [])):
                existing_draft.pop(key, None)
            else:
                existing_draft[key] = value
        row.draft_config = existing_draft or None
    elif not row.is_published:
        for key, value in draft_data.items():
            setattr(row, key, value)

    row.updated_by = user.email
    await db.commit()
    await db.refresh(row)

    if not row.is_published and draft_data:
        runtime = getattr(request.app.state, "runtime", None)
        if runtime:
            await runtime.refresh_graph()

    updated = await _fetch_agent_settings(db, slug=slug)
    if not updated:
        raise HTTPException(status_code=500, detail="Failed to load updated agent")
    return AgentSettingOut.model_validate(updated[0])


@router.delete("/{slug}", status_code=204)
async def delete_agent_setting(
    slug: str,
    user: AIAdminUser,
    db: DbSession,
    request: Request,
) -> None:
    """
    Delete an agent setting.

    Args:
        slug: Agent slug
        user: Admin user
        db: Database session
        request: FastAPI request to access runtime

    Raises:
        HTTPException: If agent not found
    """
    row = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))
    if row is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    enabled_workflows = await db.scalars(
        select(AgentWorkflow).where(AgentWorkflow.enabled == True)  # noqa: E712
    )
    existing_workflow = next(
        (wf for wf in enabled_workflows if slug in (wf.assigned_agent_slugs or [])), None,
    )
    if existing_workflow:
        raise HTTPException(
            status_code=422,
            detail=(
                "Cannot delete agent while an enabled workflow is assigned to it -- "
                "detach or disable the workflow first."
            ),
        )

    referencing = (
        await db.scalars(
            select(AgentSettings).where(
                AgentSettings.slug != slug,
                AgentSettings.routes_to.isnot(None),
            )
        )
    ).all()
    for other in referencing:
        if slug in (other.routes_to or []):
            other.routes_to = [s for s in other.routes_to if s != slug]

    await db.delete(row)
    await db.commit()

    runtime = getattr(request.app.state, "runtime", None)
    if runtime:
        await runtime.refresh_graph()


async def _validate_upload_settings(db: DbSession, allow_uploads: bool) -> None:
    """Raise if uploads are enabled for an agent but global settings are missing."""
    if not allow_uploads:
        return
    settings = await db.scalar(select(UploadSettings))
    if settings is None or not settings.enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File uploads are not globally enabled. Go to Upload Settings first.",
        )
    if not settings.s3_connector_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No S3 connector assigned in Upload Settings.",
        )
    connector = await db.get(Connector, settings.s3_connector_id)
    if connector is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Assigned S3 connector does not exist. Check Upload Settings.",
        )
    if not settings.s3_bucket or not settings.s3_bucket.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="S3 bucket is not configured in Upload Settings.",
        )


async def _next_version_number(db: DbSession, agent_id: str) -> int:
    result = await db.execute(
        text("SELECT COALESCE(MAX(version_number), 0) FROM agent_versions WHERE agent_settings_id = :aid OR agent_settings_id = :aid_hex"),
        {"aid": agent_id, "aid_hex": agent_id.replace("-", "")},
    )
    return (result.scalar() or 0) + 1


@router.get("/{slug}/versions", response_model=list[AgentVersionOut])
async def list_agent_versions(
    slug: str, user: AIAdminUser, db: DbSession
) -> list[AgentVersionOut]:
    """List version history for an agent (newest first)."""
    row = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))
    if row is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    result = await db.execute(
        text("""
            SELECT id, agent_settings_id, version_number, config, notes, created_by, created_at
            FROM agent_versions
            WHERE agent_settings_id = :aid OR agent_settings_id = :aid_hex
            ORDER BY version_number DESC
        """),
        {"aid": str(row.id), "aid_hex": row.id.hex},
    )
    versions = []
    for r in result.mappings().all():
        d = dict(r)
        if isinstance(d.get("config"), str):
            try:
                import json
                d["config"] = json.loads(d["config"])
            except (json.JSONDecodeError, TypeError):
                pass
        versions.append(AgentVersionOut.model_validate(d))
    return versions


@router.post("/{slug}/draft", response_model=AgentSettingOut)
async def save_agent_draft(
    slug: str,
    user: AIAdminUser,
    db: DbSession,
    body: AgentDraftSave,
) -> AgentSettingOut:
    """Auto-save draft configuration for a published agent."""
    row = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))
    if row is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    data = body.model_dump(exclude_unset=True)
    if "suggested_prompts" in data:
        data["suggested_prompts"] = _normalize_suggested_prompts(data["suggested_prompts"])
    if "allow_uploads" in data:
        await _validate_upload_settings(db, data["allow_uploads"])
    await _enforce_sovereignty(db, data.get("llm_model"), data.get("research_config"), existing=row, legal_config=data.get("legal_config"))
    if "connected_sources" in data:
        data["retrieval_enabled"] = bool(data["connected_sources"])
    if "created_by" in data and data["created_by"] is not None:
        data["created_by"] = data["created_by"].strip().lower()

    existing_draft = dict(row.draft_config or {})
    existing_draft.update(data)

    filtered_draft: dict[str, Any] = {}
    for key, value in existing_draft.items():
        if key in ("draft_config", "is_published", "published_at", "published_version_id"):
            continue
        if hasattr(row, key):
            live_value = getattr(row, key)

            if live_value is None and (value is None or value == []):
                continue
            if live_value == value:
                continue
        filtered_draft[key] = value

    row.draft_config = filtered_draft if filtered_draft else None
    row.updated_by = user.email
    await db.commit()
    await db.refresh(row)

    updated = await _fetch_agent_settings(db, slug=slug)
    if not updated:
        raise HTTPException(status_code=500, detail="Failed to load updated agent")
    return AgentSettingOut.model_validate(updated[0])


@router.post("/{slug}/publish", response_model=AgentSettingOut)
async def publish_agent(
    slug: str,
    user: AIAdminUser,
    db: DbSession,
    request: Request,
    body: AgentPublishRequest,
) -> AgentSettingOut:
    """
    Publish an agent.

    - Snapshots current live config as a new version.
    - If draft exists, copies draft to live fields.
    - Sets is_published = true.
    """
    row = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))
    if row is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    eval_config_source = "draft" if row.draft_config else "published"
    current_eval_config = row.draft_config if eval_config_source == "draft" else await snapshot_agent_config(db, row)
    from app.domains.agents.runtime.loader import load_graph_config_data
    current_snapshot = await load_graph_config_data(db, slug=slug)
    eval_status = await get_latest_eval_status(
        db, row.id, eval_config_source, current_eval_config, current_snapshot=current_snapshot
    )
    force_override = (
        eval_status.has_run
        and not eval_status.passed
        and body.force_publish_despite_failing_eval
    )
    if eval_status.has_run and not eval_status.passed and not body.force_publish_despite_failing_eval:
        raise HTTPException(
            status_code=409,
            detail={
                "message": (
                    "The latest eval run for this agent failed its thresholds. "
                    "Resubmit with force_publish_despite_failing_eval=true to publish anyway."
                ),
                "run_id": str(eval_status.run_id),
                "completed_at": eval_status.completed_at.isoformat() if eval_status.completed_at else None,
                "failing_metrics": eval_status.failing_metrics,
            },
        )

    live_config = await snapshot_agent_config(db, row)

    version_num = await _next_version_number(db, str(row.id))
    version = AgentVersion(
        agent_settings_id=row.id,
        version_number=version_num,
        config=live_config,
        notes=body.notes,
        created_by=user.email,
    )
    db.add(version)
    await db.flush()
    row.published_version_id = version.id

    if row.draft_config:
        draft = row.draft_config
        if "allow_uploads" in draft:
            await _validate_upload_settings(db, draft["allow_uploads"])
        if "connected_sources" in draft:
            draft["retrieval_enabled"] = bool(draft["connected_sources"])

        if "skill_ids" in draft:
            existing_links = (await db.execute(
                select(AgentSkill).where(AgentSkill.agent_slug == slug)
            )).scalars().all()
            for link in existing_links:
                await db.delete(link)
            for sid in draft["skill_ids"]:
                db.add(AgentSkill(agent_slug=slug, skill_id=sid, revision=(draft.get("skill_revisions") or {}).get(str(sid))))

        if "skill_revisions" in draft and "skill_ids" not in draft:
            for link in (await db.scalars(select(AgentSkill).where(AgentSkill.agent_slug == slug))).all():
                if str(link.skill_id) in draft["skill_revisions"]:
                    link.revision = draft["skill_revisions"][str(link.skill_id)]

        if draft.get("skill_creates"):
            for body in draft["skill_creates"].values():
                db.add(Skill(
                    name=body["name"], description=body["description"], content=body.get("content", ""),
                    scope="agent", agent_slug=slug, is_enabled=body.get("is_enabled", True),
                    created_by=user.email,
                ))

        if draft.get("skill_edits"):
            edit_ids = [uuid.UUID(sid) for sid in draft["skill_edits"]]
            edited_skills = (await db.execute(
                select(Skill).where(Skill.id.in_(edit_ids))
            )).scalars().all()
            for skill in edited_skills:
                edit = draft["skill_edits"].get(str(skill.id))
                if not edit:
                    continue
                if any(key in edit for key in ("name", "description", "content")):
                    from app.domains.agents.services.skill_bundles import publish_revision
                    publish_revision(skill, edit)
                if "name" in edit:
                    skill.name = edit["name"]
                if "description" in edit:
                    skill.description = edit["description"]
                if "content" in edit:
                    skill.content = edit["content"]
                if "is_enabled" in edit:
                    skill.is_enabled = edit["is_enabled"]

        if draft.get("skill_deletes"):
            delete_ids = [uuid.UUID(sid) for sid in draft["skill_deletes"]]
            to_delete = (await db.execute(
                select(Skill).where(Skill.id.in_(delete_ids))
            )).scalars().all()
            for skill in to_delete:
                await db.delete(skill)

        for key, value in draft.items():
            if key in ("skill_ids", "skill_creates", "skill_edits", "skill_deletes"):
                continue
            if hasattr(row, key):
                setattr(row, key, value)
        row.draft_config = None

    await _validate_upload_settings(db, row.allow_uploads)
    await _enforce_sovereignty(db, row.llm_model, row.research_config, existing=row, legal_config=row.legal_config)
    row.is_published = True
    row.published_at = func.now()
    row.updated_by = user.email
    await record_audit(
        db, actor_email=user.email, actor_user_id=user.id,
        action="agent.publish", target_type="agent", target_id=slug,
        published_despite_failing_eval=force_override,
        eval_run_id=str(eval_status.run_id) if eval_status.has_run else None,
    )
    await db.commit()
    await db.refresh(row)

    runtime = getattr(request.app.state, "runtime", None)
    if runtime:
        await runtime.refresh_graph()

    updated = await _fetch_agent_settings(db, slug=slug)
    if not updated:
        raise HTTPException(status_code=500, detail="Failed to load updated agent")
    return AgentSettingOut.model_validate(updated[0])


@router.post("/{slug}/restore/{version_id}", response_model=AgentSettingOut)
async def restore_agent_version(
    slug: str,
    version_id: str,
    user: AIAdminUser,
    db: DbSession,
    request: Request,
) -> AgentSettingOut:
    """
    Rollback an agent to a previous version.

    Overwrites live config with the version snapshot and creates a new
    version entry so history is preserved.
    """
    row = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))
    if row is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    version_row = await db.execute(
        text("""
            SELECT id, agent_settings_id, version_number, config, notes, created_by, created_at
            FROM agent_versions WHERE id = :vid OR id = :vid_hex
        """),
        {"vid": str(version_id), "vid_hex": str(version_id).replace("-", "")},
    )
    vdata = version_row.mappings().first()
    if vdata is None or str(vdata["agent_settings_id"]).replace("-", "") != str(row.id).replace("-", ""):
        raise HTTPException(status_code=404, detail="Version not found")

    current_config = await snapshot_agent_config(db, row)

    version_num = await _next_version_number(db, str(row.id))
    new_version = AgentVersion(
        agent_settings_id=row.id,
        version_number=version_num,
        config=current_config,
        notes=f"Rollback to v{vdata['version_number']}",
        created_by=user.email,
    )
    db.add(new_version)
    await db.flush()

    config = vdata["config"]
    if isinstance(config, str):
        config = json.loads(config)
    config = {"memory_verification_policy": "always", **config}
    await _enforce_sovereignty(db, config.get("llm_model"), config.get("research_config"), existing=row, legal_config=config.get("legal_config"))

    if "skill_ids" in config:
        existing_links = (await db.execute(
            select(AgentSkill).where(AgentSkill.agent_slug == slug)
        )).scalars().all()
        for link in existing_links:
            await db.delete(link)
        for sid in config["skill_ids"]:
            db.add(AgentSkill(agent_slug=slug, skill_id=uuid.UUID(sid), revision=(config.get("skill_revisions") or {}).get(str(sid))))

    for key, value in config.items():
        if key == "skill_ids":
            continue
        if hasattr(row, key):
            setattr(row, key, value)

    row.published_version_id = new_version.id
    row.draft_config = None
    row.updated_by = user.email
    await db.commit()
    await db.refresh(row)

    runtime = getattr(request.app.state, "runtime", None)
    if runtime:
        await runtime.refresh_graph()

    updated = await _fetch_agent_settings(db, slug=slug)
    if not updated:
        raise HTTPException(status_code=500, detail="Failed to load updated agent")
    return AgentSettingOut.model_validate(updated[0])


@router.post("/{slug}/discard-draft", response_model=AgentSettingOut)
async def discard_agent_draft(
    slug: str,
    user: AIAdminUser,
    db: DbSession,
) -> AgentSettingOut:
    """Discard the current draft and revert to the published live config."""
    row = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))
    if row is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    row.draft_config = None
    row.updated_by = user.email
    await db.commit()
    await db.refresh(row)

    updated = await _fetch_agent_settings(db, slug=slug)
    if not updated:
        raise HTTPException(status_code=500, detail="Failed to load updated agent")
    return AgentSettingOut.model_validate(updated[0])


class _VersionConfigOut(BaseModel):
    """Full version config for diff view."""
    id: str
    version_number: int
    config: dict
    notes: str | None
    created_by: str | None
    created_at: datetime


@router.get("/{slug}/versions/{version_id}", response_model=_VersionConfigOut)
async def get_agent_version(
    slug: str,
    version_id: str,
    user: AIAdminUser,
    db: DbSession,
) -> _VersionConfigOut:
    """Get a specific version with full config for diff view."""
    row = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))
    if row is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    version_row = await db.execute(
        text("""
            SELECT id, agent_settings_id, version_number, config, notes, created_by, created_at
            FROM agent_versions WHERE id = :vid OR id = :vid_hex
        """),
        {"vid": str(version_id), "vid_hex": str(version_id).replace("-", "")},
    )
    vdata = version_row.mappings().first()
    if vdata is None or str(vdata["agent_settings_id"]).replace("-", "") != str(row.id).replace("-", ""):
        raise HTTPException(status_code=404, detail="Version not found")
    config = vdata["config"]
    if isinstance(config, str):
        config = json.loads(config)
    return _VersionConfigOut(
        id=str(vdata["id"]),
        version_number=vdata["version_number"],
        config=config,
        notes=vdata["notes"],
        created_by=vdata["created_by"],
        created_at=vdata["created_at"],
    )
