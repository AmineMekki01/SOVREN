"""WebSocket chat endpoint for deep research agents.

Supports bidirectional communication for:
- Streaming progress events (planning, searching, compressing, writing report)
- Interactive clarification (agent asks question, user responds, research resumes)
"""

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import func, select, update

from app.domains.agents.specialties.deep_research import DeepResearchConfig, run_deep_research
from app.domains.agents.runtime.loader import AgentRuntime, build_graph_config
from app.domains.agents.services.live_access import require_live_access
from app.domains.chat.services.file_context import conversation_files, file_manifest
from app.domains.agents.services.visibility import agent_visible
from app.domains.chat.services.projects import build_project_context
from app.domains.chat.services.titles import ensure_conversation_title, start_title_generation
from app.core.config import settings
from app.core.errors import ErrorCode, PublicError, classify_exception, public_error
from app.core.execution_context import (
    flush_usage,
    new_turn_context,
    reset_execution_context,
    set_execution_context,
)
from app.core.log_safety import redact_url
from app.core.pricing import TOOL_COST_USD, estimate_message_cost_usd, usd_cost_to_billed_eur
from app.core.rate_limit import check_rate_limit
from app.core.redis_state import pop_exchange_code
from app.core.tenant_context import get_current_tenant
from app.core.tracing import (
    new_langfuse_handler,
    reset_tracing_mode,
    set_tracing_mode,
    trace_url_from_id,
)
from app.db.session import async_session_factory, tenant_scoped_session
from app.domains.chat.services.credits import (
    BLOCKED_MESSAGE as CREDIT_BLOCKED_MESSAGE,
    check_and_reserve_credit,
    release_tenant_credit_reservation,
)
from app.models import AgentSettings, Conversation, Message
from app.models.user import User

async def _bind_research_access(db, user, agent_slug, conversation, dr_config, project_turn):
    _, configs, _ = await build_graph_config(db)
    cfg = configs[agent_slug]
    files = list(await conversation_files(db, conversation)) + project_turn.attachments
    scope = {
        "user_id": str(user.id), "conversation_id": str(conversation.id),
        "_project_scope": project_turn.project_id,
        "file_manifest": file_manifest(files) if cfg.get("allow_uploads", True) else [],
    }
    dr_config.connected_sources = list(cfg.get("connected_sources") or [])
    dr_config.retrieval_top_k = cfg.get("retrieval_top_k", 5)
    dr_config.file_scope = scope if cfg.get("allow_uploads", True) else {}
    dr_config.access_guard = lambda: require_live_access(scope, agent_slug, cfg)


logger = logging.getLogger(__name__)

router = APIRouter(tags=["chat-ws"])

_MAX_MESSAGE_LENGTH = 8_000


@dataclass(frozen=True, slots=True)
class PendingClarification:
    """The only authority allowed to resume a paused research run.

    This exists only for the authenticated WebSocket connection that created
    it. Durable, reconnect-safe research runs are intentionally deferred to
    the later durable-runs task.
    """

    agent_slug: str
    original_message: str


async def _send_error(
    websocket: WebSocket,
    code: ErrorCode,
    *,
    detail: str | None = None,
    retryable: bool | None = None,
) -> None:
    error = public_error(code, detail=detail, retryable=retryable)
    await websocket.send_text(json.dumps({"type": "error", **error.payload()}))


def _event_error(event: dict) -> PublicError:
    """Accept only a known code before trusting an internal event's safe text."""
    try:
        code = ErrorCode(event["code"])
    except (KeyError, TypeError, ValueError):
        return public_error(ErrorCode.INTERNAL_ERROR)
    return public_error(
        code,
        detail=event.get("detail"),
        retryable=event.get("retryable"),
    )


def _estimate_deep_research_cost_usd(dr_config: DeepResearchConfig) -> float:
    """Conservative admission reservation for one bounded research run.

    Deep research has a bounded shape: one clarification, a brief, at most
    ``max_researcher_iterations + 1`` supervisor turns, at most the configured
    number of research units, a capped number of search turns per unit, one
    compression per unit, and a final report.  Reserve this whole envelope
    before the run, not one representative LLM call.  The reservation is
    released when the run ends; actual usage is still metered from responses.
    """
    iterations = dr_config.max_researcher_iterations
    concurrent_units = dr_config.max_concurrent_research_units
    max_search_turns = dr_config.max_react_tool_calls
    research_units = iterations * concurrent_units

    # Every call is priced at the Deep estimate. This intentionally
    # over-reserves because prompts and tool output can make research turns
    # materially larger than an ordinary chat request.
    clarification = estimate_message_cost_usd(dr_config.clarification_model, "deep")
    brief_and_supervision = estimate_message_cost_usd(
        dr_config.research_model, "deep"
    ) * (1 + iterations + 1)
    researcher_turns = estimate_message_cost_usd(
        dr_config.research_model, "deep"
    ) * research_units * max_search_turns
    compression = estimate_message_cost_usd(
        dr_config.compression_model, "deep"
    ) * research_units
    report = estimate_message_cost_usd(dr_config.final_report_model, "deep")
    web_search = (
        TOOL_COST_USD["web_search"] * research_units * max_search_turns
        if "web_search" in dr_config.search_tools
        else 0.0
    )
    return clarification + brief_and_supervision + researcher_turns + compression + report + web_search


async def _authenticate_ws(websocket: WebSocket) -> tuple[User, uuid.UUID | None] | None:
    """Authenticate a WebSocket connection via a one-time ticket query param.

    Returns (user, tenant_id) so the caller can set tenant context for the
    connection's lifetime -- WebSocket scope is never seen by TenantMiddleware
    (it only handles ASGI scope type "http"), so nothing else establishes it.

    Browsers can't attach an Authorization header to a WebSocket handshake,
    so the connect URL has to carry *something* -- but a long-lived bearer
    token sitting in a URL is exactly what proxy/CDN access logs capture.
    The client fetches a short-lived, single-use ticket via POST
    /auth/ws-ticket first (identity/routers/auth.py's create_ws_ticket) and
    connects with that instead; it's redeemed here for the real token it
    was minted from, and can never be reused after.
    """
    ticket = websocket.query_params.get("ticket")
    if not ticket:
        return None
    token = await pop_exchange_code(ticket)
    if not token:
        return None
    try:
        from app.core.security import decode_access_token, token_was_revoked
        payload = decode_access_token(token)
        user_id = uuid.UUID(payload["sub"])
        tenant_id = uuid.UUID(payload["tenant_id"]) if payload.get("tenant_id") else None
    except Exception:
        return None

    async with async_session_factory() as session:
        user = await session.scalar(
            select(User).where(User.id == user_id, User.tenant_id == tenant_id)
        )
        if user is None or not user.is_active:
            return None
        if token_was_revoked(payload.get("iat"), user.tokens_revoked_at):
            return None
        return user, tenant_id


@router.websocket("/ws/chat/{conversation_id}")
async def chat_ws(websocket: WebSocket, conversation_id: uuid.UUID):
    """WebSocket endpoint for deep research chat.

    Protocol:
        Client → Server:
            {"type": "message", "content": "...", "agent": "deep_research", "mode": "auto"}
            {"type": "clarification_response", "content": "user's answer"}

        Server → Client:
            {"type": "step", "step": "clarifying|planning|searching|compressing|writing_report", "detail": "..."}
            {"type": "clarification", "question": "..."}
            {"type": "token", "delta": "final report text"}
            {"type": "sources", "sources": [...]}
            {"type": "done", "message_id": "...", "has_trace": true}
            {"type": "error", "detail": "...", "code": "...", "retryable": false}
    """
    auth = await _authenticate_ws(websocket)
    if auth is None:
        await websocket.close(code=4001, reason=ErrorCode.AUTHENTICATION_REQUIRED.value)
        return
    user, tenant_id = auth

    if not check_rate_limit(f"user:{user.id}", settings.rate_limit_actions):
        await websocket.close(code=4008, reason=ErrorCode.INVALID_REQUEST.value)
        return

    await websocket.accept()

    # Set once for the whole connection, not per-message: this is the
    # WebSocket equivalent of what TenantMiddleware does per HTTP request. RLS
    # and the tenant_id auto-stamp both read this contextvar, so without it
    # every DB write on this connection is unscoped.
    from app.core.tenant_context import reset_current_tenant, set_current_tenant

    tenant_token = set_current_tenant(tenant_id) if tenant_id is not None else None
    pending_clarification: PendingClarification | None = None
    # {"task": Task, "ctx_slot": dict} — the slot lets the loop reach the
    # running turn's cancel token before the handler has finished setting up.
    active_turn: dict | None = None

    async def _run_turn(coro):
        """Run one turn in a task so the receive loop stays live for cancel.
        Errors are sent on the wire here because a task exception never
        reaches the loop's own except block."""
        try:
            return await coro
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.exception("WebSocket turn failed for conv=%s", conversation_id)
            try:
                error = classify_exception(e)
                await websocket.send_text(json.dumps({"type": "error", **error.payload()}))
            except Exception:
                pass
            return None

    def _store_pending(task: asyncio.Task) -> None:
        nonlocal pending_clarification
        if not task.cancelled() and task.exception() is None:
            pending_clarification = task.result()

    try:
        while True:
            try:
                raw = await websocket.receive_text()
                data = json.loads(raw)
            except json.JSONDecodeError:
                await _send_error(websocket, ErrorCode.INVALID_REQUEST, detail="Invalid JSON message")
                continue

            if not isinstance(data, dict) or not isinstance(data.get("type"), str):
                await _send_error(websocket, ErrorCode.INVALID_REQUEST, detail="Invalid message shape")
                continue

            msg_type = data["type"]

            if msg_type == "message":
                if pending_clarification is not None:
                    await _send_error(
                        websocket,
                        ErrorCode.INVALID_REQUEST,
                        detail="A clarification response is required before starting another request",
                    )
                    continue
                if active_turn is not None and not active_turn["task"].done():
                    await _send_error(
                        websocket,
                        ErrorCode.INVALID_REQUEST,
                        detail="A request is already running on this connection",
                    )
                    continue
                ctx_slot: dict = {}
                task = asyncio.create_task(_run_turn(
                    _handle_message(websocket, data, user, conversation_id, ctx_slot)
                ))
                task.add_done_callback(_store_pending)
                active_turn = {"task": task, "ctx_slot": ctx_slot}
            elif msg_type == "clarification_response":
                if pending_clarification is None:
                    await _send_error(
                        websocket,
                        ErrorCode.INVALID_REQUEST,
                        detail="No clarification response is pending",
                    )
                    continue
                if active_turn is not None and not active_turn["task"].done():
                    await _send_error(
                        websocket,
                        ErrorCode.INVALID_REQUEST,
                        detail="A request is already running on this connection",
                    )
                    continue
                # Consume before execution: a clarification can never be
                # replayed, even when its continuation fails.
                pending = pending_clarification
                pending_clarification = None
                ctx_slot = {}
                task = asyncio.create_task(_run_turn(
                    _handle_clarification_response(
                        websocket, data, user, conversation_id, pending, ctx_slot
                    )
                ))
                task.add_done_callback(_store_pending)
                active_turn = {"task": task, "ctx_slot": ctx_slot}
            elif msg_type == "cancel":
                if active_turn is not None and not active_turn["task"].done():
                    ctx = active_turn["ctx_slot"].get("ctx")
                    if ctx is not None:
                        ctx.cancel.cancel()
                    active_turn["task"].cancel()
                else:
                    pending_clarification = None
                    await websocket.send_text(json.dumps({"type": "done", "cancelled": True}))
            else:
                await _send_error(
                    websocket,
                    ErrorCode.INVALID_REQUEST,
                    detail=f"Unknown message type: {msg_type}",
                )
    except WebSocketDisconnect:
        logger.info("WebSocket disconnected for conv=%s", conversation_id)
    except Exception as e:
        logger.exception("WebSocket error for conv=%s", conversation_id)
        try:
            error = classify_exception(e)
            await websocket.send_text(json.dumps({"type": "error", **error.payload()}))
        except Exception:
            pass
    finally:
        if active_turn is not None and not active_turn["task"].done():
            ctx = active_turn["ctx_slot"].get("ctx")
            if ctx is not None:
                ctx.cancel.cancel()
            active_turn["task"].cancel()
        if tenant_token is not None:
            reset_current_tenant(tenant_token)


async def _handle_message(
    websocket: WebSocket,
    data: dict,
    user: User,
    conversation_id: uuid.UUID,
    ctx_slot: dict | None = None,
) -> PendingClarification | None:
    """Handle a new user message - start deep research."""
    content = data.get("content")
    agent_slug = data.get("agent")

    if not isinstance(content, str) or not content.strip() or not isinstance(agent_slug, str) or not agent_slug:
        await _send_error(
            websocket,
            ErrorCode.INVALID_REQUEST,
            detail="Missing 'content' or 'agent' field",
        )
        return None
    if len(content) > _MAX_MESSAGE_LENGTH:
        await _send_error(
            websocket,
            ErrorCode.INVALID_REQUEST,
            detail=f"Message content must not exceed {_MAX_MESSAGE_LENGTH} characters",
        )
        return None

    if not check_rate_limit(f"user:{user.id}", settings.rate_limit_chat):
        await _send_error(
            websocket,
            ErrorCode.INVALID_REQUEST,
            detail="Rate limit exceeded. Please slow down.",
            retryable=True,
        )
        return None

    async with tenant_scoped_session() as db:
        # Verify conversation ownership
        conv = await db.scalar(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.user_id == user.id,
            )
        )
        if conv is None:
            await _send_error(
                websocket, ErrorCode.INVALID_REQUEST, detail="Conversation not found"
            )
            return None

        agent_row = await db.scalar(
            select(AgentSettings).where(AgentSettings.slug == agent_slug)
        )
        if agent_row is None:
            await _send_error(
                websocket,
                ErrorCode.AGENT_UNAVAILABLE,
                detail=f"Agent '{agent_slug}' not found",
                retryable=False,
            )
            return None

        if not agent_visible(agent_row, user):
            await _send_error(
                websocket,
                ErrorCode.PERMISSION_DENIED,
                detail=f"You do not have access to agent '{agent_slug}'",
            )
            return None

        if agent_row.agent_type != "deep_research":
            await _send_error(
                websocket,
                ErrorCode.INVALID_REQUEST,
                detail="WebSocket chat is only for deep research agents. Use the SSE endpoint for standard agents.",
            )
            return None

        research_config_dict = dict(agent_row.research_config or {})

        if agent_row.connected_sources and not research_config_dict.get("connected_sources"):
            research_config_dict["connected_sources"] = agent_row.connected_sources
        if research_config_dict.get("connected_sources") and "retrieve" not in research_config_dict.get("search_tools", []):
            research_config_dict.setdefault("search_tools", ["web_search"])
            research_config_dict["search_tools"].append("retrieve")
        dr_config = DeepResearchConfig.from_dict(research_config_dict)

        tenant_id = get_current_tenant()
        estimate_eur = usd_cost_to_billed_eur(
            _estimate_deep_research_cost_usd(dr_config), settings.usd_to_eur_rate,
        )
        credit_check = await check_and_reserve_credit(tenant_id, estimate_eur)
        if credit_check.hard_blocked:
            db.add(Message(
                conversation_id=conversation_id,
                role="assistant",
                content=CREDIT_BLOCKED_MESSAGE,
                agent_id=agent_slug,
                agent_type="deep_research",
                status="blocked",
                error_category=ErrorCode.CREDIT_EXHAUSTED.value,
            ))
            await db.commit()
            await _send_error(
                websocket, ErrorCode.CREDIT_EXHAUSTED, detail=CREDIT_BLOCKED_MESSAGE
            )
            return None
        reserved_credit_eur = credit_check.reserved_eur
        ctx_token = None
        tracing_token = None

        try:
            # Persist only after authorization and credit checks pass.
            msg = Message(
                conversation_id=conversation_id,
                role="user",
                content=content,
            )
            db.add(msg)
            await db.execute(
                update(Conversation)
                .where(Conversation.id == conversation_id)
                .values(updated_at=func.now())
            )
            await db.commit()

            from app.main import app
            runtime: AgentRuntime | None = getattr(app.state, "runtime", None)
            checkpointer = runtime.checkpointer if runtime else None

            thread_id = f"{conversation_id}:{agent_slug}:research"

            message_id = str(uuid.uuid4())
            trace_id = message_id.replace("-", "")

            turn_ctx = await new_turn_context(
                db=db, tenant_id=tenant_id, channel="chat",
                actor_id=user.id, user_id=user.id,
                conversation_id=conversation_id, message_id=message_id,
                agent_slug=agent_slug, trace_id=trace_id,
            )
            ctx_token = set_execution_context(turn_ctx)
            tracing_token = set_tracing_mode(turn_ctx.tracing_mode)
            if ctx_slot is not None:
                ctx_slot["ctx"] = turn_ctx

            langfuse_handler = new_langfuse_handler(trace_id=trace_id)
            trace_url = trace_url_from_id(trace_id) if langfuse_handler is not None else None

            report_text = ""
            collected_sources: list[dict] = []
            progress_history: list[dict] = []
            clarification_needed = False

            # Runtime settings reads must not hold a connection during research.
            project_turn = await build_project_context(db, conv, content)
            await _bind_research_access(db, user, agent_slug, conv, dr_config, project_turn)
            await db.commit()
            async for event in run_deep_research(
                user_message=content,
                config=dr_config,
                thread_id=thread_id,
                checkpointer=checkpointer,
                langfuse_handler=langfuse_handler,
                project_context=project_turn.context + (project_turn.file_context if agent_row.allow_uploads else ""),
            ):
                evt_type = event.get("type")

                if evt_type == "clarification":
                    clarification_needed = True

                    question = event.get("question", "")
                    ai_msg = Message(
                        id=uuid.UUID(message_id),
                        conversation_id=conversation_id,
                        role="assistant",
                        content=question,
                        tool_calls_log=progress_history or None,
                        agent_id=agent_slug,
                        agent_type="deep_research",
                        trace_url=trace_url,
                    )
                    db.add(ai_msg)
                    await db.commit()
                    await db.refresh(ai_msg)

                    await websocket.send_text(json.dumps({
                        "type": "clarification",
                        "question": question,
                        "message_id": str(ai_msg.id),
                    }))
                    break

                elif evt_type == "progress":
                    progress_history.append({"activity": {"step": event.get("step", ""), "detail": event.get("detail", "")}})
                    await websocket.send_text(json.dumps({
                        "type": "step",
                        "step": event.get("step", ""),
                        "detail": event.get("detail", ""),
                    }))

                elif evt_type == "sources":
                    collected_sources = event.get("sources", [])
                    logger.info(
                        "Sources event (_handle_message): %d sources, ids=%s",
                        len(collected_sources),
                        [redact_url(str(s.get("id") or "")) for s in collected_sources[:8]],
                    )
                    await websocket.send_text(json.dumps({
                        "type": "sources",
                        "sources": collected_sources,
                    }))

                elif evt_type == "report_token":
                    await websocket.send_text(json.dumps({
                        "type": "token",
                        "delta": event.get("delta", ""),
                    }))

                elif evt_type == "report":
                    report_text = event.get("content", "")

                elif evt_type == "error":
                    error = _event_error(event)
                    db.add(Message(
                        id=uuid.UUID(message_id),
                        conversation_id=conversation_id,
                        role="assistant",
                        content=error.detail,
                        agent_id=agent_slug,
                        agent_type="deep_research",
                        status="error",
                        error_category=error.code.value,
                        trace_url=trace_url,
                    ))
                    await db.commit()
                    await websocket.send_text(json.dumps({
                        "type": "error",
                        **error.payload(),
                    }))
                    return

            if clarification_needed:
                return PendingClarification(
                    agent_slug=agent_slug,
                    original_message=content,
                )

            if report_text:
                ai_msg = Message(
                    id=uuid.UUID(message_id),
                    conversation_id=conversation_id,
                    role="assistant",
                    content=report_text,
                    agent_id=agent_slug,
                    agent_type="deep_research",
                    trace_url=trace_url,
                    citations=collected_sources if collected_sources else None,
                    tool_calls_log=progress_history or None,
                )
                db.add(ai_msg)
                await db.commit()
                await db.refresh(ai_msg)

                title = None
                if conv.title is None:
                    title = await ensure_conversation_title(db, conversation_id, content)
                    await db.commit()
                    start_title_generation(conversation_id, content)

            await websocket.send_text(json.dumps({
                "type": "done",
                "message_id": str(ai_msg.id) if report_text else str(uuid.uuid4()),
                "title": title,
                "has_trace": ai_msg.has_trace if report_text else False,
            }))
        except asyncio.CancelledError:
            await websocket.send_text(json.dumps({"type": "done", "cancelled": True}))
            return None
        finally:
            if ctx_token is not None:
                await flush_usage()
                if tracing_token is not None:
                    reset_tracing_mode(tracing_token)
                reset_execution_context(ctx_token)
            if reserved_credit_eur is not None:
                await release_tenant_credit_reservation(tenant_id, reserved_credit_eur)
    return None


async def _handle_clarification_response(
    websocket: WebSocket,
    data: dict,
    user: User,
    conversation_id: uuid.UUID,
    pending: PendingClarification,
    ctx_slot: dict | None = None,
):
    """Handle user's clarification response - resume deep research."""
    answer = data.get("content")
    agent_slug = pending.agent_slug

    if not isinstance(answer, str) or not answer.strip():
        await _send_error(
            websocket,
            ErrorCode.INVALID_REQUEST,
            detail="Missing 'content' in clarification response",
        )
        return
    if len(answer) > _MAX_MESSAGE_LENGTH:
        await _send_error(
            websocket,
            ErrorCode.INVALID_REQUEST,
            detail=f"Message content must not exceed {_MAX_MESSAGE_LENGTH} characters",
        )
        return

    async with tenant_scoped_session() as db:
        conv = await db.scalar(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.user_id == user.id,
            )
        )
        if conv is None:
            await _send_error(
                websocket, ErrorCode.INVALID_REQUEST, detail="Conversation not found"
            )
            return

        agent_row = await db.scalar(
            select(AgentSettings).where(AgentSettings.slug == agent_slug)
        )
        if agent_row is None:
            await _send_error(
                websocket,
                ErrorCode.AGENT_UNAVAILABLE,
                detail=f"Agent '{agent_slug}' not found",
                retryable=False,
            )
            return

        if not agent_visible(agent_row, user):
            await _send_error(
                websocket,
                ErrorCode.PERMISSION_DENIED,
                detail="You do not have access to this agent",
            )
            return
        if agent_row.agent_type != "deep_research":
            await _send_error(
                websocket,
                ErrorCode.INVALID_REQUEST,
                detail="The pending agent is not a deep research agent",
            )
            return

        research_config_dict = dict(agent_row.research_config or {})
        if agent_row.connected_sources and not research_config_dict.get("connected_sources"):
            research_config_dict["connected_sources"] = agent_row.connected_sources
        if research_config_dict.get("connected_sources") and "retrieve" not in research_config_dict.get("search_tools", []):
            research_config_dict.setdefault("search_tools", ["web_search"])
            research_config_dict["search_tools"].append("retrieve")
        dr_config = DeepResearchConfig.from_dict(research_config_dict)

        tenant_id = get_current_tenant()
        estimate_eur = usd_cost_to_billed_eur(
            _estimate_deep_research_cost_usd(dr_config), settings.usd_to_eur_rate,
        )
        credit_check = await check_and_reserve_credit(tenant_id, estimate_eur)
        if credit_check.hard_blocked:
            db.add(Message(
                conversation_id=conversation_id,
                role="assistant",
                content=CREDIT_BLOCKED_MESSAGE,
                agent_id=agent_slug,
                agent_type="deep_research",
                status="blocked",
                error_category=ErrorCode.CREDIT_EXHAUSTED.value,
            ))
            await db.commit()
            await _send_error(
                websocket, ErrorCode.CREDIT_EXHAUSTED, detail=CREDIT_BLOCKED_MESSAGE
            )
            return
        reserved_credit_eur = credit_check.reserved_eur
        ctx_token = None
        tracing_token = None

        try:
            # Persist only after authorization and credit checks pass.
            db.add(Message(
                conversation_id=conversation_id,
                role="user",
                content=answer,
            ))
            await db.execute(
                update(Conversation)
                .where(Conversation.id == conversation_id)
                .values(updated_at=func.now())
            )
            await db.commit()

            from app.main import app
            runtime: AgentRuntime | None = getattr(app.state, "runtime", None)
            checkpointer = runtime.checkpointer if runtime else None

            thread_id = f"{conversation_id}:{agent_slug}:research"

            message_id = str(uuid.uuid4())
            trace_id = message_id.replace("-", "")

            turn_ctx = await new_turn_context(
                db=db, tenant_id=tenant_id, channel="chat",
                actor_id=user.id, user_id=user.id,
                conversation_id=conversation_id, message_id=message_id,
                agent_slug=agent_slug, trace_id=trace_id,
            )
            ctx_token = set_execution_context(turn_ctx)
            tracing_token = set_tracing_mode(turn_ctx.tracing_mode)
            if ctx_slot is not None:
                ctx_slot["ctx"] = turn_ctx

            langfuse_handler = new_langfuse_handler(trace_id=trace_id)
            trace_url = trace_url_from_id(trace_id) if langfuse_handler is not None else None

            report_text = ""
            collected_sources: list[dict] = []
            progress_history: list[dict] = []
            project_turn = await build_project_context(db, conv, pending.original_message + "\n" + answer)
            await _bind_research_access(db, user, agent_slug, conv, dr_config, project_turn)
            await db.commit()
            async for event in run_deep_research(
                user_message=pending.original_message,
                config=dr_config,
                thread_id=thread_id,
                checkpointer=checkpointer,
                resume_answer=answer,
                langfuse_handler=langfuse_handler,
                project_context=project_turn.context + (project_turn.file_context if agent_row.allow_uploads else ""),
            ):
                evt_type = event.get("type")

                if evt_type == "progress":
                    progress_history.append({"activity": {"step": event.get("step", ""), "detail": event.get("detail", "")}})
                    await websocket.send_text(json.dumps({
                        "type": "step",
                        "step": event.get("step", ""),
                        "detail": event.get("detail", ""),
                    }))
                elif evt_type == "sources":
                    collected_sources = event.get("sources", [])
                    logger.info(
                        "Sources event (_handle_clarification): %d sources, ids=%s",
                        len(collected_sources),
                        [redact_url(str(s.get("id") or "")) for s in collected_sources[:8]],
                    )
                    await websocket.send_text(json.dumps({
                        "type": "sources",
                        "sources": collected_sources,
                    }))
                elif evt_type == "report_token":
                    await websocket.send_text(json.dumps({
                        "type": "token",
                        "delta": event.get("delta", ""),
                    }))
                elif evt_type == "report":
                    report_text = event.get("content", "")
                elif evt_type == "error":
                    error = _event_error(event)
                    db.add(Message(
                        id=uuid.UUID(message_id),
                        conversation_id=conversation_id,
                        role="assistant",
                        content=error.detail,
                        agent_id=agent_slug,
                        agent_type="deep_research",
                        status="error",
                        error_category=error.code.value,
                        trace_url=trace_url,
                    ))
                    await db.commit()
                    await websocket.send_text(json.dumps({
                        "type": "error",
                        **error.payload(),
                    }))
                    return

            title: str | None = None
            if report_text:
                ai_msg = Message(
                    id=uuid.UUID(message_id),
                    conversation_id=conversation_id,
                    role="assistant",
                    content=report_text,
                    agent_id=agent_slug,
                    agent_type="deep_research",
                    trace_url=trace_url,
                    citations=collected_sources if collected_sources else None,
                    tool_calls_log=progress_history or None,
                )
                db.add(ai_msg)
                await db.commit()
                await db.refresh(ai_msg)

                conv = await db.scalar(
                    select(Conversation).where(
                        Conversation.id == conversation_id,
                        Conversation.user_id == user.id,
                    )
                )
                if conv and conv.title is None:
                    title = await ensure_conversation_title(db, conversation_id, answer)
                    await db.commit()
                    start_title_generation(conversation_id, answer)

            await websocket.send_text(json.dumps({
                "type": "done",
                "message_id": str(ai_msg.id) if report_text else str(uuid.uuid4()),
                "title": title,
                "has_trace": ai_msg.has_trace if report_text else False,
            }))
        except asyncio.CancelledError:
            await websocket.send_text(json.dumps({"type": "done", "cancelled": True}))
            return
        finally:
            if ctx_token is not None:
                await flush_usage()
                if tracing_token is not None:
                    reset_tracing_mode(tracing_token)
                reset_execution_context(ctx_token)
            if reserved_credit_eur is not None:
                await release_tenant_credit_reservation(tenant_id, reserved_credit_eur)
