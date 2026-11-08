import asyncio
import json
import logging
import re
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, Response, status
from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from sqlalchemy import func, select, update
from sqlalchemy.orm import defer
from sse_starlette.sse import EventSourceResponse

from app.domains.agents.memory_context import format_user_profile
from app.domains.agents.services.analysis_results import restore_results
from app.domains.chat.services.projects import build_project_context, ProjectTurnContext
from app.domains.chat.services.file_context import active_files, conversation_files, file_manifest
from app.domains.agents.citations import unmatched_citation_ranks
from app.domains.agents.graph.content import as_text
from app.domains.agents.runtime.catalogue import DEFAULT_MODEL, get_entry, is_model_allowed
from app.domains.platform.services.catalogue_store import assert_model_runnable
from app.domains.agents.runtime.llm import resolve_agent_model
from app.domains.coding.runtime.adapters.sse import to_sse
from app.domains.coding.runtime.runner import run_coding_turn
from app.domains.agents.graph.context import resolve_effective_mode
from app.domains.agents.graph.budgets import graph_recursion_limit
from app.domains.agents.graph.builder import build_graph, clean_citations
from app.domains.agents.runtime.loader import RuntimeDep
from app.domains.agents.services.visibility import agent_allowed, agent_visible
from app.domains.chat.routers.conversations import get_owned_conversation
from app.domains.chat.routers.uploads import _sanitize_filename
from app.domains.chat.services.credits import (
    BLOCKED_MESSAGE as CREDIT_BLOCKED_MESSAGE,
    check_and_reserve_credit,
    estimate_reservation_eur,
    release_tenant_credit_reservation,
)
from app.domains.chat.services.markdown_to_docx import markdown_to_docx
from app.api.deps import CurrentUser, DbSession
from app.db.session import tenant_scoped_session
from app.models import (
    AgentSettings, ChatAttachment, CodingWorkspace, Conversation, LLMConnectionModel, Message,
    TokenUsage, UserRole,
)
from app.domains.chat.schemas import (
    AgentOut,
    ChatRequest,
    EditMessageRequest,
    JiraTicketDraft,
    JiraTicketCreateRequest,
    JiraTicketOut,
    MessageCostCallOut,
    MessageCostOut,
    PendingQuestionAnswerRequest,
    RegenerateRequest,
    ReportExportRequest,
)
from app.clients.jira import get_first_jira_connector, get_jira_service_from_connector
from app.core.config import settings as app_settings
from app.core.errors import ErrorCode, classify_exception, public_error
from app.core.execution_context import (
    flush_usage,
    new_turn_context,
    record_usage_from_context,
    reset_execution_context,
    set_execution_context,
)
from app.core.rate_limit import limiter
from app.core.tracing import new_langfuse_handler, trace_config, trace_url_from_id
from app.domains.chat.services.history_summary import invalidate_history_summary
from app.domains.chat.services.titles import ensure_conversation_title, start_title_generation
from app.core.tenant_context import get_current_tenant

logger = logging.getLogger(__name__)

router = APIRouter(tags=["chat"])

_TOOL_DETAIL_ARG = {
    "retrieve": "query",
    "web_search": "query",
    "read_skill": "skill_name",
    "create_jira_ticket": "summary",
    "get_jira_ticket": "ticket_key",
    "execute_code": "task",
}

# A safety ceiling, not a display width -- the frontend truncates to one
# line and expands to this on click, so this just bounds how much an
# unusually verbose model response can put into a step event.
_MAX_STEP_DETAIL_LEN = 300

_SPREADSHEET_MIMES = (
    "text/csv",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
)

_CHART_REFERENCE = re.compile(r"\]\(chart:([A-Za-z][A-Za-z0-9_-]{0,63})\)")

def _spreadsheet_refs(attachments) -> list[dict]:
    """The subset of attachments the sandbox can load as dataframes."""
    return [
        {"id": str(att.id), "filename": att.filename, "s3_bucket": att.s3_bucket, "s3_key": att.s3_key}
        for att in attachments
        if att.extraction_status in (None, "ready") and (
            (att.mime_type or "").lower() in _SPREADSHEET_MIMES
            or att.filename.lower().endswith((".csv", ".xlsx", ".xls"))
        )
    ]


@router.get("/agents", response_model=list[AgentOut])
async def list_agents(user: CurrentUser, db: DbSession) -> list[AgentOut]:
    """
    List all available agents.

    Args:
        user: Current authenticated user
        db: Database session

    Returns:
        List of available agents with their details
    """
    from sqlalchemy import select as sa_select
    result = await db.scalars(sa_select(AgentSettings).order_by(AgentSettings.slug))
    rows = result.all()
    return [
        AgentOut(
            slug=r.slug,
            name=r.name,
            description=r.description,
            tools=r.tools or [],
            suggested_prompts=r.suggested_prompts or [],
            allow_uploads=r.allow_uploads,
            agent_type=r.agent_type if r.agent_type else "standard",
            is_router=bool(r.is_router),
            is_orchestrator=bool(r.is_orchestrator),
            memory_enabled=bool(r.memory_enabled),
            model_id=r.llm_model,
        )
        for r in rows
        if agent_visible(r, user)
    ]


def _chunk_text(chunk) -> str:
    """Extract plain text from a message chunk."""
    if isinstance(chunk, dict):
        content = chunk.get("content", "")
        if not content and "data" in chunk and isinstance(chunk["data"], dict):
            content = chunk["data"].get("content", "")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(
                part.get("text", "")
                for part in content
                if isinstance(part, dict) and part.get("type") == "text"
            )
        return ""

    content = getattr(chunk, "content", None)
    if content is None:
        content = getattr(chunk, "text", None)
    if content is None:
        content = getattr(chunk, "data", None)
        if isinstance(content, dict):
            content = content.get("content", "")
    if content is None:
        content = ""

    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict):
                if part.get("type") == "text":
                    parts.append(part.get("text", ""))
                elif "text" in part:
                    parts.append(part.get("text", ""))
        return "".join(parts)
    return ""


def _chart_display_title(chart_id: str, chart: object) -> str:
    """Extract a safe, useful fallback heading from a Plotly chart payload."""
    title: object = None
    if isinstance(chart, dict):
        layout = chart.get("layout")
        if isinstance(layout, dict):
            title = layout.get("title")
    if isinstance(title, dict):
        title = title.get("text")
    if isinstance(title, str):
        normalized = " ".join(title.split())
        if normalized:
            return normalized[:160]
    return chart_id.replace("_", " ").replace("-", " ").title()


def _append_unreferenced_charts(assistant_text: str, charts: dict) -> str:
    """Never persist a generated chart that the user cannot see.

    The model is instructed to place each chart beside its explanation. This
    small fallback covers a model that successfully saved a chart but omitted
    its markdown reference in the final text.
    """
    referenced = set(_CHART_REFERENCE.findall(assistant_text))
    missing = [(chart_id, chart) for chart_id, chart in charts.items() if chart_id not in referenced]
    if not missing:
        return assistant_text
    blocks = ["## Charts"]
    for chart_id, chart in missing:
        title = _chart_display_title(chart_id, chart)
        blocks.append(f"### {title}\n\n![{title}](chart:{chart_id})")
    return assistant_text.rstrip() + "\n\n" + "\n\n".join(blocks)


def _describe_tool_call(tool_name: str, args: dict) -> str | None:
    """Short, safe-to-show detail for a live 'tool_call' step event.

    Only surfaces args that are inherently short and non-sensitive (a search
    query, a ticket key/summary, a schema.table pair, execute_code's
    model-written one-line task description) -- never a Jira description
    body, SQL text, or the code itself, and never anything for a dynamic
    workflow tool since its arg shape is per-workflow and unknown here.
    """
    if not isinstance(args, dict):
        return None
    if tool_name == "coding_workspace":
        return ("Workspace: " + str(args.get("operation", "operation")) + (" · " + str(args["path"]) if args.get("path") else ""))[:_MAX_STEP_DETAIL_LEN]
    if tool_name.endswith("_describe_table"):
        schema, table = args.get("schema_name"), args.get("table")
        if not isinstance(schema, str) or not isinstance(table, str) or not schema.strip() or not table.strip():
            return None
        detail = f"{schema.strip()}.{table.strip()}"
    else:
        arg_name = _TOOL_DETAIL_ARG.get(tool_name)
        if not arg_name:
            return None
        detail = args.get(arg_name)
        if not isinstance(detail, str) or not detail.strip():
            return None
        detail = detail.strip()
    if len(detail) > _MAX_STEP_DETAIL_LEN:
        detail = detail[:_MAX_STEP_DETAIL_LEN].rstrip() + "…"
    return detail


def _step_payload_for(event: dict, agent_slugs: set[str], draft_registry: dict) -> dict | None:
    """Map one astream_events event to a live 'step' payload, or None if it isn't one.

    Kept free of the surrounding SSE/persistence machinery so step behavior is
    unit-testable without driving a whole graph run. Dedup stays with the
    caller, since that is stateful across events.
    """
    kind = event.get("event")
    name = event.get("name", "")

    if kind == "on_chain_start":
        if name == "router":
            return {"step": "routing"}
        if name == "reflect":
            return {"step": "verifying"}
    if kind in ("on_chain_start", "on_chain_stream") and name in agent_slugs:
        spec = draft_registry.get(name)
        return {"step": "thinking", "detail": spec.name if spec else None}
    if kind == "on_custom_event":
        data = event.get("data") or {}
        if name in {"coding_activity", "analysis_activity"}:
            return data
        if name == "progress":
            return {"step": data.get("step"), "detail": data.get("detail")}
        if name == "tool_call":
            tool_name = data.get("tool") or ""
            return {
                "step": "tool_call",
                "tool": tool_name,
                "detail": _describe_tool_call(tool_name, data.get("args") or {}),
                **({"id": data["id"]} if data.get("id") else {}),
            }
    return None


def _coding_runtime_setup_response(detail: str) -> EventSourceResponse:
    """A coding turn cannot start without a ready workspace; never fall back to graph."""
    async def event_generator():
        error = public_error(ErrorCode.INVALID_REQUEST, detail=detail, retryable=False)
        yield {"event": "error", "data": json.dumps(error.payload())}
    return EventSourceResponse(event_generator())


def _coding_runtime_response(
    *,
    conversation_id: uuid.UUID,
    agent: str,
    llm_content: str,
    mode: str,
    user,
    agent_row: AgentSettings,
    workspace: CodingWorkspace,
    needs_title: bool,
    title_content: str,
    user_message_id: str | None = None,
    model_override: str | None = None,
    reasoning_level: str | None = None,
) -> EventSourceResponse:
    """SSE adapter for the standalone coding runtime.

    Kept separate from the graph generator until the runtime proves parity. The
    flag is off by default; enabling it never falls back silently mid-stream.
    """
    async def event_generator():
        collected: list[str] = []
        activities: list[dict] = []
        reserved_credit_eur: float | None = None
        ctx_token = None
        turn_ctx = None
        cancelled = asyncio.Event()
        task: asyncio.Task | None = None
        message_id = str(uuid.uuid4())
        trace_id = message_id.replace("-", "")
        langfuse_handler = new_langfuse_handler(trace_id=trace_id)
        turn_result = None
        failure: BaseException | None = None

        try:
            async with tenant_scoped_session() as runtime_db:
                turn_ctx = await new_turn_context(
                    db=runtime_db, tenant_id=get_current_tenant(), channel="chat",
                    actor_id=user.id, user_id=user.id, conversation_id=conversation_id,
                    message_id=message_id, agent_slug=agent, trace_id=trace_id,
                )
            ctx_token = set_execution_context(turn_ctx)
            turn_ctx.budget.limits.setdefault("coding_operations", app_settings.coding_max_operations)
            if model_override:
                from app.core.tenant_settings_cache import get_tenant_runtime
                async with tenant_scoped_session() as selection_db:
                    tenant_runtime = await get_tenant_runtime(selection_db, user.tenant_id)
                if not is_model_allowed(
                    model_override, tenant_runtime.sovereignty_profile,
                    tenant_runtime.include_sovereign_models,
                ):
                    raise HTTPException(422, "The selected model is not permitted by the tenant profile.")
                await assert_model_runnable(model_override)
                model = model_override
            else:
                model = await resolve_agent_model(agent_row.llm_model or DEFAULT_MODEL)
            entry = get_entry(model)
            if reasoning_level and (entry is None or reasoning_level not in entry.reasoning_efforts):
                raise HTTPException(422, "The selected reasoning level is not supported by this model.")
            reasoning = reasoning_level
            if reasoning is None and entry is not None and entry.supports_reasoning_effort:
                reasoning = entry.default_reasoning_effort
                if reasoning in {"omit", "none", ""}:
                    reasoning = None
            logger.warning(
                "Coding runtime start conv=%s agent=%s model=%s reasoning=%s",
                conversation_id, agent, model, reasoning,
            )
            estimate_mode = resolve_effective_mode(mode, llm_content)
            estimate_eur = estimate_reservation_eur(model, mode=estimate_mode, web_search_calls=0)
            credit_check = await check_and_reserve_credit(get_current_tenant(), estimate_eur)
            reserved_credit_eur = credit_check.reserved_eur
            if credit_check.hard_blocked:
                yield {"event": "token", "data": json.dumps({"delta": CREDIT_BLOCKED_MESSAGE})}
                async with tenant_scoped_session() as session:
                    session.add(Message(
                        id=uuid.UUID(message_id), conversation_id=conversation_id,
                        role="assistant", content=CREDIT_BLOCKED_MESSAGE, agent_id=agent,
                        status="blocked", error_category=ErrorCode.CREDIT_EXHAUSTED.value,
                    ))
                    await session.commit()
                yield {"event": "done", "data": json.dumps({"message_id": message_id, "title": None})}
                return

            if needs_title:
                start_title_generation(conversation_id, title_content)
            queue: asyncio.Queue = asyncio.Queue()

            async def emit(event) -> None:
                payload = to_sse(event)
                if payload:
                    await queue.put(payload)

            async def worker() -> None:
                nonlocal turn_result, failure
                try:
                    turn_result = await run_coding_turn(
                        tenant_id=user.tenant_id, user_id=user.id,
                        conversation_id=conversation_id, workspace_id=workspace.id,
                        agent_slug=agent, repository=workspace.repository,
                        model=model, reasoning_level=reasoning, user_message=llm_content,
                        emit=emit, cancelled=cancelled,
                    )
                except BaseException as exc:
                    failure = exc
                finally:
                    await queue.put(None)

            task = asyncio.create_task(worker())
            yield {"event": "agent", "data": json.dumps({"agent": agent})}
            while True:
                item = await queue.get()
                if item is None:
                    break
                if item.get("event") == "step":
                    activities.append({"activity": json.loads(item["data"])})
                elif item.get("event") == "token":
                    collected.append(json.loads(item["data"]).get("delta", ""))
                yield item
            if failure is not None:
                raise failure
            if turn_result is not None:
                logger.warning(
                    "Coding runtime finished conv=%s status=%s steps=%s",
                    conversation_id, turn_result.status, turn_result.steps,
                )
            final_text = "".join(collected).strip()
            if turn_result is not None and turn_result.text and turn_result.text not in collected:
                final_text = turn_result.text
                yield {"event": "token", "data": json.dumps({"delta": final_text})}
            if not final_text and turn_result is not None and turn_result.error:
                final_text = turn_result.error
            trace_url = trace_url_from_id(trace_id) if langfuse_handler is not None else None
            title = None
            async with tenant_scoped_session() as session:
                session.add(Message(
                    id=uuid.UUID(message_id), conversation_id=conversation_id,
                    role="assistant", content=final_text, agent_id=agent, agent_type="coding",
                    tool_calls_log=activities or None, trace_url=trace_url,
                ))
                if needs_title:
                    title = await ensure_conversation_title(session, conversation_id, title_content)
                await session.execute(update(Conversation).where(Conversation.id == conversation_id).values(updated_at=func.now()))
                await session.commit()
            done = {"message_id": message_id, "title": title, "has_trace": trace_url is not None}
            if user_message_id:
                done["user_message_id"] = user_message_id
            yield {"event": "done", "data": json.dumps(done)}
            if title:
                yield {"event": "title", "data": json.dumps({"title": title})}
        except Exception as exc:
            logger.exception("Coding runtime stream failed for conversation %s", conversation_id)
            error = classify_exception(exc)
            try:
                async with tenant_scoped_session() as session:
                    session.add(Message(
                        id=uuid.UUID(message_id), conversation_id=conversation_id,
                        role="assistant", content=error.detail, agent_id=agent,
                        status="error", error_category=error.code.value,
                        tool_calls_log=activities or None,
                    ))
                    await session.commit()
            except Exception:
                logger.exception("Failed to persist coding runtime error for conv=%s", conversation_id)
            yield {"event": "error", "data": json.dumps(error.payload())}
        finally:
            cancelled.set()
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except BaseException:
                    pass
            if turn_ctx is not None:
                turn_ctx.cancel.cancel()
            await flush_usage()
            if ctx_token is not None:
                reset_execution_context(ctx_token)
            if reserved_credit_eur is not None:
                release_tenant_id = get_current_tenant()
                if release_tenant_id:
                    await release_tenant_credit_reservation(release_tenant_id, reserved_credit_eur)

    return EventSourceResponse(event_generator())


def _make_stream_response(
    *,
    conversation_id: uuid.UUID,
    agent: str,
    entry_agent: str,
    llm_content: str,
    mode: str,
    force_agent: bool,
    forced_agent_slug: str | None,
    default_agent: str,
    all_sources: list[dict],
    user_allowed_slugs: list[str],
    user_id: uuid.UUID,
    user_email: str,
    graph,
    draft_registry: dict,
    needs_title: bool,
    title_content: str,
    user_message_id: str | None = None,
    input_messages: list | None = None,
    pending_attachments: list[dict] | None = None,
    pending_contract_review: dict | None = None,
    user_profile_context: str = "",
    project_turn: ProjectTurnContext | None = None,
    file_attachments: list | None = None,
) -> EventSourceResponse:
    """Build an SSE EventSourceResponse for agent streaming.

    Shared by chat_stream, regenerate, and edit endpoints.
    When input_messages is provided (edit/regenerate), the LangGraph checkpoint
    is reset so the agent sees a clean history instead of appending to stale state.
    """

    # Reference ranks are stable for the entire turn, including routed agents.
    all_sources = list(all_sources)
    turn_files = list(file_attachments or []) + list(project_turn.attachments if project_turn else [])
    for attachment in turn_files:
        if any(source.get("id") == str(attachment.id) for source in all_sources):
            continue
        all_sources.append({
            "rank": len(all_sources) + 1, "title": attachment.filename,
            "id": str(attachment.id), "url": None,
            "download_url": f"/api/projects/{attachment.project_id}/files/{attachment.id}/download" if attachment.project_id else None,
        })

    async def event_generator():
        collected: list[str] = []
        reserved_credit_eur: float | None = None
        ctx_token = None
        turn_ctx = None
        routed_agent = agent
        completed_analysis_text = ""
        charts: dict = {}
        analysis_results: dict = {}
        sources: list[dict] = []
        tool_calls_log: list[dict] = []
        try:
            message_id = str(uuid.uuid4())
            trace_id = message_id.replace("-", "")
            langfuse_handler = new_langfuse_handler(trace_id=trace_id)
            config = {
                "configurable": {"thread_id": str(conversation_id)},
                "recursion_limit": graph_recursion_limit(resolve_effective_mode(mode, llm_content)),
            }
            config = trace_config(
                config, conversation_id=str(conversation_id), user_id=str(user_id), agent_slug=agent,
                handler=langfuse_handler,
            )

            if input_messages is not None:
                try:
                    await graph.aupdate_state(config, {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES)]})
                except Exception:
                    logger.warning("Failed to reset checkpoint for conv=%s", conversation_id)

            input_state = {
                "messages": input_messages if input_messages is not None else [HumanMessage(content=llm_content)],
                "user_request": llm_content,
                "file_manifest": file_manifest(turn_files),
                "_file_tools_enabled": False,
                "_analysis_results_enabled": False,
                "analysis_results": {},
                "new_analysis_results": {},
                "current_agent": agent,
                "orchestrator_agent": entry_agent,
                "orchestrator_history": [],
                "_orchestrator_result_pending": False,
                "forced_agent": None,
                "mode": mode,
                "effective_mode": None,
                "_mode_resolution_logged": False,
                "_history_recall_enabled": False,
                "_context_error": None,
                "step_count": 0,
                "_execute_code_calls": 0,
                "_answer_validation_attempts": 0,
                "_answer_needs_repair": False,
                "_analysis_completion_attempts": 0,
                "_analysis_needs_completion": False,
                "reflection_done": False,
                "_needs_rethink": False,
                "_needs_revision": False,
                "_memory_revised": False,
                "memory_context": "",
                "commitment_context": "",
                "recall_context": "",
                "memory_pipeline_enabled": False,
                "memory_disabled": bool(project_turn and project_turn.context),
                "project_context": project_turn.context if project_turn else "",
                "_project_scope": project_turn.project_id if project_turn else None,
                "project_file_context": project_turn.file_context if project_turn else "",
                "user_profile_context": user_profile_context,
                "sources": all_sources,
                "_citation_registry": {
                    str(s["id"]): s["rank"] for s in all_sources if s.get("id")
                },
                "user_allowed_slugs": user_allowed_slugs,
                "user_id": str(user_id),
                "user_email": user_email,
                "conversation_id": str(conversation_id),
                "agent_message_id": message_id,
                "trace_id": trace_id,
                "pending_attachments": (pending_attachments or []) + _spreadsheet_refs(project_turn.attachments if project_turn else []),
                "pending_contract_review": pending_contract_review,
                "pending_new_question": None,
                "pending_charts": None,
                "pending_workflow_runs": None,
            }
            input_state["analysis_results"] = await restore_results(input_state)
            if input_messages is not None:
                input_state["routing_agent"] = None
                input_state["routing_entry_agent"] = None
            if force_agent:
                forced = forced_agent_slug or default_agent
                input_state["forced_agent"] = forced
                input_state["current_agent"] = forced
                input_state["orchestrator_agent"] = forced
                input_state["routing_agent"] = forced
                input_state["routing_entry_agent"] = entry_agent

            logger.warning("Chat stream start conv=%s agent=%s mode=%s", conversation_id, agent, mode)

            tenant_id = get_current_tenant()
            async with tenant_scoped_session() as runtime_db:
                turn_ctx = await new_turn_context(
                    db=runtime_db,
                    tenant_id=tenant_id,
                    channel="chat",
                    actor_id=user_id,
                    user_id=user_id,
                    conversation_id=conversation_id,
                    message_id=message_id,
                    agent_slug=agent,
                    trace_id=trace_id,
                )
            ctx_token = set_execution_context(turn_ctx)
            spec = draft_registry.get(agent) or draft_registry.get(entry_agent)
            model_for_estimate = spec.default_model if spec else DEFAULT_MODEL
            estimate_mode = resolve_effective_mode(mode, llm_content)
            estimate_eur = estimate_reservation_eur(
                model_for_estimate,
                mode=estimate_mode,
                web_search_calls=int("web_search" in (spec.tools or [])) if spec else 0,
            )
            credit_check = await check_and_reserve_credit(tenant_id, estimate_eur)
            reserved_credit_eur = credit_check.reserved_eur

            if credit_check.hard_blocked:
                blocked_text = CREDIT_BLOCKED_MESSAGE
                yield {"event": "token", "data": json.dumps({"delta": blocked_text})}
                async with tenant_scoped_session() as session:
                    session.add(Message(
                        id=uuid.UUID(message_id), conversation_id=conversation_id,
                        role="assistant", content=blocked_text, agent_id=agent, status="blocked",
                        error_category=ErrorCode.CREDIT_EXHAUSTED.value,
                    ))
                    await session.commit()
                yield {"event": "done", "data": json.dumps({"message_id": message_id, "title": None})}
                return

            assistant_text = ""
            if needs_title:
                start_title_generation(conversation_id, title_content)
            sources: list[dict] = []
            charts: dict = {}
            workflow_runs: list[dict] = []
            new_pending_question: dict | None = None
            contract_review_result: dict | None = None
            title: str | None = None
            agent_slugs = set(draft_registry.keys())
            tool_calls_log: list[dict] = []
            last_step_key: tuple | None = None

            def _step_event(payload: dict) -> dict | None:
                nonlocal last_step_key
                key = (payload.get("step"), payload.get("tool"), payload.get("detail"), payload.get("id"), payload.get("status"), payload.get("output"), payload.get("job_state"), json.dumps(payload.get("saved_results"), sort_keys=True), json.dumps(payload.get("tasks"), sort_keys=True))
                if key == last_step_key:
                    return None
                last_step_key = key
                return {"event": "step", "data": json.dumps(payload)}

            async for event in graph.astream_events(input_state, config, version="v2"):
                kind = event.get("event")
                name = event.get("name", "")

                step_payload = _step_payload_for(event, agent_slugs, draft_registry)
                if step_payload:
                    step_event = _step_event(step_payload)
                    if step_event:
                        previous = next((row for row in tool_calls_log
                                         if step_payload.get("id") and row.get("activity", {}).get("id") == step_payload["id"]), None)
                        if previous is not None:
                            previous["activity"] = step_payload
                        else:
                            tool_calls_log.append({"activity": step_payload})
                        yield step_event

                if kind == "on_chain_start" and name == "tools":
                    tool_input = event.get("data", {}).get("input", {})
                    state_tools = tool_input.get("messages", []) if isinstance(tool_input, dict) else []
                    # The tools node executes only the last AI batch, not all
                    # historical calls (which would grow quadratically).
                    for msg in state_tools[-1:]:
                        tc = getattr(msg, "tool_calls", None) if not isinstance(msg, dict) else msg.get("tool_calls")
                        if tc:
                            for t in tc:
                                tool_call_id = t.get("id") if isinstance(t, dict) else getattr(t, "id", None)
                                tool_calls_log.append({
                                    "tool": t.get("name") if isinstance(t, dict) else getattr(t, "name", None),
                                    "args": t.get("args") if isinstance(t, dict) else getattr(t, "args", {}),
                                    "tool_call_id": tool_call_id,
                                    "timestamp": datetime.now().isoformat(),
                                    "status": "started",
                                })
                elif kind == "on_chain_end":
                    output = event.get("data", {}).get("output", {})
                    if isinstance(output, dict):
                        if output.get("_orchestrator_result_pending") and output.get("agent_type") == "data_analysis":
                            completed_analysis_text = clean_citations(as_text(output.get("response_text") or ""))
                        if output.get("current_agent"):
                            new_agent = output["current_agent"]
                            if new_agent != routed_agent:
                                new_spec = draft_registry.get(new_agent)
                                old_spec = draft_registry.get(routed_agent)
                                new_is_orchestrator = new_spec and (new_spec.is_router or new_spec.is_orchestrator)
                                old_is_specialist = old_spec and not (old_spec.is_router or old_spec.is_orchestrator)

                                if not (old_is_specialist and new_is_orchestrator):
                                    routed_agent = new_agent
                                    yield {"event": "agent", "data": json.dumps({"agent": routed_agent})}
                        if output.get("sources"):
                            sources = output["sources"]
                        if output.get("pending_charts"):
                            charts = output["pending_charts"]
                        if output.get("new_analysis_results"):
                            analysis_results = output["new_analysis_results"]
                        if output.get("pending_workflow_runs"):
                            workflow_runs = output["pending_workflow_runs"]
                        if output.get("pending_new_question"):
                            new_pending_question = output["pending_new_question"]
                        if output.get("contract_review"):
                            contract_review_result = output["contract_review"]

                        if name == "tools":
                            node_messages = output.get("messages", [])
                            for msg in node_messages:
                                msg_type = getattr(msg, "type", None) if not isinstance(msg, dict) else msg.get("type")
                                if msg_type == "tool":
                                    tool_id = getattr(msg, "tool_call_id", None) if not isinstance(msg, dict) else msg.get("tool_call_id")
                                    result = _chunk_text(msg)
                                    if tool_id:
                                        for entry in tool_calls_log:
                                            if entry.get("tool_call_id") == tool_id and entry.get("status") == "started":
                                                entry["result"] = result
                                                entry["status"] = "completed"
                                                break
                                        else:
                                            for entry in tool_calls_log:
                                                if entry.get("status") == "started":
                                                    entry["result"] = result
                                                    entry["tool_call_id"] = tool_id
                                                    entry["status"] = "completed"
                                                    break
                                    else:
                                        for entry in tool_calls_log:
                                            if entry.get("status") == "started":
                                                entry["result"] = result
                                                entry["status"] = "completed"
                                                break

                        if output.get("response_text"):
                            assistant_text = clean_citations(as_text(output["response_text"]))
                        if not assistant_text:
                            node_messages = output.get("messages", [])
                            for msg in reversed(node_messages):
                                msg_type = getattr(msg, "type", None) if not isinstance(msg, dict) else msg.get("type")
                                if msg_type in ("ai", "assistant"):
                                    text = _chunk_text(msg)
                                    if text:
                                        assistant_text = clean_citations(text)
                                        break

            yield {"event": "agent", "data": json.dumps({"agent": routed_agent})}

            if not assistant_text:
                try:
                    final_state = await graph.aget_state(config)
                    final_values = final_state.values if final_state else {}
                except Exception:
                    final_values = {}
                if isinstance(final_values, dict):
                    state_text = final_values.get("response_text")
                    if state_text:
                        assistant_text = clean_citations(as_text(state_text))
                        logger.warning(
                            "Captured assistant text from final state conv=%s len=%d",
                            conversation_id,
                            len(assistant_text),
                        )
                if not assistant_text:
                    final_messages = final_values.get("messages", []) if isinstance(final_values, dict) else []
                    for m in reversed(final_messages):
                        msg_type = getattr(m, "type", None) if not isinstance(m, dict) else m.get("type")
                        if msg_type in ("ai", "assistant"):
                            text = _chunk_text(m)
                            if text:
                                assistant_text = clean_citations(text)
                                break

            if charts:
                assistant_text = _append_unreferenced_charts(assistant_text, charts)

            if assistant_text:
                logger.warning(
                    "Final assistant text conv=%s len=%d",
                    conversation_id,
                    len(assistant_text),
                )
                collected.append(assistant_text)
                yield {"event": "token", "data": json.dumps({"delta": assistant_text})}

            if sources:
                unmatched = unmatched_citation_ranks("".join(collected), sources)
                if unmatched:
                    logger.warning(
                        "conv=%s answer cited ranks absent from the registry: %s",
                        conversation_id, unmatched,
                    )
                yield {"event": "sources", "data": json.dumps({"sources": sources})}
            if charts:
                yield {"event": "chart", "data": json.dumps({"charts": charts})}
            if contract_review_result:
                yield {"event": "contract_review", "data": json.dumps({"contract_review": contract_review_result})}

            logger.warning("Streaming done for conv=%s", conversation_id)
            trace_url = trace_url_from_id(trace_id) if langfuse_handler is not None else None

            try:
                async with tenant_scoped_session() as session:
                    is_redundant_pause_turn = (
                        bool(new_pending_question)
                        and not assistant_text.strip()
                        and not sources
                        and not charts
                        and not workflow_runs
                    )
                    if not is_redundant_pause_turn:
                        session.add(
                            Message(
                                id=uuid.UUID(message_id),
                                conversation_id=conversation_id,
                                role="assistant",
                                content=assistant_text,
                                agent_id=routed_agent,
                                agent_type=(
                                    draft_registry.get(routed_agent).agent_type
                                    if draft_registry.get(routed_agent) else None
                                ),
                                citations=sources,
                                tool_calls_log=tool_calls_log if tool_calls_log else None,
                                workflow_runs=workflow_runs if workflow_runs else None,
                                trace_url=trace_url,
                                chart_data=charts if charts else None,
                                analysis_results=analysis_results or None,
                                contract_review=contract_review_result if contract_review_result else None,
                            )
                        )
                    if needs_title:
                        title = await ensure_conversation_title(session, conversation_id, title_content)
                    conv_values: dict = {"updated_at": func.now()}
                    await session.execute(
                        update(Conversation)
                        .where(Conversation.id == conversation_id)
                        .values(**conv_values)
                    )
                    await session.commit()
                    logger.warning("Message persisted, id=%s", message_id)
            except Exception:
                logger.exception("Persistence failed for conv=%s", conversation_id)

            done_data: dict = {"message_id": message_id, "title": title}
            if user_message_id:
                done_data["user_message_id"] = user_message_id
            done_data["has_trace"] = trace_url is not None
            if workflow_runs:
                done_data["workflow_runs"] = workflow_runs
            if new_pending_question:
                done_data["new_pending_question"] = new_pending_question
            yield {
                "event": "done",
                "data": json.dumps(done_data),
            }
            if title:
                yield {
                    "event": "title",
                    "data": json.dumps({"title": title}),
                }
        except Exception as exc:
            logger.exception("Chat stream failed for conversation %s", conversation_id)
            error = classify_exception(exc)
            partial_text = ""
            if completed_analysis_text or charts:
                partial_text = "**Partial results: final synthesis did not complete.**"
                if completed_analysis_text:
                    partial_text += "\n\n" + completed_analysis_text
                if charts:
                    partial_text = _append_unreferenced_charts(partial_text, charts)

            try:
                trace_url = trace_url_from_id(trace_id) if langfuse_handler is not None else None
                async with tenant_scoped_session() as session:
                    session.add(
                        Message(
                            id=uuid.UUID(message_id),
                            conversation_id=conversation_id,
                            role="assistant",
                            content=partial_text or error.detail,
                            agent_id=routed_agent,
                            status="error",
                            error_category=error.code.value,
                            trace_url=trace_url,
                            citations=sources if partial_text else None,
                            chart_data=charts if charts else None,
                            analysis_results=analysis_results or None,
                            tool_calls_log=tool_calls_log if tool_calls_log else None,
                        )
                    )
                    await session.commit()
            except Exception:
                logger.exception("Failed to persist error message for conv=%s", conversation_id)

            if partial_text:
                yield {"event": "agent", "data": json.dumps({"agent": routed_agent})}
                yield {"event": "token", "data": json.dumps({"delta": partial_text})}
                if sources:
                    yield {"event": "sources", "data": json.dumps({"sources": sources})}
                if charts:
                    yield {"event": "chart", "data": json.dumps({"charts": charts})}
                yield {"event": "done", "data": json.dumps({"message_id": message_id, "title": None})}

            yield {
                "event": "error",
                "data": json.dumps(error.payload()),
            }
        finally:
            if turn_ctx is not None:
                turn_ctx.cancel.cancel()
            await flush_usage()
            if ctx_token is not None:
                reset_execution_context(ctx_token)
            if reserved_credit_eur is not None:
                release_tenant_id = get_current_tenant()
                if release_tenant_id:
                    await release_tenant_credit_reservation(release_tenant_id, reserved_credit_eur)

    return EventSourceResponse(event_generator())


@router.post("/chat/{conversation_id}/stream")
@limiter.limit(app_settings.rate_limit_chat)
async def chat_stream(
    request: Request,
    conversation_id: uuid.UUID,
    body: ChatRequest,
    user: CurrentUser,
    db: DbSession,
    runtime: RuntimeDep,
):
    """
    Stream a chat response for a conversation.
    
    Args:
        conversation_id: UUID of the conversation
        body: Chat request data
        user: Current authenticated user
        db: Database session
        runtime: Agent runtime instance
        
    Returns:
        SSE stream of chat response chunks
        
    Raises:
        HTTPException: If conversation not found or invalid agent
    """
    conversation = await get_owned_conversation(conversation_id, user.id, db)

    agent_registry, tenant_graph = await runtime.for_tenant()
    registry_keys = list(agent_registry.keys())
    default_agent = registry_keys[0] if registry_keys else ""
    agent = body.agent or default_agent
    if not agent or agent not in agent_registry:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown agent '{agent}'",
        )

    if (
        conversation.entry_agent is None
        and not body.force_agent
        and body.agent in agent_registry
    ):
        conversation.entry_agent = body.agent
        await db.commit()

    entry_agent = conversation.entry_agent or body.agent or default_agent
    if entry_agent not in agent_registry:
        entry_agent = body.agent or default_agent
    agent = entry_agent

    entry_spec = agent_registry.get(entry_agent)
    is_router_entry = entry_spec is not None and (entry_spec.is_router or entry_spec.is_orchestrator)
    if is_router_entry:
        logger.info("Router mode: entry=%s for conv=%s", entry_agent, conversation_id)
    else:
        logger.info("Direct mode: entry=%s for conv=%s", entry_agent, conversation_id)

    agent_row = await db.scalar(select(AgentSettings).where(AgentSettings.slug == agent))
    if not agent_allowed(agent_row, agent, user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You do not have access to agent '{agent}'",
        )

    # a temporary graph with draft overrides when admin enables draft mode
    graph = tenant_graph
    draft_registry = agent_registry
    if body.draft and user.role in (UserRole.ADMIN, UserRole.AI_ADMIN) and agent_row:
        from app.domains.agents.runtime.loader import build_graph_config
        registry, settings_map, workflows = await build_graph_config(db, slug=agent)
        graph = build_graph(checkpointer=None, agent_registry=registry, agent_settings=settings_map, workflows=workflows)
        draft_registry = registry

    if body.attachment_ids and agent_row and not agent_row.allow_uploads:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"File uploads are disabled for agent '{agent}'",
        )

    needs_title = conversation.title is None

    if body.attachment_ids:
        referenced = (
            await db.execute(
                select(ChatAttachment).where(
                    ChatAttachment.id.in_(body.attachment_ids),
                    ChatAttachment.conversation_id == conversation.id,
                    ChatAttachment.user_id == user.id,
                    ChatAttachment.tenant_id == conversation.tenant_id,
                    active_files(),
                ).options(defer(ChatAttachment.extracted_text))
            )
        ).scalars().all()
        if len(referenced) != len(set(body.attachment_ids)):
            raise HTTPException(status_code=404, detail="Attachment not found in this conversation")
        extracting = [a.filename for a in referenced if a.extraction_status == "extracting"]
        if extracting:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Still processing: {', '.join(extracting)}. "
                    "Send again once extraction finishes."
                ),
            )
        failed = [a.filename for a in referenced if a.extraction_status == "failed"]
        if failed:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Could not extract text from: {', '.join(failed)}. "
                    "Re-upload or send without it."
                ),
            )

    result = await db.execute(select(AgentSettings))
    user_allowed_slugs = [
        row.slug for row in result.scalars().all() if agent_visible(row, user)
    ]

    msg = Message(
        conversation_id=conversation.id,
        role="user",
        content=body.content,
    )
    db.add(msg)
    await db.execute(
        update(Conversation)
        .where(Conversation.id == conversation.id)
        .values(updated_at=func.now())
    )
    await db.commit()
    await db.refresh(msg)

    if body.attachment_ids:
        await db.execute(
            update(ChatAttachment)
            .where(ChatAttachment.id.in_(body.attachment_ids))
            .values(message_id=msg.id)
        )
        await db.commit()

    all_attachments = await conversation_files(db, conversation)
    all_sources: list[dict] = []
    llm_content = body.content
    pending_attachments = _spreadsheet_refs(all_attachments)
    pending_contract_review: dict | None = None
    if body.attachment_ids and agent_row is not None and agent_row.agent_type == "legal":
        # The dedicated legal pipeline still accepts a full contract, separately
        # from the user's request. Standard agents read bounded file sections.
        first = next((att for att in referenced if att.id in body.attachment_ids), None)
        if first:
            contract_text = await db.scalar(select(ChatAttachment.extracted_text).where(
                ChatAttachment.id == first.id, ChatAttachment.user_id == user.id,
                ChatAttachment.conversation_id == conversation.id,
                ChatAttachment.tenant_id == conversation.tenant_id, active_files(),
            ))
            pending_contract_review = {"filename": first.filename, "extracted_text": contract_text or ""}

    logger.warning(
        "Chat request payload conv=%s agent=%s mode=%s content_len=%d",
        conversation_id,
        agent,
        body.mode,
        len(llm_content),
    )

    # Release the request's read transaction before the long-lived SSE stream.
    project_turn = await build_project_context(db, conversation, body.content)
    await db.commit()

    if agent_row is not None and agent_row.agent_type == "coding":
        if request.headers.get("x-sovren-client") != "desktop":
            return _coding_runtime_setup_response(
                "Coding Agent is available only in Sovren Desktop. Open this conversation there to continue coding.")
        async with tenant_scoped_session() as runtime_db:
            workspace = await runtime_db.scalar(
                select(CodingWorkspace).where(CodingWorkspace.conversation_id == conversation_id)
            )
        if workspace is not None and workspace.status == "ready":
            return _coding_runtime_response(
                conversation_id=conversation_id, agent=agent,
                llm_content=llm_content, mode=body.mode, user=user, agent_row=agent_row,
                workspace=workspace, needs_title=needs_title, title_content=body.content,
                user_message_id=str(msg.id), model_override=body.model,
                reasoning_level=body.reasoning_level,
            )
        if workspace is None:
            return _coding_runtime_setup_response(
                "Start a coding workspace from the workspace panel before sending a coding request.")
        return _coding_runtime_setup_response(
            f"The coding workspace is {workspace.status}. Wait for it to become ready or retry setup.")

    return _make_stream_response(
        conversation_id=conversation_id,
        agent=agent,
        entry_agent=entry_agent,
        llm_content=llm_content,
        mode=body.mode,
        force_agent=body.force_agent,
        forced_agent_slug=body.agent,
        default_agent=default_agent,
        all_sources=all_sources,
        user_allowed_slugs=user_allowed_slugs,
        user_id=user.id,
        user_email=user.email,
        user_profile_context=format_user_profile(user),
        project_turn=project_turn,
        graph=graph,
        draft_registry=draft_registry,
        needs_title=needs_title,
        title_content=body.content,
        user_message_id=str(msg.id),
        pending_attachments=pending_attachments,
        pending_contract_review=pending_contract_review,
        file_attachments=all_attachments,
    )


@router.post("/chat/{conversation_id}/pending-question/answer")
@limiter.limit(app_settings.rate_limit_chat)
async def answer_pending_question(
    request: Request,
    conversation_id: uuid.UUID,
    body: PendingQuestionAnswerRequest,
    user: CurrentUser,
    db: DbSession,
    runtime: RuntimeDep,
):
    """
    Answer a paused workflow's ask_user question.

    Writes the answer onto the pending_question card in place (the question
    itself is never touched), resumes the workflow from exactly where it
    paused, and either streams the agent's reply (workflow fully finished)
    or persists the next pending question (workflow paused again) -- see
    docs/superpowers/specs/2026-08-10-ask-user-workflow-node-design.md.
    """
    from app.domains.agents.background import spawn_background
    from app.domains.agents.workflows.engine import (
        _create_pending_question_records,
        _persist_workflow_run_result,
        resume_workflow_run,
    )
    from app.domains.agents.runtime.loader import build_graph_config
    from app.core.tracing import new_langfuse_handler, reset_trace_handler, set_trace_handler
    from app.models import AgentWorkflow, WorkflowPausedRun

    conversation = await get_owned_conversation(conversation_id, user.id, db)

    paused = await db.scalar(
        select(WorkflowPausedRun).where(WorkflowPausedRun.conversation_id == conversation_id)
    )
    if paused is None:
        raise HTTPException(status_code=404, detail="No pending question for this conversation")

    message = await db.get(Message, paused.message_id)
    pending = message.pending_question
    agent_slug = message.agent_id
    if pending["answer_type"] == "options" and body.answer not in (pending["options"] or []):
        raise HTTPException(status_code=422, detail="Answer is not one of the offered options")

    workflow = await db.get(AgentWorkflow, paused.agent_workflow_id)
    if paused.workflow_version_id != workflow.published_version_id:
        raise HTTPException(
            status_code=409,
            detail="This question is no longer valid -- the workflow it belonged to has changed since it was asked.",
        )

    workflow_definition = workflow.definition
    workflow_slug = workflow.slug

    message.pending_question = {**pending, "answer": body.answer, "answered_at": datetime.now(UTC).isoformat()}
    await db.commit()

    registry, settings_map, _ = await build_graph_config(db)
    turn_ctx = await new_turn_context(
        db=db, tenant_id=user.tenant_id, channel="workflow",
        actor_id=user.id, user_id=user.id,
        conversation_id=conversation_id, message_id=paused.message_id,
        agent_slug=agent_slug, trace_id=paused.message_id.hex,
    )
    ctx_token = set_execution_context(turn_ctx)
    handler_token = set_trace_handler(new_langfuse_handler(trace_id=turn_ctx.trace_id))
    try:
        result = await resume_workflow_run(
            paused_run=paused, answer=body.answer, workflow_def=workflow_definition,
            registry=registry, settings_map=settings_map,
        )
    finally:
        turn_ctx.cancel.cancel()
        reset_trace_handler(handler_token)
        await flush_usage()
        reset_execution_context(ctx_token)

    await db.delete(paused)
    await db.commit()

    if result.status == "paused":
        wait_text, new_message_payload = await _create_pending_question_records(
            str(conversation_id), workflow_slug,
            {
                "workflow_slug": workflow_slug,
                "paused_at_node_id": result.paused_at_node_id,
                "pending_question": result.pending_question,
                "variables": result.variables,
                "skipped_node_ids": result.skipped_node_ids,
            },
            agent_slug=agent_slug,
        )

        async def _paused_again_generator():
            done_data: dict = {"status": "paused", "message": wait_text}
            if new_message_payload:
                done_data["new_pending_question"] = new_message_payload
            yield {"event": "done", "data": json.dumps(done_data)}

        return EventSourceResponse(_paused_again_generator())

    skipped_steps = [
        {"node_id": s["node_id"], "label": s["label"], "reason": s["reason"]}
        for s in result.step_trace if s["status"] != "ok"
    ]
    spawn_background(_persist_workflow_run_result(agent_slug, workflow_slug, skipped_steps))

    agent_registry, tenant_graph = await runtime.for_tenant()
    registry_keys = list(agent_registry.keys())
    default_agent = registry_keys[0] if registry_keys else ""
    agent = agent_slug or default_agent

    result_db = await db.execute(select(AgentSettings))
    user_allowed_slugs = [row.slug for row in result_db.scalars().all() if agent_visible(row, user)]

    qa_lines = []
    for node in workflow_definition.get("nodes", []):
        if node.get("type") != "ask_user":
            continue
        node_id = node.get("id")
        question = (node.get("ask_user_config") or {}).get("question")
        answer = (result.variables or {}).get(node_id, {}).get("output")
        if question and answer is not None:
            qa_lines.append(f"- {question} -> {answer}")
    qa_summary = "\n".join(qa_lines)

    llm_content = (
        f"[System note: the workflow you were running has finished. "
        f"Here is what was asked and answered along the way:\n{qa_summary}\n\n"
        f"Final result: {result.output}. Continue helping the user based on this.]"
    )

    project_turn = await build_project_context(db, conversation, body.answer)
    await db.commit()
    return _make_stream_response(
        conversation_id=conversation_id,
        agent=agent,
        entry_agent=agent,
        llm_content=llm_content,
        mode="auto",
        force_agent=False,
        forced_agent_slug=None,
        default_agent=default_agent,
        all_sources=[],
        user_allowed_slugs=user_allowed_slugs,
        user_id=user.id,
        user_email=user.email,
        user_profile_context=format_user_profile(user),
        project_turn=project_turn,
        graph=tenant_graph,
        draft_registry=agent_registry,
        needs_title=False,
        title_content="",
    )


@router.post("/chat/{conversation_id}/regenerate")
@limiter.limit(app_settings.rate_limit_actions)
async def regenerate_response(
    request: Request,
    conversation_id: uuid.UUID,
    body: RegenerateRequest,
    user: CurrentUser,
    db: DbSession,
    runtime: RuntimeDep,
):
    """
    Regenerate the last assistant response.

    Truncates all messages after the last user message, then re-runs the agent
    on that user message to produce a fresh assistant response.

    Args:
        conversation_id: UUID of the conversation
        body: Regenerate request data (mode)
        user: Current authenticated user
        db: Database session
        runtime: Agent runtime instance

    Returns:
        SSE stream of chat response chunks

    Raises:
        HTTPException: If conversation not found or no user message to regenerate from
    """
    conversation = await get_owned_conversation(conversation_id, user.id, db)

    msgs_result = await db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.asc())
    )
    all_messages = msgs_result.all()

    last_user_idx = None
    for i in range(len(all_messages) - 1, -1, -1):
        if all_messages[i].role == "user":
            last_user_idx = i
            break

    if last_user_idx is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No user message found to regenerate from",
        )

    last_user_msg = all_messages[last_user_idx]

    msgs_to_delete = all_messages[last_user_idx + 1:]
    for m in msgs_to_delete:
        await db.delete(m)
    await invalidate_history_summary(db, conversation.id)
    await db.commit()

    agent_registry, tenant_graph = await runtime.for_tenant()
    registry_keys = list(agent_registry.keys())
    default_agent = registry_keys[0] if registry_keys else ""

    answering_agent = None
    for m in msgs_to_delete:
        if m.role == "assistant" and m.agent_id:
            answering_agent = m.agent_id
            break

    prev_agent = None
    for i in range(last_user_idx - 1, -1, -1):
        if all_messages[i].role == "assistant" and all_messages[i].agent_id:
            prev_agent = all_messages[i].agent_id
            break

    entry_from_conv = conversation.entry_agent if conversation.entry_agent in agent_registry else None
    agent = entry_from_conv or answering_agent or prev_agent or default_agent
    if not agent or agent not in agent_registry:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown agent '{agent}'",
        )

    entry_agent = agent
    agent_row = await db.scalar(select(AgentSettings).where(AgentSettings.slug == agent))
    if not agent_allowed(agent_row, agent, user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You do not have access to agent '{agent}'",
        )

    result = await db.execute(select(AgentSettings))
    user_allowed_slugs = [
        row.slug for row in result.scalars().all() if agent_visible(row, user)
    ]

    needs_title = conversation.title is None

    history_messages = []
    for m in all_messages[:last_user_idx + 1]:
        if m.role == "user":
            history_messages.append(HumanMessage(content=m.content))
        elif m.role == "assistant" and m.status == "success":
            history_messages.append(AIMessage(content=m.content))

    all_attachments = await conversation_files(db, conversation)
    pending_attachments = _spreadsheet_refs(all_attachments)

    project_turn = await build_project_context(db, conversation, last_user_msg.content)
    await db.commit()
    return _make_stream_response(
        conversation_id=conversation_id,
        agent=agent,
        entry_agent=entry_agent,
        llm_content=last_user_msg.content,
        mode=body.mode,
        force_agent=False,
        forced_agent_slug=None,
        default_agent=default_agent,
        all_sources=[],
        user_allowed_slugs=user_allowed_slugs,
        user_id=user.id,
        user_email=user.email,
        user_profile_context=format_user_profile(user),
        project_turn=project_turn,
        graph=tenant_graph,
        draft_registry=agent_registry,
        needs_title=needs_title,
        title_content=last_user_msg.content,
        input_messages=history_messages,
        pending_attachments=pending_attachments,
        file_attachments=all_attachments,
    )


@router.post("/chat/{conversation_id}/messages/{message_id}/edit")
@limiter.limit(app_settings.rate_limit_actions)
async def edit_message(
    request: Request,
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    body: EditMessageRequest,
    user: CurrentUser,
    db: DbSession,
    runtime: RuntimeDep,
):
    """
    Edit a user message and resubmit.

    Updates the content of the specified user message, truncates all messages
    after it, then re-runs the agent to produce a fresh assistant response.

    Args:
        conversation_id: UUID of the conversation
        message_id: UUID of the user message to edit
        body: Edit request data (new content + mode)
        user: Current authenticated user
        db: Database session
        runtime: Agent runtime instance

    Returns:
        SSE stream of chat response chunks

    Raises:
        HTTPException: If conversation/message not found, or message is not a user message
    """
    conversation = await get_owned_conversation(conversation_id, user.id, db)

    target_msg = await db.get(Message, message_id)
    if target_msg is None or target_msg.conversation_id != conversation.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Message not found",
        )
    if target_msg.role != "user":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Can only edit user messages",
        )

    target_msg.content = body.content
    await db.flush()

    msgs_result = await db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.asc())
    )
    all_messages = msgs_result.all()

    target_idx = None
    for i, m in enumerate(all_messages):
        if m.id == message_id:
            target_idx = i
            break

    msgs_to_delete = all_messages[target_idx + 1:] if target_idx is not None else []
    for m in msgs_to_delete:
        await db.delete(m)
    await invalidate_history_summary(db, conversation.id)
    await db.commit()

    agent_registry, tenant_graph = await runtime.for_tenant()
    registry_keys = list(agent_registry.keys())
    default_agent = registry_keys[0] if registry_keys else ""

    answering_agent = None
    for m in msgs_to_delete:
        if m.role == "assistant" and m.agent_id:
            answering_agent = m.agent_id
            break

    prev_agent = None
    for i in range(target_idx - 1, -1, -1):
        if all_messages[i].role == "assistant" and all_messages[i].agent_id:
            prev_agent = all_messages[i].agent_id
            break

    entry_from_conv = conversation.entry_agent if conversation.entry_agent in agent_registry else None
    agent = entry_from_conv or answering_agent or prev_agent or default_agent
    if not agent or agent not in agent_registry:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown agent '{agent}'",
        )

    entry_agent = agent
    agent_row = await db.scalar(select(AgentSettings).where(AgentSettings.slug == agent))
    if not agent_allowed(agent_row, agent, user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You do not have access to agent '{agent}'",
        )

    result = await db.execute(select(AgentSettings))
    user_allowed_slugs = [
        row.slug for row in result.scalars().all() if agent_visible(row, user)
    ]

    needs_title = conversation.title is None

    history_messages = []
    for m in all_messages[:target_idx + 1]:
        if m.role == "user":
            history_messages.append(HumanMessage(content=m.content))
        elif m.role == "assistant" and m.status == "success":
            history_messages.append(AIMessage(content=m.content))

    all_attachments = await conversation_files(db, conversation)
    pending_attachments = _spreadsheet_refs(all_attachments)

    project_turn = await build_project_context(db, conversation, body.content)
    await db.commit()
    return _make_stream_response(
        conversation_id=conversation_id,
        agent=agent,
        entry_agent=entry_agent,
        llm_content=body.content,
        mode=body.mode,
        force_agent=False,
        forced_agent_slug=None,
        default_agent=default_agent,
        all_sources=[],
        user_allowed_slugs=user_allowed_slugs,
        user_id=user.id,
        user_email=user.email,
        user_profile_context=format_user_profile(user),
        project_turn=project_turn,
        graph=tenant_graph,
        draft_registry=agent_registry,
        needs_title=needs_title,
        title_content=body.content,
        input_messages=history_messages,
        pending_attachments=pending_attachments,
        file_attachments=all_attachments,
    )


@router.get(
    "/chat/{conversation_id}/messages/{message_id}/cost",
    response_model=MessageCostOut,
)
async def get_message_cost(
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
) -> MessageCostOut:
    """Return provider operations and billed credits for an owned assistant message."""
    conversation = await get_owned_conversation(conversation_id, user.id, db)
    message = await db.scalar(
        select(Message).where(
            Message.id == message_id,
            Message.conversation_id == conversation.id,
            Message.role == "assistant",
        )
    )
    if message is None:
        raise HTTPException(status_code=404, detail="Message not found")

    rows = (
        await db.scalars(
            select(TokenUsage)
            .where(
                TokenUsage.tenant_id == user.tenant_id,
                TokenUsage.conversation_id == conversation.id,
                TokenUsage.message_id == message.id,
            )
            .order_by(TokenUsage.created_at, TokenUsage.id)
        )
    ).all()

    local_model_ids: dict[str, uuid.UUID] = {}
    for row in rows:
        if row.model.startswith("local:"):
            try:
                local_model_ids[row.model] = uuid.UUID(row.model.removeprefix("local:"))
            except ValueError:
                continue
    local_labels: dict[str, str] = {}
    if local_model_ids:
        label_rows = await db.execute(
            select(LLMConnectionModel.id, LLMConnectionModel.label).where(
                LLMConnectionModel.tenant_id == conversation.tenant_id,
                LLMConnectionModel.id.in_(set(local_model_ids.values())),
            )
        )
        labels_by_id = {model_id: label for model_id, label in label_rows}
        local_labels = {
            model: labels_by_id[model_id]
            for model, model_id in local_model_ids.items()
            if model_id in labels_by_id
        }

    def display_model(model: str) -> str:
        if model.startswith("local:"):
            return local_labels.get(model, "Customer-hosted model")
        entry = get_entry(model)
        return entry.label if entry else model

    billed_eur = sum(row.billed_cost_eur or 0.0 for row in rows)
    from app.core.pricing import CREDIT_VALUE_EUR

    return MessageCostOut(
        message_id=message.id,
        conversation_id=conversation.id,
        has_usage_records=bool(rows),
        billed_cost_eur=round(billed_eur, 6),
        billed_credits=round(billed_eur / CREDIT_VALUE_EUR, 3),
        unpriced_operation_count=sum(row.cost_status == "unpriced" for row in rows),
        calls=[
            MessageCostCallOut(
                id=row.id,
                operation=row.operation,
                provider=row.provider,
                model=row.model,
                model_name=display_model(row.model),
                input_tokens=row.input_tokens,
                output_tokens=row.output_tokens,
                resource_units=row.resource_units,
                resource_unit=row.resource_unit,
                billing_class=row.billing_class,
                cost_status=row.cost_status,
                billed_cost_eur=row.billed_cost_eur,
                billed_credits=(
                    round(row.billed_cost_eur / CREDIT_VALUE_EUR, 3)
                    if row.billed_cost_eur is not None
                    else None
                ),
                created_at=row.created_at,
            )
            for row in rows
        ],
    )


@router.post("/chat/{conversation_id}/actions/jira-draft", response_model=JiraTicketDraft)
@limiter.limit(app_settings.rate_limit_actions)
async def generate_jira_ticket_draft(
    request: Request,
    conversation_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
):
    """
    Generate a Jira ticket draft from the conversation history.
    
    Args:
        conversation_id: UUID of the conversation
        user: Current authenticated user
        db: Database session
        
    Returns:
        JiraTicketDraft with draft data
    """
    conversation = await get_owned_conversation(conversation_id, user.id, db)

    from sqlalchemy import select as sa_select
    result = await db.scalars(
        sa_select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.asc())
    )
    messages = result.all()
    transcript_lines = []
    for m in messages:
        role = "User" if m.role == "user" else "Agent"
        transcript_lines.append(f"{role}: {m.content}")
    transcript = "\n\n".join(transcript_lines)

    from app.domains.agents.graph.content import as_text
    from app.domains.agents.runtime.llm import get_chat_model, resolve_internal_model

    model_id = await resolve_internal_model()
    turn_ctx = await new_turn_context(
        db=db,
        tenant_id=get_current_tenant(),
        channel="chat",
        actor_id=user.id,
        user_id=user.id,
        conversation_id=conversation.id,
        agent_slug=conversation.entry_agent or "chat",
    )
    ctx_token = set_execution_context(turn_ctx)
    reserved_credit_eur = None
    try:
        credit_check = await check_and_reserve_credit(
            get_current_tenant(), estimate_reservation_eur(model_id)
        )
        if credit_check.hard_blocked:
            raise HTTPException(status_code=402, detail=CREDIT_BLOCKED_MESSAGE)
        reserved_credit_eur = credit_check.reserved_eur
        llm = get_chat_model(model_id)
        prompt = f"""
            Based on the following conversation, generate a Jira ticket summary (title) and description.
            The summary should be a short, clear title (max 80 chars).
            The description should be a detailed but concise explanation of the issue or request, including any relevant context from the conversation.

            Conversation:
            {transcript}

            Return ONLY valid JSON with this exact shape:
            {{"summary": "...", "description": "..."}}
        """
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        record_usage_from_context(response, model_id, operation="jira_ticket_draft")
        text = as_text(response.content) if hasattr(response, "content") else str(response)
    finally:
        await flush_usage()
        reset_execution_context(ctx_token)
        if reserved_credit_eur is not None:
            await release_tenant_credit_reservation(get_current_tenant(), reserved_credit_eur)

    import re
    json_match = re.search(r'\{{.*?"summary".*?"description".*?\}}', text, re.DOTALL)
    if json_match:
        try:
            draft = json.loads(json_match.group())
        except json.JSONDecodeError:
            draft = {"summary": "Support request", "description": transcript[:2000]}
    else:
        draft = {"summary": "Support request", "description": transcript[:2000]}

    connector = await get_first_jira_connector()
    project_key = None
    if connector:
        project_key = (connector.config or {}).get("project_key")

    return JiraTicketDraft(
        summary=draft.get("summary", "Support request")[:255],
        description=draft.get("description", "")[:30000],
        project_key=project_key,
        issue_type="Task",
    )


@router.post("/chat/{conversation_id}/actions/jira-create", response_model=JiraTicketOut)
@limiter.limit(app_settings.rate_limit_actions)
async def create_jira_ticket(
    request: Request,
    conversation_id: uuid.UUID,
    body: JiraTicketCreateRequest,
    user: CurrentUser,
    db: DbSession,
):
    """
    Create a Jira issue from an approved draft.
    
    Args:
        conversation_id: UUID of the conversation
        body: Jira ticket creation request data
        user: Current authenticated user
        db: Database session
        
    Returns:
        JiraTicketOut with created ticket data
        
    Raises:
        HTTPException: If no Jira connector is configured
    """
    connector = await get_first_jira_connector()
    if connector is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No Jira connector configured",
        )

    service = await get_jira_service_from_connector(connector)

    pk = body.project_key
    if not pk:
        pk = (connector.config or {}).get("project_key")

    if not pk:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="project_key is required (not configured in connector)",
        )

    try:
        issue = await service.create_issue(
            summary=body.summary,
            description=body.description,
            project_key=pk,
            issue_type=body.issue_type,
            reporter_email=user.email,
        )
    except ValueError as exc:
        logger.warning("Jira create rejected: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Jira rejected the ticket fields. Check the project key and issue type.",
        )
    except Exception:
        logger.exception("Failed to create Jira ticket")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to create Jira ticket. Check connector credentials and project key.",
        )

    issue_key = issue.get("key", "unknown")
    issue_id = issue.get("id", "unknown")
    issue_url = f"{service.base_url}/browse/{issue_key}"

    db.add(
        Message(
            conversation_id=conversation_id,
            role="assistant",
            content=f"Created Jira ticket [{issue_key}]({issue_url}): {body.summary}",
            agent_id="system",
        )
    )
    await db.commit()

    return JiraTicketOut(
        id=issue_id,
        key=issue_key,
        url=issue_url,
        summary=body.summary,
    )


@router.post("/chat/export/docx")
@limiter.limit(app_settings.rate_limit_actions)
async def export_report_docx(request: Request, body: ReportExportRequest, user: CurrentUser) -> Response:
    """Convert a message's markdown into a downloadable Word document.

    Stateless by design: the caller sends the export-ready markdown directly
    (citations already relinked to real source URLs, References section
    already appended) rather than a message id, since the frontend already
    has all of that assembled for on-screen rendering -- this endpoint's only
    job is the markdown-to-docx conversion itself.
    """
    docx_bytes = markdown_to_docx(body.markdown, images=body.images)
    filename = _sanitize_filename(body.title) + ".docx"
    return Response(
        content=docx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
