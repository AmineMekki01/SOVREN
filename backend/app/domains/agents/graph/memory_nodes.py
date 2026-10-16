"""The three memory nodes wired into every agent's graph: recall before the
agent runs, extraction after it answers, and a consistency check on the
answer itself.

Kept beside graph.py rather than inside services/memory.py because these are
LangGraph wiring, not memory domain logic -- and because every other node
builder lives at this layer. The services.memory imports stay function-local:
that is what keeps this module loadable without dragging Qdrant in at import
time."""
import json
import logging
import time

from langchain_core.messages import SystemMessage

from app.domains.agents.background import spawn_background
from app.domains.agents.graph.content import as_text, strip_json_fence
from app.domains.agents.runtime.llm import get_chat_model, resolve_internal_model
from app.domains.agents.runtime.requests import require_complete_response, stage_request_options
from app.domains.agents.graph.state import AgentState
from app.core.execution_context import record_usage_from_context

logger = logging.getLogger(__name__)


def _last_message_by(state: AgentState, predicate) -> str:
    for m in reversed(state["messages"]):
        if predicate(m):
            return as_text(getattr(m, "content", ""))
    return ""


def _is_human(m) -> bool:
    return getattr(m, "type", None) == "human" or getattr(m, "role", None) == "user"


def _is_ai(m) -> bool:
    return getattr(m, "type", None) in ("ai", "assistant")


async def _reinforce_memory_access(agent_slug: str, memory_ids: list[str]) -> None:
    """Bump access_count/last_accessed_at for memories that were retrieved and used.

    Fire-and-forget - this is reinforcement bookkeeping, not needed for the response.
    """
    if not memory_ids:
        return
    from app.db.session import tenant_scoped_session
    from app.domains.agents.services.memory import update_memory_access

    try:
        async with tenant_scoped_session() as session:
            for memory_id in memory_ids:
                await update_memory_access(session, memory_id)
            await session.commit()
    except Exception:
        logger.debug("Memory access reinforcement failed for agent=%s", agent_slug, exc_info=True)


def make_memory_pre_node(agent_slug: str, memory_enabled: bool = True):
    """Build a pre-agent node that retrieves memories, open commitments,
    and a check for whether the user is asking to recall a specific past
    exchange, and injects them into state.

    Args:
        agent_slug: The agent slug
        memory_enabled: Whether memory retrieval is enabled

    Returns:
        A pre-agent node function that retrieves memory context and injects it into state
    """
    async def node(state: AgentState) -> dict:
        user_id = state.get("user_id")
        if not user_id or not memory_enabled or state.get("memory_disabled"):
            return {
                "memory_context": "", "commitment_context": "", "recall_context": "",
                "user_profile_context": "", "memory_pipeline_enabled": True,
            }

        _started_at = time.perf_counter()

        from app.db.session import tenant_scoped_session
        from app.domains.agents.services.memory import (
            format_commitments_context,
            format_memory_context,
            format_recall_context,
            get_recent_commitments,
            hydrate_source_exchange,
            is_recall_query,
            retrieve_memories,
        )

        last_user_msg = _last_message_by(state, _is_human)

        memory_context = ""
        commitment_context = ""
        recall_context = ""
        retrieved_memories: list = []

        async def _fetch_db_context() -> None:
            nonlocal memory_context, commitment_context, retrieved_memories
            memories = []
            async with tenant_scoped_session() as session:
                if memory_enabled:
                    memories = await retrieve_memories(
                        session, user_id, agent_slug, last_user_msg, limit=5
                    )
                    commitments = await get_recent_commitments(session, user_id, agent_slug, limit=3)

                    commitment_ids = {c.id for c in commitments}
                    memories = [m for m in memories if m.id not in commitment_ids]
                    retrieved_memories = memories

                    memory_context = format_memory_context(memories)
                    commitment_context = format_commitments_context(commitments)

            if memories:
                spawn_background(
                    _reinforce_memory_access(agent_slug, [str(m.id) for m in memories])
                )

        try:
            await _fetch_db_context()
            hydratable = [m for m in retrieved_memories if m.source_message_id][:2]
            from app.domains.agents.graph.context import resolve_effective_mode

            mode = state.get("effective_mode") or resolve_effective_mode(state.get("mode") or "auto", last_user_msg)
            if hydratable and await is_recall_query(last_user_msg, allow_model=mode != "quick"):
                async with tenant_scoped_session() as session:
                    exchanges = []
                    for memory in hydratable:
                        exchange = await hydrate_source_exchange(session, memory)
                        if exchange:
                            exchanges.append(exchange)
                    recall_context = format_recall_context(exchanges)
        except Exception:
            logger.warning("Memory pre-node failed", exc_info=True)
        finally:
            logger.info(
                "memory_timing",
                extra={"node": "pre", "agent": agent_slug, "ms": round((time.perf_counter() - _started_at) * 1000, 1)},
            )

        return {
            "memory_context": memory_context,
            "commitment_context": commitment_context,
            "recall_context": recall_context,
            "memory_pipeline_enabled": True,
        }

    node.__name__ = f"memory_pre_{agent_slug}"
    return node


async def _run_memory_post_processing(
    agent_slug: str,
    user_id: str,
    conversation_id: str | None,
    last_user_msg: str,
    last_agent_msg: str,
    agent_message_id: str | None = None,
    memory_enabled: bool = True,
    trace_id: str | None = None,
) -> None:
    """Extract memories from the exchange and persist them.

    Args:
        agent_slug: The agent slug
        user_id: The user ID
        conversation_id: The conversation ID
        last_user_msg: The last user message
        last_agent_msg: The last agent message
        agent_message_id: The agent message ID
        memory_enabled: Whether memory retrieval is enabled
        trace_id: This turn's Langfuse trace id, if tracing is enabled. This
            runs as a detached background task, so it can't rely on the
            graph invocation's own callback propagation - it attaches its own
            LLM calls to the same known trace id instead (see
            app.core.tracing.set_trace_handler), so they show up as part of
            the conversation's trace rather than a separate untagged one.

    Returns:
        None
    """
    import uuid

    from app.core.tracing import new_langfuse_handler, reset_trace_handler, set_trace_handler
    from app.db.session import tenant_scoped_session
    from app.models.agent_memory import AgentMemory
    from app.domains.agents.services.memory import (
        consolidate_and_store_memory,
        create_memory,
        extract_memories,
        get_memories,
        get_recent_commitments,
    )

    _started_at = time.perf_counter()
    handler_token = None
    if trace_id:
        handler_token = set_trace_handler(new_langfuse_handler(trace_id=trace_id))
    try:
        async with tenant_scoped_session() as session:
            if memory_enabled:
                existing = await get_memories(session, user_id, agent_slug, limit=20)
                open_commitments = await get_recent_commitments(session, user_id, agent_slug, limit=10)
                extraction = await extract_memories(last_user_msg, last_agent_msg, existing, open_commitments)

                for mem in extraction["memories"]:
                    supersedes_id = mem.get("supersedes_id")
                    if supersedes_id:
                        old = await session.get(AgentMemory, uuid.UUID(supersedes_id))
                        if old and str(old.user_id) == str(user_id) and old.agent_slug == agent_slug:
                            old.status = "superseded"
                        await create_memory(
                            session,
                            user_id=user_id,
                            agent_slug=agent_slug,
                            category=mem["category"],
                            content=mem["content"],
                            importance=mem["importance"],
                            tags=mem.get("tags", []),
                            conversation_id=conversation_id,
                            source_message_id=agent_message_id,
                        )
                    else:
                        await consolidate_and_store_memory(
                            session,
                            user_id=user_id,
                            agent_slug=agent_slug,
                            category=mem["category"],
                            content=mem["content"],
                            importance=mem["importance"],
                            tags=mem.get("tags", []),
                            conversation_id=conversation_id,
                            source_message_id=agent_message_id,
                        )

                for commitment_id in extraction["resolved_commitment_ids"]:
                    commitment = await session.get(AgentMemory, uuid.UUID(commitment_id))
                    if commitment:
                        commitment.status = "resolved"

            await session.commit()
    except Exception:
        logger.warning("Memory post-processing failed for agent=%s", agent_slug, exc_info=True)
    finally:
        if handler_token is not None:
            reset_trace_handler(handler_token)
        logger.info(
            "memory_timing",
            extra={"node": "post", "agent": agent_slug, "ms": round((time.perf_counter() - _started_at) * 1000, 1)},
        )


def make_memory_post_node(agent_slug: str, memory_enabled: bool = True):
    """Build a post-agent node that kicks off memory extraction in the background. The extraction runs in the background and doesn't block the response.

    Args:
        agent_slug: The agent slug
        memory_enabled: Whether memory retrieval is enabled

    Returns:
        The post-agent node
    """
    async def node(state: AgentState) -> dict:
        user_id = state.get("user_id")
        conversation_id = state.get("conversation_id")
        if not user_id or not memory_enabled or state.get("memory_disabled"):
            return {}

        last_user_msg = _last_message_by(state, _is_human)
        last_agent_msg = _last_message_by(state, _is_ai)

        if not last_user_msg or not last_agent_msg:
            return {}

        agent_message_id = state.get("agent_message_id")
        trace_id = state.get("trace_id")
        spawn_background(
            _run_memory_post_processing(
                agent_slug, user_id, conversation_id, last_user_msg, last_agent_msg, agent_message_id,
                memory_enabled=memory_enabled, trace_id=trace_id,
            )
        )
        return {}

    node.__name__ = f"memory_post_{agent_slug}"
    return node


async def _check_response_consistency(
    user_msg: str, draft_response: str, memory_context: str, commitment_context: str
) -> tuple[bool, str]:
    """Self check: does the draft reply contradict what the agent already knows
    about this user, or a commitment it already made? This is the actual "conscience" step:
    a second pass that can catch the agent contradicting itself, distinct from memory
    retrieval which just supplies context.

    Args:
        user_msg: The user's latest message
        draft_response: The draft response to check
        memory_context: The memory context
        commitment_context: The commitment context
    
    Returns:
        A tuple of (conflict, reason) where conflict is a boolean indicating if there's a contradiction
        and reason is a string explaining the contradiction
    """
    known = "\n\n".join(c for c in (memory_context, commitment_context) if c)
    if not known or not draft_response:
        return False, ""

    prompt = (
        "You are a consistency checker for an AI assistant. Below is what the assistant "
        "knows/remembers about this user, and a draft reply it is about to send.\n\n"
        f"{known}\n\n"
        f"User's latest message: {user_msg}\n"
        f"Draft reply: {draft_response}\n\n"
        "Does the draft reply CLEARLY contradict a remembered fact/preference (wrong name, "
        "ignoring a stated preference, contradicting something the user was told before), or "
        "break a prior commitment? Only flag concrete, unambiguous contradictions - never "
        "flag stylistic choices, missing details, or plausible interpretations.\n\n"
        "The latest user request takes precedence over remembered preferences or "
        "facts it explicitly corrects. Do not revise an answer to reinstate an old "
        "preference that the user has overridden for this request.\n\n"
        'Return ONLY JSON: {"conflict": true|false, "reason": "..."}'
    )
    try:
        internal_model = await resolve_internal_model()
        llm = get_chat_model(internal_model, temperature=0.0)
        messages = [SystemMessage(content=prompt)]
        options = await stage_request_options(
            internal_model, llm, messages, stage="memory_consistency_check", output_limit=2048,
        )
        response = await llm.ainvoke(messages, **options)
        record_usage_from_context(response, internal_model, operation="memory_consistency_check")
        require_complete_response(response)
        text = as_text(getattr(response, "content", response)).strip()
        parsed = json.loads(strip_json_fence(text))
        return bool(parsed.get("conflict")), str(parsed.get("reason", ""))
    except Exception:
        # warning, not debug: same silent-swallow pattern that hid the
        # markdown-fence bug in extract_memories().
        logger.warning("Memory consistency check failed", exc_info=True)
        return False, ""


def make_memory_check_node(
    agent_slug: str, memory_enabled: bool = True, verification_policy: str = "always",
):
    """Build a pre-send self-check node: does the draft response conflict with what the
    agent knows about this user or has already promised them? It runs inline (blocking)
    because it can revise the response before it's sent.

    Args:
        agent_slug: The agent slug for logging
        memory_enabled: Whether memory is enabled for this agent
        verification_policy: Which response modes require a separate check
    
    Returns:
        A node function that can be added to the graph
    """
    async def node(state: AgentState) -> dict:
        _started_at = time.perf_counter()
        try:
            if not memory_enabled or state.get("memory_disabled"):
                return {"_needs_revision": False}

            from app.domains.agents.verification import should_verify_memory

            mode = state.get("effective_mode") or state.get("mode")
            if not should_verify_memory(verification_policy, mode):
                logger.info(
                    "Memory verification skipped agent=%s mode=%s policy=%s",
                    agent_slug, mode, verification_policy,
                )
                return {"_needs_revision": False}

            if state.get("_memory_revised"):
                return {"_needs_revision": False}

            memory_context = state.get("memory_context") or ""
            commitment_context = state.get("commitment_context") or ""
            if not memory_context and not commitment_context:
                return {"_needs_revision": False}

            last_user_msg = _last_message_by(state, _is_human)
            last_agent_msg = _last_message_by(state, _is_ai)
            if not last_agent_msg:
                return {"_needs_revision": False}

            conflict, reason = await _check_response_consistency(
                last_user_msg, last_agent_msg, memory_context, commitment_context
            )
            if not conflict:
                return {"_needs_revision": False}

            logger.info(
                "Memory check flagged agent=%s reason_len=%d", agent_slug, len(reason or "")
            )
            return {
                "messages": [SystemMessage(
                    content=(
                        f"Self-check: your last draft may conflict with what you know about this user "
                        f"({reason}). Revise your answer so it's consistent - correct yourself naturally, "
                        "don't call attention to the fact that you're self-correcting."
                    )
                )],
                "_needs_revision": True,
                "_memory_revised": True,
            }
        finally:
            logger.info(
                "memory_timing",
                extra={"node": "check", "agent": agent_slug, "ms": round((time.perf_counter() - _started_at) * 1000, 1)},
            )

    node.__name__ = f"memory_check_{agent_slug}"
    return node
