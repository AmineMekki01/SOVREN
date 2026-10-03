"""LLM tracing via Langfuse."""

import logging
from contextvars import ContextVar, Token
from typing import Any

from app.core.config import settings
from app.core.tenant_context import get_current_tenant

logger = logging.getLogger(__name__)

_handler = None
_handler_init_attempted = False
_missing_keys_warned = False

TRACING_MODES = ("full", "masked", "off")
DEFAULT_TRACING_MODE = "full"
MASK_PLACEHOLDER = "[redacted: tenant tracing_mode=masked]"

_tracing_mode: ContextVar[str] = ContextVar("tracing_mode", default=DEFAULT_TRACING_MODE)

_trace_handler: ContextVar[object | None] = ContextVar("trace_handler", default=None)


def set_trace_handler(handler) -> Token:
    """Set the Langfuse handler bare llm.ainvoke() calls in this task should
    attach to (see llm_callbacks()). Returns a reset token.

    For detached background work (asyncio.create_task) that calls an LLM
    directly rather than through a graph invocation: ordinary LangChain
    callback propagation only reaches nested calls made within the same node's
    execution, not a task that outlives it, so those calls would otherwise
    land in their own untagged trace instead of the conversation's trace.
    """
    return _trace_handler.set(handler)


def reset_trace_handler(token: Token) -> None:
    _trace_handler.reset(token)


def llm_callbacks() -> list:
    """Callbacks to pass to a bare llm.ainvoke(..., config={"callbacks": ...})
    call so it attaches to whatever trace set_trace_handler() configured for
    this task, if any. Returns [] when nothing is set - a safe no-op for
    calls made inline within a graph invocation, which are already covered by
    ordinary callback propagation."""
    handler = _trace_handler.get()
    return [handler] if handler is not None else []


def set_tracing_mode(mode: str) -> Token:
    """Set the current request/task's tracing mode. Returns a reset token."""
    return _tracing_mode.set(mode if mode in TRACING_MODES else DEFAULT_TRACING_MODE)


def get_tracing_mode() -> str:
    return _tracing_mode.get()


def reset_tracing_mode(token: Token) -> None:
    _tracing_mode.reset(token)


def _mask(*, data, **kwargs):
    """Langfuse MaskFunction: redact trace content when the tenant is in
    'masked' mode. Structure (latency, tokens, tool names, errors) is kept."""
    try:
        if get_tracing_mode() != "masked":
            return data
    except Exception:
        return MASK_PLACEHOLDER
    return MASK_PLACEHOLDER


def _warn_missing_keys() -> None:
    """Log once (not per-call, since two of this file's three call sites have
    no caching and run on every LLM call / tool call) when tracing is enabled
    but keys are missing, so a misconfigured deployment shows up as a log line
    instead of only an empty Langfuse dashboard someone has to notice."""
    global _missing_keys_warned
    if not _missing_keys_warned:
        _missing_keys_warned = True
        logger.warning(
            "Langfuse tracing is enabled but langfuse_public_key/langfuse_secret_key "
            "are not set - tracing is disabled for this process"
        )


def _init_client() -> None:
    """Initialize the global Langfuse client with the masking hook installed."""
    from langfuse import Langfuse

    Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key,
        host=settings.langfuse_host or None,
        mask=_mask,
    )


def get_langfuse_handler():
    """Return a shared Langfuse CallbackHandler, or None if tracing is disabled
    or failed to initialize. Never raises.
    """
    global _handler, _handler_init_attempted

    if _handler_init_attempted:
        return _handler

    _handler_init_attempted = True
    if not settings.langfuse_public_key or not settings.langfuse_secret_key:
        _warn_missing_keys()
        return None

    try:
        from langfuse.langchain import CallbackHandler

        _init_client()
        _handler = CallbackHandler()
    except Exception:
        logger.warning("Langfuse handler init failed, tracing disabled", exc_info=True)
        _handler = None

    return _handler


def trace_config(
    config: dict,
    *,
    conversation_id: str | None = None,
    user_id: str | None = None,
    agent_slug: str | None = None,
    tags: list[str] | None = None,
    protected_metadata: dict[str, Any] | None = None,
    handler=None,
) -> dict:
    """Return a copy of config with a Langfuse callback + trace metadata merged
    in, if tracing is enabled. Returns config unchanged otherwise - callers
    never need an `if` branch around this.

    Pass an explicit `handler` (from new_langfuse_handler()) when the caller
    needs to read back this specific call's trace id afterward (e.g. to show a
    "view trace" link) - otherwise the shared cached handler is used.

    Returns config unchanged when the tenant's tracing_mode is 'off', so no
    trace is recorded at all.
    """
    if get_tracing_mode() == "off":
        return config

    handler = handler if handler is not None else get_langfuse_handler()
    if handler is None:
        return config

    try:
        tenant_id = get_current_tenant()
        tenant_tag = f"tenant:{tenant_id}" if tenant_id else None
        merged = dict(config)
        merged["callbacks"] = [*config.get("callbacks", []), handler]
        merged["metadata"] = {
            **config.get("metadata", {}),
            **(protected_metadata or {}),
            "langfuse_session_id": conversation_id,
            "langfuse_user_id": user_id,
            "tenant_id": str(tenant_id) if tenant_id else None,
            "langfuse_tags": [
                t for t in [agent_slug, tenant_tag, *(tags or [])] if t
            ],
        }
        return merged
    except Exception:
        logger.debug("Failed to attach Langfuse trace metadata", exc_info=True)
        return config


def new_langfuse_handler(trace_id: str | None = None):
    """Construct a fresh, non-shared Langfuse CallbackHandler, or None if
    tracing is disabled or construction fails.

    Unlike get_langfuse_handler()'s cached singleton, this is for callers that
    need to know this call's trace id afterward (e.g. to link to the trace
    from elsewhere in the app) - sharing the singleton across concurrent calls
    would race.

    Pass `trace_id` (e.g. derived from a message id the caller already
    generated) to pin the root run to that exact trace id instead of letting
    Langfuse assign one. Callers with any background/fire-and-forget work
    that might also emit Langfuse spans around the same time (e.g. this
    conversation's memory-extraction task) should always pass an explicit
    `trace_id` and build the trace URL from that same known id rather than
    reading it back from the handler - reading back is a race, since an
    unrelated concurrent call can be the one most recently recorded.

    Returns None when the tenant's tracing_mode is 'off'.
    """
    if get_tracing_mode() == "off":
        return None
    if not settings.langfuse_public_key or not settings.langfuse_secret_key:
        _warn_missing_keys()
        return None

    try:
        from langfuse.langchain import CallbackHandler

        _init_client()
        trace_context = {"trace_id": trace_id} if trace_id else None
        return CallbackHandler(trace_context=trace_context)
    except Exception:
        logger.warning("Langfuse handler init failed", exc_info=True)
        return None


def score_injection_heuristic(trace_id: str | None, *, tool_name: str, matched_pattern: str) -> None:
    """Attach a Langfuse score flagging that a tool's output tripped the
    prompt-injection heuristic (see app.domains.agents.tools.builtins.detect_prompt_injection),
    so an admin reviewing the trace sees it rather than debugging a weird
    answer blind. Best-effort and never raises, tracing being unavailable
    must never break the actual tool call this is just annotating.
    """
    if not trace_id or get_tracing_mode() == "off":
        return
    if not settings.langfuse_public_key or not settings.langfuse_secret_key:
        _warn_missing_keys()
        return

    try:
        from langfuse import Langfuse

        _init_client()
        Langfuse().create_score(
            name="tool_injection_heuristic",
            value=1,
            trace_id=trace_id,
            data_type="BOOLEAN",
            comment=f"{tool_name} output matched: {matched_pattern!r}",
        )
    except Exception:
        logger.warning("Failed to record injection-heuristic score", exc_info=True)


def record_retrieval_source_policy(trace_id: str | None, source_ids: list[str]) -> None:
    """Attach the effective source allowlist to protected trace metadata.

    Source IDs never go to model prompts, user-visible output, or application
    logs. Langfuse is the protected operational trace store for investigations.
    """
    if not trace_id or get_tracing_mode() == "off":
        return
    if not settings.langfuse_public_key or not settings.langfuse_secret_key:
        return
    try:
        from langfuse import Langfuse

        _init_client()
        Langfuse().create_event(
            trace_context={"trace_id": trace_id},
            name="retrieval_source_policy",
            metadata={
                "allowed_knowledge_source_ids": list(source_ids),
                "allowed_knowledge_source_count": len(source_ids),
            },
        )
    except Exception:
        logger.debug("Failed to record retrieval source policy metadata", exc_info=True)


def record_retrieval_stats(trace_id: str | None, stats: dict) -> None:
    """Attach retrieval diagnostics to protected trace metadata.

    Same channel as record_retrieval_source_policy: status, mode, counts,
    scores, timing -- metadata only, never chunk text or queries.
    """
    if not trace_id or get_tracing_mode() == "off":
        return
    if not settings.langfuse_public_key or not settings.langfuse_secret_key:
        return
    try:
        from langfuse import Langfuse

        _init_client()
        Langfuse().create_event(
            trace_context={"trace_id": trace_id},
            name="retrieval_stats",
            metadata=stats,
        )
    except Exception:
        logger.debug("Failed to record retrieval stats metadata", exc_info=True)


def record_mode_resolution(
    trace_id: str | None,
    *,
    requested_mode: str,
    effective_mode: str,
    model: str,
    context_window: int,
    history_budget: int,
    context_overrun: bool,
) -> None:
    """Attach the resolved reasoning mode and context budget to protected
    trace metadata, so a reviewer can see which profile actually drove the
    turn and whether the assembled context had to drop history to fit the
    model window. Metadata only, never message text.
    """
    if not trace_id or get_tracing_mode() == "off":
        return
    if not settings.langfuse_public_key or not settings.langfuse_secret_key:
        return
    try:
        from langfuse import Langfuse

        _init_client()
        Langfuse().create_event(
            trace_context={"trace_id": trace_id},
            name="mode_resolution",
            metadata={
                "requested_mode": requested_mode,
                "effective_mode": effective_mode,
                "model": model,
                "context_window": context_window,
                "history_budget": history_budget,
                "context_overrun": context_overrun,
            },
        )
    except Exception:
        logger.debug("Failed to record mode resolution metadata", exc_info=True)


def record_tool_call(
    trace_id: str | None,
    *,
    tool: str,
    status: str,
    duration_ms: int,
) -> None:
    """Attach one tool execution to the trace as a named timeline event.

    Most tool handlers are plain functions, so no LangChain span exists for
    them and the graph's 'tools' node would otherwise hide which tools ran.
    Metadata only (name, status, duration), never arguments or results.
    """
    if not trace_id or get_tracing_mode() == "off":
        return
    if not settings.langfuse_public_key or not settings.langfuse_secret_key:
        return
    try:
        from langfuse import Langfuse

        _init_client()
        Langfuse().create_event(
            trace_context={"trace_id": trace_id},
            name=f"tool:{tool}",
            metadata={
                "tool": tool,
                "status": status,
                "duration_ms": duration_ms,
            },
        )
    except Exception:
        logger.debug("Failed to record tool call metadata", exc_info=True)


def record_cost_step(trace_id: str | None, step: dict) -> None:
    """Attach one metered operation's cost to the trace as a timeline event.

    Emitted from the usage ledger itself, so the numbers are the same ones
    persisted on the TokenUsage row. Covers LLM calls and non-LLM spend
    (tools, embeddings) which Langfuse cannot price natively.
    """
    if not trace_id or get_tracing_mode() == "off":
        return
    if not settings.langfuse_public_key or not settings.langfuse_secret_key:
        return
    try:
        from langfuse import Langfuse

        _init_client()
        Langfuse().create_event(
            trace_context={"trace_id": trace_id},
            name=f"cost:{step.get('operation') or 'operation'}",
            metadata=step,
        )
    except Exception:
        logger.debug("Failed to record cost step metadata", exc_info=True)


def record_cost_total(trace_id: str | None, total: dict) -> None:
    """Attach the turn's summed cost and per-step breakdown to the trace.

    Emitted once at flush time by the entry point, after all queued usage
    writes settled, so the totals reflect what actually committed.
    """
    if not trace_id or get_tracing_mode() == "off":
        return
    if not settings.langfuse_public_key or not settings.langfuse_secret_key:
        return
    try:
        from langfuse import Langfuse

        _init_client()
        Langfuse().create_event(
            trace_context={"trace_id": trace_id},
            name="cost_total",
            metadata=total,
        )
    except Exception:
        logger.debug("Failed to record cost total metadata", exc_info=True)


def trace_url_for(handler) -> str | None:
    """Return a browser-viewable link to the trace this handler just recorded,
    or None if tracing is disabled, the handler never recorded a trace, or no
    public host is configured to build a link against.

    Only safe to use when nothing else could have emitted a Langfuse span
    concurrently with this handler's call (it reads the handler's
    last-recorded trace id, which a concurrent unrelated call could
    overwrite). Prefer trace_url_from_id() with a trace id you chose
    yourself via new_langfuse_handler(trace_id=...) whenever background work
    might race with this call.
    """
    if handler is None:
        return None
    trace_id = getattr(handler, "last_trace_id", None)
    return trace_url_from_id(trace_id)


def trace_url_from_id(trace_id: str | None) -> str | None:
    """Return a browser-viewable link for a known trace id, or None if no id
    was given or no public host is configured to build a link against.
    """
    if not trace_id or not settings.langfuse_public_host:
        return None
    return f"{settings.langfuse_public_host.rstrip('/')}/trace/{trace_id}"
