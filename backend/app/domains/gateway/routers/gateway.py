"""Gateway endpoints: invoke a platform agent via API key, and an MCP
server that exposes the same agent as a tool for Claude Desktop / Cursor."""
import json
import logging
import re
import uuid

from fastapi import APIRouter, HTTPException, Request, status
from langchain_core.messages import HumanMessage
from sqlalchemy import func, select, update
from sse_starlette.sse import EventSourceResponse

from app.api.deps import ApiKeyDep, DbSession
from app.core.errors import AppError, ErrorCode, classify_exception
from app.domains.chat.services.credits import (
    BLOCKED_MESSAGE as CREDIT_BLOCKED_MESSAGE,
    check_and_reserve_credit,
    estimate_reservation_eur,
    release_tenant_credit_reservation,
)
from app.core.execution_context import (
    activate,
    flush_usage,
    new_turn_context,
    reset_execution_context,
    set_execution_context,
)
from app.core.tracing import reset_tracing_mode, set_tracing_mode
from app.domains.agents.graph.content import as_text
from app.domains.agents.graph.builder import clean_citations
from app.domains.agents.runtime.loader import get_runtime
from app.domains.gateway.schemas import AgentInfo, InvokeRequest, InvokeResponse, SourceOut
from app.domains.usage.services.audit import record_audit
from app.models import AgentSettings, Conversation, Message, User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/gateway", tags=["gateway"])


async def _validate_agent(api_key: ApiKeyDep, agent_slug: str, db: DbSession) -> AgentSettings:
    """Confirm the API key's agent exists, is published, and the key is
    scoped to it. Returns the agent row."""
    if api_key.agent_slug != agent_slug:
        raise AppError(
            ErrorCode.PERMISSION_DENIED,
            detail=f"This API key is scoped to agent '{api_key.agent_slug}', not '{agent_slug}'",
        )
    row = await db.scalar(select(AgentSettings).where(AgentSettings.slug == agent_slug))
    if row is None or not row.is_published:
        raise AppError(
            ErrorCode.AGENT_UNAVAILABLE,
            detail=f"Agent '{agent_slug}' not found or not published",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return row


@router.get("/agents", response_model=list[AgentInfo])
async def list_agents(api_key: ApiKeyDep, db: DbSession) -> list[AgentInfo]:
    """List the agent(s) this API key can invoke."""
    row = await db.scalar(select(AgentSettings).where(AgentSettings.slug == api_key.agent_slug))
    if row is None:
        return []
    return [AgentInfo(slug=row.slug, name=row.name, description=row.description)]


@router.post("/agents/{slug}/invoke", response_model=InvokeResponse)
async def invoke_agent(
    slug: str,
    body: InvokeRequest,
    api_key: ApiKeyDep,
    db: DbSession,
    request: Request,
) -> InvokeResponse:
    """Invoke an agent and return the full response (non-streaming)."""
    await _validate_agent(api_key, slug, db)
    if api_key.created_by is None:
        raise AppError(ErrorCode.PERMISSION_DENIED, detail="API key has no associated user")

    conversation = await _ensure_conversation(body.conversation_id, api_key, db)
    await _persist_user_message(conversation.id, body.message, db)
    message_id = uuid.uuid4()

    runtime = await get_runtime(request)
    agent_registry, tenant_graph = await runtime.for_tenant()
    if slug not in agent_registry:
        raise AppError(ErrorCode.AGENT_UNAVAILABLE)

    turn_ctx = await new_turn_context(
        db=db, tenant_id=api_key.tenant_id, channel="api",
        actor_type="api_key", actor_id=api_key.id,
        user_id=api_key.created_by, conversation_id=conversation.id,
        message_id=message_id, agent_slug=slug,
    )
    spec = agent_registry[slug]
    credit_check = await check_and_reserve_credit(
        api_key.tenant_id,
        estimate_reservation_eur(
            spec.default_model,
            web_search_calls=int("web_search" in (spec.tools or [])),
        ),
    )
    if credit_check.hard_blocked:
        raise AppError(ErrorCode.CREDIT_EXHAUSTED, detail=CREDIT_BLOCKED_MESSAGE)

    try:
        with activate(turn_ctx):
            try:
                content, sources = await _run_agent_collect(
                    graph=tenant_graph,
                    conversation_id=conversation.id,
                    agent_slug=slug,
                    message=body.message,
                    user_id=api_key.created_by,
                    message_id=message_id,
                )
            finally:
                await flush_usage()
    finally:
        if credit_check.reserved_eur is not None:
            await release_tenant_credit_reservation(api_key.tenant_id, credit_check.reserved_eur)
    response_content = content
    if sources:
        response_content = _strip_trailing_sources_block(content, True)
        response_content += _render_sources_markdown(sources, base_url=str(request.base_url))

    await _persist_assistant_message(conversation.id, message_id, slug, content, db, citations=sources)

    return InvokeResponse(
        conversation_id=conversation.id,
        message_id=message_id,
        content=response_content,
        agent=slug,
        sources=[_source_out(s) for s in sources],
    )


@router.post("/agents/{slug}/stream")
async def stream_agent(
    slug: str,
    body: InvokeRequest,
    api_key: ApiKeyDep,
    db: DbSession,
    request: Request,
):
    """Invoke an agent and stream the response via SSE."""
    await _validate_agent(api_key, slug, db)
    if api_key.created_by is None:
        raise AppError(ErrorCode.PERMISSION_DENIED, detail="API key has no associated user")

    conversation = await _ensure_conversation(body.conversation_id, api_key, db)
    await _persist_user_message(conversation.id, body.message, db)

    runtime = await get_runtime(request)
    agent_registry, tenant_graph = await runtime.for_tenant()
    if slug not in agent_registry:
        raise AppError(ErrorCode.AGENT_UNAVAILABLE)

    conversation_id = conversation.id
    message_id = str(uuid.uuid4())

    async def event_generator():
        content_parts: list[str] = []
        assistant_text = ""
        sources: list[dict] = []
        ctx_token = None
        tracing_token = None
        reserved_credit_eur = None
        try:
            turn_ctx = await new_turn_context(
                db=db, tenant_id=api_key.tenant_id, channel="api",
                actor_type="api_key", actor_id=api_key.id,
                user_id=api_key.created_by, conversation_id=conversation_id,
                message_id=message_id, agent_slug=slug,
            )
            ctx_token = set_execution_context(turn_ctx)
            tracing_token = set_tracing_mode(turn_ctx.tracing_mode)
            spec = agent_registry[slug]
            credit_check = await check_and_reserve_credit(
                api_key.tenant_id,
                estimate_reservation_eur(
                    spec.default_model,
                    web_search_calls=int("web_search" in (spec.tools or [])),
                ),
            )
            if credit_check.hard_blocked:
                raise AppError(ErrorCode.CREDIT_EXHAUSTED, detail=CREDIT_BLOCKED_MESSAGE)
            reserved_credit_eur = credit_check.reserved_eur
            config = {"configurable": {"thread_id": str(conversation_id)}}
            input_state = _build_input_state(
                conversation_id=conversation_id,
                agent_slug=slug,
                message=body.message,
                user_id=api_key.created_by,
                message_id=message_id,
            )

            async for event in tenant_graph.astream_events(input_state, config, version="v2"):
                kind = event.get("event")

                if kind == "on_chat_model_stream":
                    chunk = event.get("data", {}).get("chunk")
                    text = _extract_token(chunk)
                    if text:
                        content_parts.append(text)
                        yield {"event": "token", "data": json.dumps({"delta": text})}

                elif kind == "on_chain_end":
                    output = event.get("data", {}).get("output", {})
                    if isinstance(output, dict):
                        if output.get("sources"):
                            sources = output["sources"]
                            yield {"event": "sources", "data": json.dumps({"sources": sources})}
                        if output.get("response_text"):
                            assistant_text = clean_citations(as_text(output["response_text"]))
                        if not assistant_text:
                            for msg in reversed(output.get("messages", [])):
                                msg_type = getattr(msg, "type", None) if not isinstance(msg, dict) else msg.get("type")
                                if msg_type in ("ai", "assistant"):
                                    text = _chunk_text(msg)
                                    if text:
                                        assistant_text = clean_citations(text)
                                        break

            # Fall back to the final graph state if no text was captured
            # during streaming (some agents emit the response only there).
            final_values: dict = {}
            if not assistant_text or not sources:
                try:
                    final_state = await tenant_graph.aget_state(config)
                    final_values = final_state.values if final_state else {}
                except Exception:
                    final_values = {}
            if isinstance(final_values, dict):
                if not assistant_text:
                    state_text = final_values.get("response_text")
                    if state_text:
                        assistant_text = clean_citations(as_text(state_text))
                if not assistant_text:
                    final_messages = final_values.get("messages", [])
                    for m in reversed(final_messages):
                        msg_type = getattr(m, "type", None) if not isinstance(m, dict) else m.get("type")
                        if msg_type in ("ai", "assistant"):
                            text = _chunk_text(m)
                            if text:
                                assistant_text = clean_citations(text)
                                break
                if not sources and isinstance(final_values.get("sources"), list):
                    sources = final_values["sources"]

            # If we got streamed tokens but no final text, use the joined tokens.
            if not assistant_text and content_parts:
                assistant_text = clean_citations("".join(content_parts))

            await _persist_assistant_message(conversation_id, uuid.UUID(message_id), slug, assistant_text, db, citations=sources)

            yield {
                "event": "done",
                "data": json.dumps({
                    "conversation_id": str(conversation_id),
                    "message_id": message_id,
                    "agent": slug,
                    "sources": sources,
                }),
            }
        except Exception as exc:
            logger.exception("Gateway stream failed for agent=%s", slug)
            error = classify_exception(exc)
            try:
                await _persist_assistant_message(
                    conversation_id,
                    uuid.UUID(message_id),
                    slug,
                    error.detail,
                    db,
                    status="error",
                    error_code=error.code.value,
                )
            except Exception:
                logger.exception("Failed to persist gateway error for agent=%s", slug)
        finally:
            if ctx_token is not None:
                await flush_usage()
                if reserved_credit_eur is not None:
                    await release_tenant_credit_reservation(api_key.tenant_id, reserved_credit_eur)
                if tracing_token is not None:
                    reset_tracing_mode(tracing_token)
                reset_execution_context(ctx_token)
            yield {"event": "error", "data": json.dumps(error.payload())}

    return EventSourceResponse(event_generator())


async def _ensure_conversation(
    conversation_id: uuid.UUID | None, api_key: ApiKeyDep, db: DbSession
) -> Conversation:
    """Reuse only an API conversation owned by this API key's creator.

    Conversation IDs are deliberately opaque, but they must never become an
    authorization capability. The tenant-scoped DB session enforces the
    tenant boundary; these predicates enforce the owner and transport
    boundary inside that tenant.
    """
    if api_key.created_by is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    actor = await db.scalar(select(User).where(User.id == api_key.created_by))
    actor_email = actor.email if actor is not None else f"api-key:{api_key.id}"

    if conversation_id is not None:
        conv = await db.scalar(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.user_id == api_key.created_by,
                Conversation.channel == "api",
            )
        )
        if conv is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        await record_audit(
            db,
            actor_email=actor_email,
            actor_user_id=api_key.created_by,
            action="gateway.conversation.reuse",
            target_type="conversation",
            target_id=str(conv.id),
            api_key_id=str(api_key.id),
            agent_slug=api_key.agent_slug,
            channel="api",
        )
        await db.commit()
        return conv

    conv = Conversation(user_id=api_key.created_by, channel="api")
    db.add(conv)
    await db.flush()
    await record_audit(
        db,
        actor_email=actor_email,
        actor_user_id=api_key.created_by,
        action="gateway.conversation.create",
        target_type="conversation",
        target_id=str(conv.id),
        api_key_id=str(api_key.id),
        agent_slug=api_key.agent_slug,
        channel="api",
    )
    await db.commit()
    await db.refresh(conv)
    return conv


async def _persist_user_message(conversation_id: uuid.UUID, content: str, db: DbSession) -> None:
    db.add(Message(conversation_id=conversation_id, role="user", content=content))
    await db.execute(
        update(Conversation)
        .where(Conversation.id == conversation_id)
        .values(updated_at=func.now())
    )
    await db.commit()


async def _persist_assistant_message(
    conversation_id: uuid.UUID, message_id: uuid.UUID, agent_slug: str, content: str, db: DbSession,
    citations: list[dict] | None = None,
    status: str = "success",
    error_code: str | None = None,
) -> None:
    db.add(Message(
        id=message_id, conversation_id=conversation_id,
        role="assistant", content=content, agent_id=agent_slug,
        citations=citations or None,
        status=status,
        error_category=error_code,
    ))
    await db.commit()


def _build_input_state(
    *,
    conversation_id: uuid.UUID,
    agent_slug: str,
    message: str,
    user_id: uuid.UUID,
    message_id: str,
) -> dict:
    return {
        "messages": [HumanMessage(content=message)],
        "user_request": message,
        "file_manifest": [],
        "analysis_results": {},
        "new_analysis_results": {},
        "_file_tools_enabled": False,
        "_analysis_results_enabled": False,
        "_answer_validation_attempts": 0,
        "_answer_needs_repair": False,
        "_analysis_completion_attempts": 0,
        "_analysis_needs_completion": False,
        "_context_error": None,
        "project_context": "",
        "project_file_context": "",
        "current_agent": agent_slug,
        "orchestrator_agent": agent_slug,
        "forced_agent": agent_slug,
        "mode": "auto",
        "effective_mode": None,
        "_mode_resolution_logged": False,
        "step_count": 0,
        "reflection_done": False,
        "_needs_rethink": False,
        "_needs_revision": False,
        "_memory_revised": False,
        "sources": [],
        "user_allowed_slugs": [agent_slug],
        "user_id": str(user_id),
        "user_email": "",
        "conversation_id": str(conversation_id),
        "agent_message_id": message_id,
        "trace_id": message_id.replace("-", ""),
        "memory_disabled": True,
        "user_profile_context": "",
        "memory_context": "",
        "commitment_context": "",
        "recall_context": "",
        "memory_pipeline_enabled": False,
        "pending_attachments": None,
        "pending_contract_review": None,
        "pending_new_question": None,
        "pending_charts": None,
        "pending_workflow_runs": None,
    }


def _extract_token(chunk) -> str:
    """Pull text from a LangChain streaming chunk, handling both AIMessageChunk
    and raw string payloads."""
    if chunk is None:
        return ""
    if isinstance(chunk, str):
        return chunk
    return _chunk_text(chunk)


def _chunk_text(chunk) -> str:
    """Extract plain text from a message chunk (mirrors chat.py's helper)."""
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
        return "".join(
            part.get("text", "")
            for part in content
            if isinstance(part, dict) and part.get("type") == "text"
        )
    return ""


async def _run_agent_collect(
    *, graph, conversation_id: uuid.UUID, agent_slug: str, message: str, user_id: uuid.UUID,
    message_id: uuid.UUID | None = None,
) -> tuple[str, list[dict]]:
    """Run the agent graph and collect the response text plus cited sources.

    Mirrors the chat endpoint's collection strategy: capture response_text
    and AI messages from on_chain_end events during streaming, then fall
    back to the final graph state. Some agents never emit on_chat_model_stream
    tokens (e.g. deep-research subgraphs), so relying on tokens alone returns
    empty content.
    """
    message_id = str(message_id or uuid.uuid4())
    config = {"configurable": {"thread_id": str(conversation_id)}}
    input_state = _build_input_state(
        conversation_id=conversation_id,
        agent_slug=agent_slug,
        message=message,
        user_id=user_id,
        message_id=message_id,
    )

    assistant_text = ""
    sources: list[dict] = []
    async for event in graph.astream_events(input_state, config, version="v2"):
        if event.get("event") == "on_chain_end":
            output = event.get("data", {}).get("output", {})
            if isinstance(output, dict):
                if output.get("sources"):
                    sources = output["sources"]
                if output.get("response_text"):
                    assistant_text = clean_citations(as_text(output["response_text"]))
                if not assistant_text:
                    for msg in reversed(output.get("messages", [])):
                        msg_type = getattr(msg, "type", None) if not isinstance(msg, dict) else msg.get("type")
                        if msg_type in ("ai", "assistant"):
                            text = _chunk_text(msg)
                            if text:
                                assistant_text = clean_citations(text)
                                break

    final_values: dict = {}
    if not assistant_text or not sources:
        try:
            final_state = await graph.aget_state(config)
            final_values = final_state.values if final_state else {}
        except Exception:
            final_values = {}
    if not isinstance(final_values, dict):
        final_values = {}

    if not assistant_text:
        state_text = final_values.get("response_text")
        if state_text:
            assistant_text = clean_citations(as_text(state_text))
    if not assistant_text:
        final_messages = final_values.get("messages", [])
        for m in reversed(final_messages):
            msg_type = getattr(m, "type", None) if not isinstance(m, dict) else m.get("type")
            if msg_type in ("ai", "assistant"):
                text = _chunk_text(m)
                if text:
                    assistant_text = clean_citations(text)
                    break

    if not sources:
        state_sources = final_values.get("sources")
        if isinstance(state_sources, list):
            sources = state_sources

    return assistant_text, sources


def _strip_trailing_sources_block(content: str, has_sources: bool) -> str:
    """Remove the agent's own trailing "Sources" footer when we have structured
    sources to show instead -- otherwise API consumers see the citation list
    twice (once unlinked, once linked). Mirrors the frontend's
    stripTrailingSourcesBlock."""
    if not has_sources:
        return content
    lines = content.split("\n")
    i = len(lines) - 1
    while i >= 0 and not lines[i].strip():
        i -= 1
    citation_lines = 0
    while i >= 0 and re.match(r"^\[\d+\]", lines[i].strip()):
        citation_lines += 1
        i -= 1
    if citation_lines == 0:
        return content
    while i >= 0 and not lines[i].strip():
        i -= 1
    if i >= 0 and re.match(r"^(#{1,6}\s*)?(\*\*)?sources:?(\*\*)?$", lines[i].strip(), re.IGNORECASE):
        return "\n".join(lines[:i]).rstrip()
    return content


def _render_sources_markdown(sources: list[dict], base_url: str = "") -> str:
    """Append a Sources section with clickable markdown links. The agent's own
    citation footer references [n] but has no URL, so API clients that only
    render `content` would otherwise get no way through to the document.
    download_url (platform-resolved, presigned) is preferred over the raw
    source_url since S3 objects don't render directly."""
    base = base_url.rstrip("/")
    lines = []
    for s in sources:
        rank = s.get("rank") or len(lines) + 1
        title = s.get("title") or "Source"
        url = s.get("download_url") or s.get("url")
        if url and url.startswith("/") and base:
            url = base + url
        lines.append(f"{rank}. [{title}]({url})" if url else f"{rank}. {title}")
    return "\n\n**Sources:**\n" + "\n".join(lines)


def _source_out(s: dict) -> SourceOut:
    return SourceOut(
        rank=s.get("rank") or 0,
        title=s.get("title") or "Source",
        url=s.get("url"),
        id=str(s.get("id")) if s.get("id") is not None else None,
        download_url=s.get("download_url"),
    )
