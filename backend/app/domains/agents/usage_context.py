"""Billing context for LLM calls made outside an agent node's own tracking.

Shared on purpose: RAG query expansion (graph.py) and a workflow summarize
step both call the model directly with no AgentState to read user_id and
conversation_id from, so this cannot live in either module."""
import logging
from contextvars import ContextVar, Token

from app.domains.agents.background import spawn_background
from app.domains.usage.services.token_tracker import record_usage as _record_token_usage

logger = logging.getLogger(__name__)

_workflow_usage_context: ContextVar[dict | None] = ContextVar("workflow_usage_context", default=None)


def set_workflow_usage_context(*, user_id, conversation_id, agent_slug: str) -> Token:
    """Attach billing context (who/what conversation/which agent) for LLM
    calls made during a workflow run that fall outside make_agent_node's own
    tracking -- RAG query expansion and "summarize" steps call the model
    directly with no AgentState to read user_id/conversation_id from, unlike
    an agent-type step (which reuses make_agent_node via a nested graph
    invocation and is already tracked). Returns a reset token."""
    return _workflow_usage_context.set(
        {"user_id": user_id, "conversation_id": conversation_id, "agent_slug": agent_slug}
    )


def reset_workflow_usage_context(token: Token) -> None:
    _workflow_usage_context.reset(token)


def get_workflow_usage_context() -> dict | None:
    """Whatever set_workflow_usage_context attached for this task, or None
    outside a workflow run. Agent-type steps read it to thread billing
    context into the nested graph invocation."""
    return _workflow_usage_context.get()


def record_usage_from_context(response, model_name: str) -> None:
    """Fire-and-forget record token usage for an internal LLM call (RAG query
    expansion, workflow summarize step), using whatever context
    set_workflow_usage_context() attached for this task. No-op if nothing
    was attached (e.g. called outside a workflow run)."""
    ctx = _workflow_usage_context.get()
    if ctx is None:
        return
    try:
        usage = getattr(response, "usage_metadata", None)
        if usage is None:
            return
        input_tokens = usage.get("input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)
        if input_tokens == 0 and output_tokens == 0:
            return
        spawn_background(
            _record_token_usage(
                user_id=ctx["user_id"],
                agent_slug=ctx["agent_slug"],
                model=model_name,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                conversation_id=ctx["conversation_id"],
            )
        )
    except Exception:
        logger.warning("Could not extract/record token usage for internal call", exc_info=True)
