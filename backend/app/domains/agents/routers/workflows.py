"""Agent workflow API. One workflow per agent -- draft/publish/version
lifecycle, mirroring the AgentSettings draft-publish pattern in
routers/admin.py."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import func, select

from app.api.deps import AIAdminUser, DbSession
from app.core.tenant_context import get_current_tenant
from app.domains.agents.graph import _execute_workflow
from app.domains.agents.runtime import build_graph_config
from app.models import AgentSettings, AgentWorkflow, AgentWorkflowVersion
from app.domains.agents.schemas.workflows import (
    AgentWorkflowOut,
    AgentWorkflowPublishRequest,
    AgentWorkflowUpsert,
    AgentWorkflowVersionDetail,
    AgentWorkflowVersionOut,
    WorkflowDefinition,
    WorkflowTestRunRequest,
    WorkflowTestRunResult,
)
from app.domains.agents.workflow_validation import validate_workflow_definition

router = APIRouter(prefix="/admin/agents", tags=["admin"])


async def _get_row(db, slug: str) -> AgentWorkflow | None:
    tenant_id = get_current_tenant()
    return await db.scalar(
        select(AgentWorkflow).where(
            AgentWorkflow.owner_agent_slug == slug,
            AgentWorkflow.tenant_id == tenant_id,
        )
    )


async def _accessible_agent_slugs(db) -> set[str]:
    tenant_id = get_current_tenant()
    result = await db.scalars(select(AgentSettings.slug).where(AgentSettings.tenant_id == tenant_id))
    return set(result.all())


def _check_enable_gate(agent: AgentSettings, enabled: bool) -> None:
    if enabled and (agent.agent_type or "standard") != "standard":
        raise HTTPException(
            status_code=422,
            detail=(
                f"Cannot enable a workflow on an agent with agent_type "
                f"'{agent.agent_type}' -- workflows require agent_type 'standard'."
            ),
        )


async def _next_version_number(db, agent_workflow_id) -> int:
    result = await db.execute(
        select(func.coalesce(func.max(AgentWorkflowVersion.version_number), 0)).where(
            AgentWorkflowVersion.agent_workflow_id == agent_workflow_id
        )
    )
    return (result.scalar() or 0) + 1


def _snapshot(row: AgentWorkflow) -> dict[str, Any]:
    return {
        "name": row.name,
        "description": row.description,
        "enabled": row.enabled,
        "definition": row.definition,
    }


def _parse_version_id(version_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(version_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Version not found") from exc


@router.get("/{slug}/workflow", response_model=AgentWorkflowOut | None)
async def get_agent_workflow(slug: str, user: AIAdminUser, db: DbSession) -> AgentWorkflowOut | None:
    """Get the agent's workflow (live + draft + publish state), or null."""
    row = await _get_row(db, slug)
    return AgentWorkflowOut.model_validate(row) if row else None


@router.post("/{slug}/workflow/draft", response_model=AgentWorkflowOut)
async def save_agent_workflow_draft(
    slug: str,
    user: AIAdminUser,
    db: DbSession,
    body: AgentWorkflowUpsert,
) -> AgentWorkflowOut:
    """Save pending workflow edits as a draft. Never affects the live
    workflow or the running graph until /publish is called."""
    agent = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    _check_enable_gate(agent, body.enabled)
    accessible = await _accessible_agent_slugs(db)
    try:
        validate_workflow_definition(body.definition, accessible_agent_slugs=accessible)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    row = await _get_row(db, slug)
    if row is None:
        row = AgentWorkflow(owner_agent_slug=slug, tenant_id=get_current_tenant())
        db.add(row)

    row.draft_definition = {
        "name": body.name,
        "description": body.description,
        "enabled": body.enabled,
        "definition": body.definition.model_dump(),
    }
    await db.commit()
    await db.refresh(row)
    return AgentWorkflowOut.model_validate(row)


@router.post("/{slug}/workflow/publish", response_model=AgentWorkflowOut)
async def publish_agent_workflow(
    slug: str,
    user: AIAdminUser,
    db: DbSession,
    request: Request,
    body: AgentWorkflowPublishRequest,
) -> AgentWorkflowOut:
    """
    Publish the agent's workflow draft.

    - If a draft exists, copies it onto the live fields.
    - Snapshots the resulting live state as a new version, so each version
      number reflects what was actually live at that point (unlike a
      snapshot-before-apply, which would make version 1 an empty, useless
      pre-draft snapshot for a brand-new workflow).
    - Sets is_published = true and refreshes the running graph.
    """
    row = await _get_row(db, slug)
    if row is None or (row.draft_definition is None and row.definition is None):
        raise HTTPException(status_code=422, detail="Nothing to publish yet -- save a draft first.")

    agent = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    if row.draft_definition:
        draft = row.draft_definition
        definition = WorkflowDefinition.model_validate(draft["definition"])
        _check_enable_gate(agent, draft["enabled"])
        accessible = await _accessible_agent_slugs(db)
        try:
            validate_workflow_definition(definition, accessible_agent_slugs=accessible)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        row.name = draft["name"]
        row.description = draft["description"]
        row.enabled = draft["enabled"]
        row.definition = draft["definition"]
        row.draft_definition = None

    version_num = await _next_version_number(db, row.id)
    version = AgentWorkflowVersion(
        tenant_id=get_current_tenant(),
        agent_workflow_id=row.id,
        version_number=version_num,
        definition=_snapshot(row),
        notes=body.notes,
        created_by=user.email,
    )
    db.add(version)
    await db.flush()
    row.published_version_id = version.id

    row.is_published = True
    row.published_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(row)

    runtime = getattr(request.app.state, "runtime", None)
    if runtime:
        await runtime.refresh_graph()

    return AgentWorkflowOut.model_validate(row)


@router.post("/{slug}/workflow/discard-draft", response_model=AgentWorkflowOut)
async def discard_agent_workflow_draft(slug: str, user: AIAdminUser, db: DbSession) -> AgentWorkflowOut:
    """Discard the pending draft and revert to the currently published state."""
    row = await _get_row(db, slug)
    if row is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    row.draft_definition = None
    await db.commit()
    await db.refresh(row)
    return AgentWorkflowOut.model_validate(row)


@router.post("/{slug}/workflow/test-run", response_model=WorkflowTestRunResult)
async def test_run_agent_workflow(
    slug: str,
    user: AIAdminUser,
    db: DbSession,
    body: WorkflowTestRunRequest,
) -> WorkflowTestRunResult:
    """
    Execute the posted workflow definition directly -- typically the
    editor's current, possibly-unsaved state -- against sample input.

    Makes real LLM/tool calls (billed to the tenant), same as a real chat
    turn through this workflow. Never persists anything: no AgentWorkflow
    row is read or written, and last_run_at is untouched -- test runs are
    explicitly separate from production "last run" data.
    """
    agent = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    accessible = await _accessible_agent_slugs(db)
    try:
        validate_workflow_definition(body.definition, accessible_agent_slugs=accessible)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    registry, settings_map, _ = await build_graph_config(db)
    output, step_trace = await _execute_workflow(
        workflow_def=body.definition.model_dump(),
        user_message="",
        registry=registry,
        settings_map=settings_map,
        input_values=body.input,
    )
    return WorkflowTestRunResult(output=output, steps=step_trace)


@router.get("/{slug}/workflow/versions", response_model=list[AgentWorkflowVersionOut])
async def list_agent_workflow_versions(slug: str, user: AIAdminUser, db: DbSession) -> list[AgentWorkflowVersionOut]:
    """List version history for the agent's workflow (newest first)."""
    row = await _get_row(db, slug)
    if row is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    result = await db.scalars(
        select(AgentWorkflowVersion)
        .where(AgentWorkflowVersion.agent_workflow_id == row.id)
        .order_by(AgentWorkflowVersion.version_number.desc())
    )
    return [AgentWorkflowVersionOut.model_validate(v) for v in result.all()]


@router.get("/{slug}/workflow/versions/{version_id}", response_model=AgentWorkflowVersionDetail)
async def get_agent_workflow_version(
    slug: str, version_id: str, user: AIAdminUser, db: DbSession,
) -> AgentWorkflowVersionDetail:
    """Full snapshot for a single workflow version (view/diff)."""
    row = await _get_row(db, slug)
    if row is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    version = await db.scalar(
        select(AgentWorkflowVersion).where(
            AgentWorkflowVersion.id == _parse_version_id(version_id),
            AgentWorkflowVersion.agent_workflow_id == row.id,
        )
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Version not found")
    return AgentWorkflowVersionDetail.model_validate(version)


@router.post("/{slug}/workflow/restore/{version_id}", response_model=AgentWorkflowOut)
async def restore_agent_workflow_version(
    slug: str,
    version_id: str,
    user: AIAdminUser,
    db: DbSession,
    request: Request,
) -> AgentWorkflowOut:
    """
    Roll back the agent's workflow to a previous version.

    Archives the current live state as a new version (same as publish),
    then applies the target version's snapshot to the live row.
    """
    row = await _get_row(db, slug)
    if row is None:
        raise HTTPException(status_code=404, detail="Workflow not found")

    target = await db.scalar(
        select(AgentWorkflowVersion).where(
            AgentWorkflowVersion.id == _parse_version_id(version_id),
            AgentWorkflowVersion.agent_workflow_id == row.id,
        )
    )
    if target is None:
        raise HTTPException(status_code=404, detail="Version not found")

    version_num = await _next_version_number(db, row.id)
    archived = AgentWorkflowVersion(
        tenant_id=get_current_tenant(),
        agent_workflow_id=row.id,
        version_number=version_num,
        definition=_snapshot(row),
        notes=f"Rollback to v{target.version_number}",
        created_by=user.email,
    )
    db.add(archived)
    await db.flush()

    snapshot = target.definition
    row.name = snapshot["name"]
    row.description = snapshot["description"]
    row.enabled = snapshot["enabled"]
    row.definition = snapshot["definition"]
    row.draft_definition = None
    row.is_published = True
    row.published_version_id = archived.id
    await db.commit()
    await db.refresh(row)

    runtime = getattr(request.app.state, "runtime", None)
    if runtime:
        await runtime.refresh_graph()

    return AgentWorkflowOut.model_validate(row)


@router.delete("/{slug}/workflow", status_code=204)
async def delete_agent_workflow(slug: str, user: AIAdminUser, db: DbSession, request: Request) -> None:
    """Delete the agent's workflow, if it has one. Cascades to its versions."""
    row = await _get_row(db, slug)
    if row is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    await db.delete(row)
    await db.commit()

    runtime = getattr(request.app.state, "runtime", None)
    if runtime:
        await runtime.refresh_graph()
