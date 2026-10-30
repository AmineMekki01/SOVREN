"""Immutable per-turn execution context.

One ExecutionContext is created at each execution entry point (chat SSE,
deep-research WebSocket, gateway API, Slack task, eval run) and lives in a
ContextVar, so graph nodes, deep research, workflow steps, memory
post-processing, and provider calls all read the same frozen identity and
policy. asyncio tasks inherit ContextVar state on creation, which is what
lets detached work (memory extraction, usage writes) stay attributed to the
turn that spawned it.
"""
import asyncio
import contextlib
import logging
import time
import uuid
from collections.abc import Mapping
from contextvars import ContextVar, Token
from dataclasses import dataclass, field, replace
from types import SimpleNamespace

from langchain_core.callbacks import AsyncCallbackHandler
from pydantic import BaseModel

from app.core.tracing import (
    DEFAULT_TRACING_MODE,
    get_tracing_mode,
    reset_tracing_mode,
    set_tracing_mode,
)

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class ExecutionBudget:
    """Per-turn resource ledger. Fields are intentionally mutable; the frozen
    context only fixes *which* ledger a turn shares. Enforcement happens at
    dispatch time (see try_consume callers)."""
    limits: dict[str, int] = field(default_factory=dict)
    used: dict[str, int] = field(default_factory=dict)

    def try_consume(self, name: str, amount: int = 1) -> bool:
        limit = self.limits.get(name)
        if limit is None:
            return True
        if self.used.get(name, 0) + amount > limit:
            return False
        self.used[name] = self.used.get(name, 0) + amount
        return True

    def remaining(self, name: str) -> int | None:
        limit = self.limits.get(name)
        return None if limit is None else limit - self.used.get(name, 0)


class CancelToken:
    """Cooperative cancellation for a turn. Nodes check `cancelled` between
    steps; whoever owns the terminal state calls `cancel()`."""
    __slots__ = ("_event",)

    def __init__(self) -> None:
        self._event = asyncio.Event()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        self._event.set()

    async def wait(self) -> None:
        await self._event.wait()


class UsageAccumulator:
    """Tracks a turn's usage writes so the entry point can flush them before
    its terminal event (SSE done, task return) instead of letting the process
    end first. `records` keeps a per-turn ledger callers can price against."""
    __slots__ = ("_pending", "records", "cost_records")

    def __init__(self) -> None:
        self._pending: set[asyncio.Task] = set()
        self.records: list[dict] = []
        self.cost_records: list[dict] = []

    def track(self, task: asyncio.Task, *, operation: str, model: str,
              input_tokens: int, output_tokens: int) -> None:
        self.records.append({
            "operation": operation, "model": model,
            "input_tokens": input_tokens, "output_tokens": output_tokens,
        })
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)

    def add_cost(self, **step) -> None:
        """Append one committed usage row's price to the per-turn ledger."""
        self.cost_records.append(step)

    async def flush(self) -> None:
        pending = [t for t in self._pending if not t.done()]
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)


@dataclass(frozen=True, slots=True)
class ExecutionContext:
    """Identity + policy for one turn of work. Frozen so it can be shared
    safely across concurrent graph nodes and detached tasks."""
    tenant_id: str | None = None
    actor_type: str = "user"          # user | api_key | slack | evaluation | system
    actor_id: str | None = None
    user_id: str | None = None
    conversation_id: str | None = None
    message_id: str | None = None
    run_id: str | None = None
    trace_id: str | None = None
    agent_slug: str | None = None
    agent_version: str | None = None
    channel: str = "chat"             # chat | api | slack | evaluation | workflow
    sovereignty_profile: str | None = None
    tracing_mode: str = DEFAULT_TRACING_MODE
    started_at: float = field(default_factory=time.monotonic)
    usage: UsageAccumulator = field(default_factory=UsageAccumulator)
    budget: ExecutionBudget = field(default_factory=ExecutionBudget)
    cancel: CancelToken = field(default_factory=CancelToken)


_execution_context: ContextVar[ExecutionContext | None] = ContextVar(
    "execution_context", default=None
)


def current_context() -> ExecutionContext | None:
    return _execution_context.get()


def set_execution_context(ctx: ExecutionContext) -> Token:
    return _execution_context.set(ctx)


def reset_execution_context(token: Token) -> None:
    _execution_context.reset(token)


def derive_context(**overrides) -> ExecutionContext:
    """A copy of the current context with fields changed. Mutable members
    (usage, budget, cancel) are shared -- the copy belongs to the same turn,
    so a nested agent run or detached task keeps the same ledger."""
    base = current_context()
    if base is None:
        base = ExecutionContext()
    return replace(base, **overrides)


def record_token_usage(
    *,
    input_tokens: int,
    output_tokens: int,
    model: str,
    agent_slug: str | None = None,
    operation: str = "llm_call",
    user_id: str | None = None,
    conversation_id: str | None = None,
    cache_read_tokens: int | None = None,
    cache_write_tokens: int | None = None,
    cache_write_tokens_by_ttl: dict[str, int] | None = None,
    reasoning_tokens: int | None = None,
) -> None:
    """Queue one provider call's measured token usage for durable recording."""
    ctx = current_context()
    if ctx is None or (not input_tokens and not output_tokens):
        return
    from app.domains.agents.background import spawn_background
    from app.domains.usage.services.token_tracker import record_usage

    resolved_user_id = user_id or ctx.user_id
    resolved_conversation_id = conversation_id or ctx.conversation_id
    usage = {
        "user_id": resolved_user_id,
        "agent_slug": agent_slug or ctx.agent_slug or "unknown",
        "model": model,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "conversation_id": resolved_conversation_id,
        "operation": operation,
    }
    usage.update({key: value for key, value in {
        "cache_read_tokens": cache_read_tokens, "cache_write_tokens": cache_write_tokens,
        "cache_write_tokens_by_ttl": cache_write_tokens_by_ttl, "reasoning_tokens": reasoning_tokens,
    }.items() if value is not None})
    if cache_read_tokens is not None or cache_write_tokens is not None:
        # Operational cache visibility without prompt/response content. Reported
        # zero is a miss; absent counters stay silent instead of becoming a miss.
        share = round(cache_read_tokens * 100 / input_tokens, 1) if cache_read_tokens is not None and input_tokens else None
        logger.info(
            "prompt_cache model=%s agent=%s input=%d read=%s write=%s reasoning=%s share=%s",
            model, usage["agent_slug"], input_tokens, cache_read_tokens,
            cache_write_tokens, reasoning_tokens, f"{share}%" if share is not None else "unknown",
        )
    if ctx.message_id:
        usage["message_id"] = ctx.message_id
    task = spawn_background(record_usage(**usage))
    ctx.usage.track(
        task,
        operation=operation,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )


def record_usage_from_context(
    response,
    model_name: str,
    *,
    agent_slug: str | None = None,
    operation: str = "llm_call",
    user_id: str | None = None,
    conversation_id: str | None = None,
) -> None:
    """Extract usage_metadata from a LangChain response and record it against
    the current execution context."""
    try:
        from app.domains.usage.services.token_details import token_details

        usage = getattr(response, "usage_metadata", None)
        metadata = getattr(response, "response_metadata", None)
        metadata = metadata if isinstance(metadata, Mapping) else {}
        raw = metadata.get("token_usage") or metadata.get("usage")
        if not usage:
            usage = raw
        if not usage:
            return
        details = token_details(usage)
        # The SDK's normalized shape omits native cache lifetime breakdowns.
        if isinstance(raw, (Mapping, BaseModel)) and raw and raw is not usage:
            native = token_details(raw)
            for key, value in native.items():
                if key not in {"input_tokens", "output_tokens"}:
                    details.setdefault(key, value)
        record_token_usage(
            **details,
            model=model_name,
            agent_slug=agent_slug,
            operation=operation,
            user_id=user_id,
            conversation_id=conversation_id,
        )
    except Exception:
        logger.warning("Could not extract/record token usage for internal call", exc_info=True)


async def flush_usage() -> None:
    """Await this turn's pending usage writes, then publish the summed cost
    to the trace. Call from the entry point before the turn's terminal state
    is reported."""
    ctx = current_context()
    if ctx is None:
        return
    await ctx.usage.flush()
    if not ctx.usage.cost_records:
        return
    provider_total = round(sum(s["provider_cost_eur"] or 0.0 for s in ctx.usage.cost_records), 6)
    billed_total = round(sum(s["billed_cost_eur"] or 0.0 for s in ctx.usage.cost_records), 6)
    from app.core.tracing import record_cost_total
    record_cost_total(ctx.trace_id, {
        "steps": len(ctx.usage.cost_records),
        "provider_cost_eur": provider_total,
        "billed_cost_eur": billed_total,
        "unpriced_steps": sum(1 for s in ctx.usage.cost_records if s.get("cost_status") == "unpriced"),
        "step_details": [
            {
                "operation": s.get("operation"),
                "model": s.get("model"),
                "cost_status": s.get("cost_status"),
                "provider_cost_eur": s.get("provider_cost_eur"),
                "billed_cost_eur": s.get("billed_cost_eur"),
            }
            for s in ctx.usage.cost_records
        ],
    })


class UsageMeterCallback(AsyncCallbackHandler):
    """Meters calls routed through wrappers (ragas judge, retrieval helpers)
    where the caller never sees the raw response.

    Not attached globally -- call sites that already record from the response
    would double-count if it were."""

    def __init__(
        self,
        model: str,
        *,
        agent_slug: str | None = None,
        operation: str = "llm_call",
    ) -> None:
        self._model = model
        self._agent_slug = agent_slug
        self._operation = operation

    async def on_llm_end(self, response, **kwargs) -> None:
        try:
            output = getattr(response, "llm_output", None) or {}
            usage = output.get("token_usage") or output.get("usage")
            if usage:
                record_usage_from_context(
                    SimpleNamespace(usage_metadata=usage), self._model,
                    agent_slug=self._agent_slug, operation=self._operation,
                )
                return
            for gens in getattr(response, "generations", []) or []:
                for gen in gens:
                    message = getattr(gen, "message", None)
                    if getattr(message, "usage_metadata", None):
                        record_usage_from_context(
                            message, self._model, agent_slug=self._agent_slug,
                            operation=self._operation,
                        )
                        break
        except Exception:
            logger.warning("Could not meter wrapped LLM call", exc_info=True)


def new_run_id() -> str:
    return str(uuid.uuid4())


async def new_turn_context(*, db=None, tenant_id=None, channel="chat",
                           actor_type="user", actor_id=None, user_id=None,
                           conversation_id=None, message_id=None, run_id=None,
                           agent_slug=None, agent_version=None, trace_id=None) -> ExecutionContext:
    """Build the context for one turn at an execution entry point. Pulls the
    tenant's tracing/sovereignty policy when a session is available; otherwise
    inherits the tracing mode already set upstream (deps, tenant task)."""
    runtime = None
    if tenant_id is not None and db is not None:
        try:
            tid = uuid.UUID(str(tenant_id))
        except (ValueError, TypeError):
            tid = None
        if tid is not None:
            from app.core.tenant_settings_cache import get_tenant_runtime
            runtime = await get_tenant_runtime(db, tid)
    return ExecutionContext(
        tenant_id=str(tenant_id) if tenant_id is not None else None,
        actor_type=actor_type,
        actor_id=str(actor_id) if actor_id is not None else None,
        user_id=str(user_id) if user_id is not None else None,
        conversation_id=str(conversation_id) if conversation_id is not None else None,
        message_id=message_id,
        run_id=str(run_id) if run_id is not None else new_run_id(),
        trace_id=trace_id,
        agent_slug=agent_slug,
        agent_version=agent_version,
        channel=channel,
        sovereignty_profile=runtime.sovereignty_profile if runtime else None,
        tracing_mode=runtime.tracing_mode if runtime else get_tracing_mode(),
    )


@contextlib.contextmanager
def activate(ctx: ExecutionContext):
    """Make ctx the current context for this task and push its tracing mode,
    so entry points that never went through the HTTP dependency (WebSocket,
    Celery, gateway API-key auth) get the tenant's tracing policy too.
    The caller should `await flush_usage()` before reporting terminal state."""
    ctx_token = set_execution_context(ctx)
    tracing_token = set_tracing_mode(ctx.tracing_mode)
    try:
        yield ctx
    finally:
        reset_tracing_mode(tracing_token)
        reset_execution_context(ctx_token)
