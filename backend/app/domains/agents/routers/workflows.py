"""Agent workflow API. An agent can own several workflows -- draft/publish/
version lifecycle per workflow, mirroring the AgentSettings draft-publish
pattern in routers/admin.py."""

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Path, Request
from sqlalchemy import func, select

from app.api.deps import AIAdminUser, DbSession
from app.core.config import settings as app_settings
from app.core.execution_context import flush_usage, new_turn_context, reset_execution_context, set_execution_context
from app.core.tenant_settings_cache import get_tenant_runtime
from app.core.rate_limit import limiter
from app.core.security import (
    create_workflow_test_run_continuation_token,
    decode_workflow_test_run_continuation_token,
)
from app.core.tenant_context import get_current_tenant
from app.domains.chat.services.credits import (
    BLOCKED_MESSAGE as CREDIT_BLOCKED_MESSAGE,
    check_and_reserve_credit,
    estimate_reservation_eur,
    release_tenant_credit_reservation,
)
from app.domains.agents.workflows.engine import _execute_workflow, _synthesize_input_output_nodes, resume_workflow_run
from app.domains.agents.runtime.loader import build_graph_config
from app.models import AgentSettings, AgentWorkflow, AgentWorkflowVersion, ToolDefinition
from app.domains.agents.schemas.workflows import (
    AgentWorkflowOut,
    AgentWorkflowPublishRequest,
    AgentWorkflowSummaryOut,
    AgentWorkflowUpsert,
    AgentWorkflowVersionDetail,
    AgentWorkflowVersionOut,
    WorkflowDefinition,
    WorkflowHttpPolicyOut,
    WorkflowAssignmentsUpdate,
    WorkflowTestRunContinueRequest,
    WorkflowTestRunRequest,
    WorkflowTestRunResult,
)

from app.domains.agents.workflows.validation import MAX_WORKFLOWS_PER_AGENT, validate_workflow_definition

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin/agents", tags=["admin"])
catalog_router = APIRouter(prefix="/admin", tags=["admin"])

_WORKFLOW_SLUG_PATH = Path(..., pattern=r"^[a-z][a-z0-9_-]*$")


async def _workflow_http_timeout_limit(db: DbSession) -> float:
    runtime = await get_tenant_runtime(db, get_current_tenant())
    return runtime.workflow_http_timeout_max_seconds


@catalog_router.get("/workflow-http-policy", response_model=WorkflowHttpPolicyOut)
async def get_workflow_http_policy(user: AIAdminUser, db: DbSession) -> WorkflowHttpPolicyOut:
    """Expose only the caller's effective workflow HTTP limit, never a
    platform-wide entitlement or another tenant's configuration."""
    return WorkflowHttpPolicyOut(max_timeout_seconds=await _workflow_http_timeout_limit(db))


async def _get_row(db, agent_slug: str, workflow_slug: str) -> AgentWorkflow | None:
    tenant_id = get_current_tenant()
    return await db.scalar(
        select(AgentWorkflow).where(
            AgentWorkflow.slug == workflow_slug,
            AgentWorkflow.tenant_id == tenant_id,
        )
    )


async def _list_rows(db) -> list[AgentWorkflow]:
    tenant_id = get_current_tenant()
    query = select(AgentWorkflow).where(AgentWorkflow.tenant_id == tenant_id)
    result = await db.scalars(query.order_by(AgentWorkflow.created_at))
    return list(result.all())


def _to_workflow_out(row: AgentWorkflow) -> AgentWorkflowOut:
    """
    Build the response schema from a row, migrating a never-yet-resaved
    legacy-shaped `definition` (input_schema/output top-level fields, no
    real input/output nodes) to the current node-based shape first.
    """
    out = AgentWorkflowOut.model_validate(row)
    if row.definition:
        out.definition = WorkflowDefinition.model_validate(_synthesize_input_output_nodes(dict(row.definition)))
    return out


async def _accessible_agent_slugs(db) -> set[str]:
    tenant_id = get_current_tenant()
    result = await db.scalars(select(AgentSettings.slug).where(AgentSettings.tenant_id == tenant_id))
    return set(result.all())


async def _accessible_tool_slugs(db) -> set[str]:
    tenant_id = get_current_tenant()
    result = await db.scalars(select(ToolDefinition.slug).where(ToolDefinition.tenant_id == tenant_id))
    return set(result.all())


async def _refresh_runtime(request: Request) -> None:
    runtime = getattr(request.app.state, "runtime", None)
    if runtime:
        await runtime.refresh_graph()


def _validate_assigned_agents(assigned: list[str], accessible: set[str]) -> list[str]:
    unique = list(dict.fromkeys(assigned))
    invalid = [slug for slug in unique if slug not in accessible]
    if invalid:
        raise HTTPException(status_code=422, detail=f"Unknown assigned agent(s): {', '.join(invalid)}")
    return unique


async def _reserve_workflow_test_credit(estimate_eur: float) -> float | None:
    tenant_id = get_current_tenant()
    check = await check_and_reserve_credit(tenant_id, estimate_eur)
    if check.hard_blocked:
        raise HTTPException(status_code=402, detail=CREDIT_BLOCKED_MESSAGE)
    return check.reserved_eur


def _estimate_workflow_reservation_eur(
    definition: dict[str, Any],
    registry: dict[str, Any],
    internal_model: str,
    *,
    paused_at_node_id: str | None = None,
    skipped_node_ids: set[str] | None = None,
) -> float:
    from app.domains.agents.workflows.validation import topological_levels

    nodes = {node["id"]: node for node in definition.get("nodes", [])}
    levels = topological_levels(nodes, definition.get("edges", []))
    if paused_at_node_id:
        pause_level = next((i for i, level in enumerate(levels) if paused_at_node_id in level), None)
        if pause_level is not None:
            levels = levels[pause_level + 1:]
    skipped = skipped_node_ids or set()
    estimate_eur = 0.0
    for node_id in (node_id for level in levels for node_id in level if node_id not in skipped):
        node = nodes[node_id]
        if node.get("type") == "agent":
            agent = registry.get(node.get("agent_slug"))
            if agent:
                estimate_eur += estimate_reservation_eur(
                    agent.default_model,
                    web_search_calls=int("web_search" in (agent.tools or [])),
                )
        elif node.get("type") == "summarize":
            estimate_eur += estimate_reservation_eur(internal_model)
        elif node.get("type") == "tool" and node.get("tool_slug") == "web_search":
            estimate_eur += estimate_reservation_eur(internal_model, calls=0, web_search_calls=1)
    return estimate_eur


def _check_enable_gate(agent: AgentSettings, enabled: bool) -> None:
    if enabled and (agent.agent_type or "standard") != "standard":
        raise HTTPException(
            status_code=422,
            detail=(
                f"Cannot enable a workflow on an agent with agent_type "
                f"'{agent.agent_type}' -- workflows require agent_type 'standard'."
            ),
        )


def _check_trigger_description(enabled: bool, trigger_description: str | None, description: str | None) -> None:
    """Once enabled, a workflow is exposed to its assigned agents as a
    callable tool, and trigger_description (falling back to description --
    see graph.py's make_workflow_tool) is the only thing the calling
    agent's LLM reads to decide whether to invoke it. Blank means an
    undiscoverable tool, silently never called."""
    if enabled and not (trigger_description or description or "").strip():
        raise HTTPException(
            status_code=422,
            detail=(
                "This workflow is enabled but has no trigger description (or description) -- "
                "the agent calling it needs that to know when to use it."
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
        "trigger_description": row.trigger_description,
        "enabled": row.enabled,
        "assigned_agent_slugs": row.assigned_agent_slugs or [],
        "definition": row.definition,
    }


def _parse_version_id(version_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(version_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Version not found") from exc


@catalog_router.get("/workflows", response_model=list[AgentWorkflowSummaryOut])
async def list_workflow_catalog(user: AIAdminUser, db: DbSession) -> list[AgentWorkflowSummaryOut]:
    result = await db.scalars(select(AgentWorkflow).order_by(AgentWorkflow.updated_at.desc()))
    return [AgentWorkflowSummaryOut.model_validate(row) for row in result.all()]


@catalog_router.put("/workflows/{workflow_slug}/assignments", response_model=AgentWorkflowSummaryOut)
async def update_workflow_assignments(
    workflow_slug: str,
    body: WorkflowAssignmentsUpdate,
    user: AIAdminUser,
    db: DbSession,
    request: Request,
) -> AgentWorkflowSummaryOut:
    row = await _get_row(db, "__workspace__", workflow_slug)
    if row is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    if not row.is_published or not row.enabled:
        raise HTTPException(status_code=422, detail="Only published and enabled workflows can be assigned")
    accessible = await _accessible_agent_slugs(db)
    row.assigned_agent_slugs = _validate_assigned_agents(body.assigned_agent_slugs, accessible)
    await db.commit()
    await db.refresh(row)
    await _refresh_runtime(request)
    return AgentWorkflowSummaryOut.model_validate(row)


@router.get("/{agent_slug}/workflows", response_model=list[AgentWorkflowSummaryOut])
async def list_agent_workflows(agent_slug: str, user: AIAdminUser, db: DbSession) -> list[AgentWorkflowSummaryOut]:
    """List all of this tenant's workflows (summary rows, no definition
    blobs). `agent_slug` is unused -- kept only because it's part of this
    router's URL shape; see `catalog_router`'s /workflows for the same
    listing under the tenant-level route."""
    rows = await _list_rows(db)
    return [AgentWorkflowSummaryOut.model_validate(r) for r in rows]


@router.get("/{agent_slug}/workflows/{workflow_slug}", response_model=AgentWorkflowOut)
async def get_agent_workflow(
    agent_slug: str, user: AIAdminUser, db: DbSession, workflow_slug: str = _WORKFLOW_SLUG_PATH,
) -> AgentWorkflowOut:
    """Get one workflow's full state (live + draft + publish state)."""
    row = await _get_row(db, agent_slug, workflow_slug)
    if row is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return _to_workflow_out(row)


@router.post("/{agent_slug}/workflows/{workflow_slug}/draft", response_model=AgentWorkflowOut)
async def save_agent_workflow_draft(
    agent_slug: str,
    user: AIAdminUser,
    db: DbSession,
    body: AgentWorkflowUpsert,
    workflow_slug: str = _WORKFLOW_SLUG_PATH,
) -> AgentWorkflowOut:
    """Save pending workflow edits as a draft. Creates the row if this
    (agent_slug, workflow_slug) pair doesn't exist yet -- this doubles as
    "create a new workflow." Never affects the live workflow or the
    running graph until /publish is called."""
    agent = None if agent_slug == "__workspace__" else await db.scalar(select(AgentSettings).where(AgentSettings.slug == agent_slug))
    if agent_slug != "__workspace__" and agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    if agent is not None:
        _check_enable_gate(agent, body.enabled)
    _check_trigger_description(body.enabled, body.trigger_description, body.description)
    accessible = await _accessible_agent_slugs(db)
    accessible_tools = await _accessible_tool_slugs(db)
    try:
        validate_workflow_definition(
            body.definition, accessible_agent_slugs=accessible, accessible_tool_slugs=accessible_tools,
            max_http_timeout_seconds=await _workflow_http_timeout_limit(db),
        )
    except ValueError as exc:
        logger.warning("Rejected workflow definition: %s", exc)
        raise HTTPException(status_code=422, detail="The workflow definition is invalid.") from exc
    assigned_agent_slugs = _validate_assigned_agents(body.assigned_agent_slugs, accessible)

    row = await _get_row(db, agent_slug, workflow_slug)
    if row is None:
        existing = await _list_rows(db)
        if len(existing) >= MAX_WORKFLOWS_PER_AGENT:
            raise HTTPException(
                status_code=422,
                detail=f"Tenant already has {MAX_WORKFLOWS_PER_AGENT} workflows, which is the maximum.",
            )
        row = AgentWorkflow(slug=workflow_slug, tenant_id=get_current_tenant())
        db.add(row)

    row.draft_definition = {
        "name": body.name,
        "description": body.description,
        "trigger_description": body.trigger_description,
        "enabled": body.enabled,
        "assigned_agent_slugs": assigned_agent_slugs,
        "definition": body.definition.model_dump(),
    }
    await db.commit()
    await db.refresh(row)
    return _to_workflow_out(row)


@router.post("/{agent_slug}/workflows/{workflow_slug}/publish", response_model=AgentWorkflowOut)
async def publish_agent_workflow(
    agent_slug: str,
    user: AIAdminUser,
    db: DbSession,
    request: Request,
    body: AgentWorkflowPublishRequest,
    workflow_slug: str = _WORKFLOW_SLUG_PATH,
) -> AgentWorkflowOut:
    """
    Publish this workflow's draft.

    - If a draft exists, copies it onto the live fields.
    - Snapshots the resulting live state as a new version, so each version
      number reflects what was actually live at that point (unlike a
      snapshot-before-apply, which would make version 1 an empty, useless
      pre-draft snapshot for a brand-new workflow).
    - Sets is_published = true and refreshes the running graph.
    """
    row = await _get_row(db, agent_slug, workflow_slug)
    if row is None or (row.draft_definition is None and row.definition is None):
        raise HTTPException(status_code=422, detail="Nothing to publish yet -- save a draft first.")

    agent = None if agent_slug == "__workspace__" else await db.scalar(select(AgentSettings).where(AgentSettings.slug == agent_slug))
    if agent_slug != "__workspace__" and agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    if row.draft_definition:
        draft = row.draft_definition
        definition = WorkflowDefinition.model_validate(draft["definition"])
        if agent is not None:
            _check_enable_gate(agent, draft["enabled"])
        _check_trigger_description(draft["enabled"], draft.get("trigger_description"), draft["description"])
        accessible = await _accessible_agent_slugs(db)
        accessible_tools = await _accessible_tool_slugs(db)
        assigned_agent_slugs = _validate_assigned_agents(draft.get("assigned_agent_slugs", []), accessible)
        try:
            validate_workflow_definition(
                definition, accessible_agent_slugs=accessible, accessible_tool_slugs=accessible_tools,
                max_http_timeout_seconds=await _workflow_http_timeout_limit(db),
            )
        except ValueError as exc:
            logger.warning("Rejected workflow draft: %s", exc)
            raise HTTPException(status_code=422, detail="The workflow definition is invalid.") from exc

        row.name = draft["name"]
        row.description = draft["description"]
        row.trigger_description = draft.get("trigger_description")
        row.enabled = draft["enabled"]
        row.assigned_agent_slugs = assigned_agent_slugs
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

    return _to_workflow_out(row)


@router.post("/{agent_slug}/workflows/{workflow_slug}/discard-draft", response_model=AgentWorkflowOut)
async def discard_agent_workflow_draft(
    agent_slug: str, user: AIAdminUser, db: DbSession, workflow_slug: str = _WORKFLOW_SLUG_PATH,
) -> AgentWorkflowOut:
    """Discard the pending draft and revert to the currently published state."""
    row = await _get_row(db, agent_slug, workflow_slug)
    if row is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    row.draft_definition = None
    await db.commit()
    await db.refresh(row)
    return _to_workflow_out(row)


@router.post("/{agent_slug}/workflows/{workflow_slug}/test-run", response_model=WorkflowTestRunResult)
@limiter.limit(lambda: app_settings.rate_limit_expensive)
async def test_run_agent_workflow(
    request: Request,
    agent_slug: str,
    user: AIAdminUser,
    db: DbSession,
    body: WorkflowTestRunRequest,
    workflow_slug: str = _WORKFLOW_SLUG_PATH,
) -> WorkflowTestRunResult:
    """
    Execute the posted workflow definition directly -- typically the
    editor's current, possibly-unsaved state -- against sample input.

    Makes real LLM/tool calls (billed to the tenant), same as a real chat
    turn through this workflow. Never persists anything: no AgentWorkflow
    row is read or written, and last_run_at is untouched -- test runs are
    explicitly separate from production "last run" data.
    """
    agent = await db.scalar(select(AgentSettings).where(AgentSettings.slug == agent_slug))
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    accessible = await _accessible_agent_slugs(db)
    accessible_tools = await _accessible_tool_slugs(db)
    try:
        validate_workflow_definition(
            body.definition, accessible_agent_slugs=accessible, accessible_tool_slugs=accessible_tools,
            max_http_timeout_seconds=await _workflow_http_timeout_limit(db),
        )
    except ValueError as exc:
        logger.warning("Rejected workflow test definition: %s", exc)
        raise HTTPException(status_code=422, detail="The workflow definition is invalid.") from exc

    registry, settings_map, _ = await build_graph_config(db)
    workflow_def = body.definition.model_dump()
    from app.domains.agents.runtime.llm import resolve_internal_model

    turn_ctx = await new_turn_context(
        db=db,
        tenant_id=get_current_tenant(),
        channel="workflow",
        actor_id=user.id,
        user_id=user.id,
        agent_slug=agent_slug,
    )
    ctx_token = set_execution_context(turn_ctx)
    reserved_eur = None
    try:
        internal_model = await resolve_internal_model()
        reserved_eur = await _reserve_workflow_test_credit(
            _estimate_workflow_reservation_eur(workflow_def, registry, internal_model)
        )
        result = await _execute_workflow(
            workflow_def=workflow_def,
            user_message="",
            registry=registry,
            settings_map=settings_map,
            input_values=body.input,
        )
        if result.status == "paused":
            token = create_workflow_test_run_continuation_token(
                variables=result.variables, skipped_node_ids=result.skipped_node_ids or [],
                paused_at_node_id=result.paused_at_node_id,
            )
            return WorkflowTestRunResult(
                status="paused", steps=result.step_trace,
                pending_question=result.pending_question, continuation_token=token,
            )
        return WorkflowTestRunResult(status="completed", output=result.output, steps=result.step_trace)
    finally:
        await flush_usage()
        reset_execution_context(ctx_token)
        if reserved_eur is not None:
            await release_tenant_credit_reservation(get_current_tenant(), reserved_eur)


class _TestRunPausedState:
    """Duck-typed stand-in for a WorkflowPausedRun row -- resume_workflow_run
    only reads .variables/.paused_at_node_id/.skipped_node_ids off it. Test
    runs decode this straight out of the client-held continuation token
    rather than loading a DB row."""
    def __init__(self, variables: dict, paused_at_node_id: str, skipped_node_ids: list[str]):
        self.variables = variables
        self.paused_at_node_id = paused_at_node_id
        self.skipped_node_ids = skipped_node_ids


@router.post("/{agent_slug}/workflows/{workflow_slug}/test-run/continue", response_model=WorkflowTestRunResult)
@limiter.limit(lambda: app_settings.rate_limit_expensive)
async def continue_test_run_agent_workflow(
    request: Request,
    agent_slug: str,
    user: AIAdminUser,
    db: DbSession,
    body: WorkflowTestRunContinueRequest,
    workflow_slug: str = _WORKFLOW_SLUG_PATH,
) -> WorkflowTestRunResult:
    """
    Continue a paused test-run (its own ask_user node was reached) with the
    given answer. Same non-persistence guarantee as test-run itself -- the
    resume state lives only in the signed continuation_token, never in
    workflow_paused_runs.
    """
    agent = await db.scalar(select(AgentSettings).where(AgentSettings.slug == agent_slug))
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")

    try:
        state = decode_workflow_test_run_continuation_token(body.continuation_token)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="Invalid or expired continuation token") from exc

    accessible = await _accessible_agent_slugs(db)
    accessible_tools = await _accessible_tool_slugs(db)
    try:
        validate_workflow_definition(
            body.definition, accessible_agent_slugs=accessible, accessible_tool_slugs=accessible_tools,
            max_http_timeout_seconds=await _workflow_http_timeout_limit(db),
        )
    except ValueError as exc:
        logger.warning("Rejected workflow resume definition: %s", exc)
        raise HTTPException(status_code=422, detail="The workflow definition is invalid.") from exc

    registry, settings_map, _ = await build_graph_config(db)
    paused_state = _TestRunPausedState(
        variables=state["variables"], paused_at_node_id=state["paused_at_node_id"],
        skipped_node_ids=state["skipped_node_ids"],
    )
    workflow_def = body.definition.model_dump()
    from app.domains.agents.runtime.llm import resolve_internal_model

    turn_ctx = await new_turn_context(
        db=db,
        tenant_id=get_current_tenant(),
        channel="workflow",
        actor_id=user.id,
        user_id=user.id,
        agent_slug=agent_slug,
    )
    ctx_token = set_execution_context(turn_ctx)
    reserved_eur = None
    try:
        internal_model = await resolve_internal_model()
        reserved_eur = await _reserve_workflow_test_credit(
            _estimate_workflow_reservation_eur(
                workflow_def,
                registry,
                internal_model,
                paused_at_node_id=state["paused_at_node_id"],
                skipped_node_ids=set(state["skipped_node_ids"]),
            )
        )
        result = await resume_workflow_run(
            paused_run=paused_state,
            answer=body.answer,
            workflow_def=workflow_def,
            registry=registry,
            settings_map=settings_map,
        )
        if result.status == "paused":
            token = create_workflow_test_run_continuation_token(
                variables=result.variables, skipped_node_ids=result.skipped_node_ids or [],
                paused_at_node_id=result.paused_at_node_id,
            )
            return WorkflowTestRunResult(
                status="paused", steps=result.step_trace,
                pending_question=result.pending_question, continuation_token=token,
            )
        return WorkflowTestRunResult(status="completed", output=result.output, steps=result.step_trace)
    finally:
        await flush_usage()
        reset_execution_context(ctx_token)
        if reserved_eur is not None:
            await release_tenant_credit_reservation(get_current_tenant(), reserved_eur)


@router.get("/{agent_slug}/workflows/{workflow_slug}/versions", response_model=list[AgentWorkflowVersionOut])
async def list_agent_workflow_versions(
    agent_slug: str, user: AIAdminUser, db: DbSession, workflow_slug: str = _WORKFLOW_SLUG_PATH,
) -> list[AgentWorkflowVersionOut]:
    """List version history for this workflow (newest first)."""
    row = await _get_row(db, agent_slug, workflow_slug)
    if row is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    result = await db.scalars(
        select(AgentWorkflowVersion)
        .where(AgentWorkflowVersion.agent_workflow_id == row.id)
        .order_by(AgentWorkflowVersion.version_number.desc())
    )
    return [AgentWorkflowVersionOut.model_validate(v) for v in result.all()]


@router.get(
    "/{agent_slug}/workflows/{workflow_slug}/versions/{version_id}",
    response_model=AgentWorkflowVersionDetail,
)
async def get_agent_workflow_version(
    agent_slug: str, version_id: str, user: AIAdminUser, db: DbSession, workflow_slug: str = _WORKFLOW_SLUG_PATH,
) -> AgentWorkflowVersionDetail:
    """Full snapshot for a single workflow version (view/diff)."""
    row = await _get_row(db, agent_slug, workflow_slug)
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


@router.post("/{agent_slug}/workflows/{workflow_slug}/restore/{version_id}", response_model=AgentWorkflowOut)
async def restore_agent_workflow_version(
    agent_slug: str,
    version_id: str,
    user: AIAdminUser,
    db: DbSession,
    request: Request,
    workflow_slug: str = _WORKFLOW_SLUG_PATH,
) -> AgentWorkflowOut:
    """
    Roll back this workflow to a previous version.

    Archives the current live state as a new version (same as publish),
    then applies the target version's snapshot to the live row.
    """
    row = await _get_row(db, agent_slug, workflow_slug)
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
    row.trigger_description = snapshot.get("trigger_description")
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

    return _to_workflow_out(row)


@router.delete("/{agent_slug}/workflows/{workflow_slug}", status_code=204)
async def delete_agent_workflow(
    agent_slug: str, user: AIAdminUser, db: DbSession, request: Request, workflow_slug: str = _WORKFLOW_SLUG_PATH,
) -> None:
    """Delete this workflow. Cascades to its versions."""
    row = await _get_row(db, agent_slug, workflow_slug)
    if row is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    await db.delete(row)
    await db.commit()

    runtime = getattr(request.app.state, "runtime", None)
    if runtime:
        await runtime.refresh_graph()
