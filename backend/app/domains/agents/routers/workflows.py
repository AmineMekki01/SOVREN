"""Agent workflow API. One workflow per agent -- get, upsert, delete."""

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from app.api.deps import AIAdminUser, DbSession
from app.core.tenant_context import get_current_tenant
from app.models import AgentSettings, AgentWorkflow
from app.domains.agents.schemas.workflows import AgentWorkflowOut, AgentWorkflowUpsert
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


@router.get("/{slug}/workflow", response_model=AgentWorkflowOut | None)
async def get_agent_workflow(slug: str, user: AIAdminUser, db: DbSession) -> AgentWorkflowOut | None:
    """Get the agent's workflow, or null if it doesn't have one."""
    row = await _get_row(db, slug)
    return AgentWorkflowOut.model_validate(row) if row else None


@router.put("/{slug}/workflow", response_model=AgentWorkflowOut)
async def upsert_agent_workflow(
    slug: str,
    user: AIAdminUser,
    db: DbSession,
    request: Request,
    body: AgentWorkflowUpsert,
) -> AgentWorkflowOut:
    """Create or replace the agent's workflow."""
    agent = await db.scalar(select(AgentSettings).where(AgentSettings.slug == slug))
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    if body.enabled and (agent.agent_type or "standard") != "standard":
        raise HTTPException(
            status_code=422,
            detail=(
                f"Cannot enable a workflow on an agent with agent_type "
                f"'{agent.agent_type}' -- workflows require agent_type 'standard'."
            ),
        )

    accessible = await _accessible_agent_slugs(db)
    try:
        validate_workflow_definition(body.definition, accessible_agent_slugs=accessible)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    row = await _get_row(db, slug)
    if row is None:
        row = AgentWorkflow(owner_agent_slug=slug, tenant_id=get_current_tenant())
        db.add(row)
    row.name = body.name
    row.description = body.description
    row.enabled = body.enabled
    row.definition = body.definition.model_dump()
    await db.commit()
    await db.refresh(row)

    runtime = getattr(request.app.state, "runtime", None)
    if runtime:
        await runtime.refresh_graph()

    return AgentWorkflowOut.model_validate(row)


@router.delete("/{slug}/workflow", status_code=204)
async def delete_agent_workflow(slug: str, user: AIAdminUser, db: DbSession, request: Request) -> None:
    """Delete the agent's workflow, if it has one."""
    row = await _get_row(db, slug)
    if row is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    await db.delete(row)
    await db.commit()

    runtime = getattr(request.app.state, "runtime", None)
    if runtime:
        await runtime.refresh_graph()
