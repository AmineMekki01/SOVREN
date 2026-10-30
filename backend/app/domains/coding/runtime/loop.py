"""One coding turn: model -> tool calls -> results -> repeat.

This module is deliberately small and free of framework/database imports.
Adapters provide streaming, tools, persistence, approvals and events.
"""
from __future__ import annotations

import asyncio
import time
from collections.abc import Sequence

from .context import ContextBudgetError
from .interfaces import (
    ApprovalBroker, ContextBuilder, EventSink, PermissionPolicy, Provider, SessionStore, ToolExecutor,
)
from .types import (
    CodingSession, Message, PermissionDecision, ProviderDone, ProviderRequest,
    RuntimeEvent, TextDelta, ToolCall, ToolCalls, ToolResult, ToolSpec, TurnResult,
    Usage, UsageEvent,
)


async def run_turn(
    session: CodingSession,
    user_message: str,
    *,
    provider: Provider,
    tools: Sequence[ToolSpec],
    executor: ToolExecutor,
    policy: PermissionPolicy,
    events: EventSink,
    store: SessionStore,
    approvals: ApprovalBroker | None = None,
    cancelled: asyncio.Event | None = None,
    max_output_tokens: int | None = None,
    context: ContextBuilder | None = None,
) -> TurnResult:
    """Run one user turn to a terminal result.

    The loop never decides semantic correctness. A tool may return
    ``terminal=True`` (the finish tool), which ends the turn with its outcome.
    """
    # The step limit is a per-turn budget. Sessions persist across messages, so
    # a completed or exhausted turn must not consume the next turn's budget.
    session.step_count = 0
    session.messages.append(Message.user(user_message))

    async def emit(kind: str, **payload) -> None:
        event = RuntimeEvent(kind, payload)
        await events.emit(event)
        await store.append_event(session.id, event)

    def stop() -> bool:
        return bool(cancelled and cancelled.is_set())

    total = Usage()
    await emit("turn.started", model=session.model, reasoning_level=session.reasoning_level)

    try:
        while session.step_count < session.max_steps:
            if stop():
                await emit("turn.cancelled")
                return TurnResult("cancelled", steps=session.step_count, usage=total)

            session.step_count += 1
            await emit("step.started", step=session.step_count)
            try:
                visible = context.build(session) if context else tuple(session.messages)
            except ContextBudgetError as exc:
                await emit("turn.failed", error="context_budget", detail=str(exc))
                return TurnResult("context_limit", error=str(exc),
                                  steps=session.step_count, usage=total)
            request = ProviderRequest(
                messages=tuple(visible),
                tools=tuple(tools),
                reasoning_level=session.reasoning_level,
                max_output_tokens=max_output_tokens,
            )
            text: list[str] = []
            calls: list[ToolCall] = []
            usage = Usage()
            done = False
            async for event in provider.stream(request):
                if stop():
                    await emit("turn.cancelled")
                    return TurnResult("cancelled", steps=session.step_count, usage=total)
                if isinstance(event, TextDelta):
                    text.append(event.text)
                    await emit("message.delta", text=event.text)
                elif isinstance(event, ToolCalls):
                    calls.extend(event.calls)
                elif isinstance(event, UsageEvent):
                    usage = event.usage
                elif isinstance(event, ProviderDone):
                    done = True
                    break

            total = Usage(
                input_tokens=total.input_tokens + usage.input_tokens,
                output_tokens=total.output_tokens + usage.output_tokens,
                cache_read_tokens=_add_optional(total.cache_read_tokens, usage.cache_read_tokens),
                cache_write_tokens=_add_optional(total.cache_write_tokens, usage.cache_write_tokens),
            )
            await emit(
                "usage.updated",
                input_tokens=total.input_tokens,
                output_tokens=total.output_tokens,
                cache_read_tokens=total.cache_read_tokens,
                cache_write_tokens=total.cache_write_tokens,
            )

            content = "".join(text)
            assistant = Message.assistant(content, tuple(calls))
            session.messages.append(assistant)
            await store.save(session)

            if not calls:
                if not done and not content:
                    await emit("turn.failed", error="empty_provider_response")
                    return TurnResult("failed", error="empty_provider_response",
                                      steps=session.step_count, usage=total)
                await emit("turn.finished", outcome="completed")
                return TurnResult("completed", text=content, steps=session.step_count, usage=total)

            for call in calls:
                started = time.monotonic()
                await emit("tool.started", tool=call.name, call_id=call.id,
                           arguments=dict(call.arguments))
                decision = policy.decide(call, session)
                if not isinstance(decision, PermissionDecision):
                    decision = PermissionDecision()
                result: ToolResult
                if not decision.allowed:
                    result = ToolResult(call.id, "Permission denied.", is_error=True,
                                        metadata={"denied": True})
                elif decision.needs_approval:
                    await emit("approval.required", tool=call.name, call_id=call.id,
                               arguments=dict(call.arguments))
                    approved = bool(approvals and await approvals.request(call, session))
                    if not approved:
                        result = ToolResult(call.id, "Approval was not granted.", is_error=True,
                                            metadata={"denied": True})
                    else:
                        result = await executor.execute(call, session)
                else:
                    result = await executor.execute(call, session)

                session.messages.append(Message.tool(call.id, result.content, call.name,
                                                     is_error=result.is_error, **result.metadata))
                await store.save(session)
                preview = result.content[:8000]
                await emit(
                    "tool.finished",
                    tool=call.name,
                    call_id=call.id,
                    arguments=dict(call.arguments),
                    result_preview=preview,
                    result_truncated=len(result.content) > len(preview),
                    duration_ms=int((time.monotonic() - started) * 1000),
                    is_error=result.is_error,
                    terminal=result.terminal,
                    outcome=result.outcome,
                    **result.display,
                )
                if result.terminal:
                    status = result.outcome or "completed"
                    await emit("turn.finished", outcome=status)
                    return TurnResult(status, text=result.content, steps=session.step_count, usage=total)
    except asyncio.CancelledError:
        await emit("turn.cancelled")
        raise
    except Exception as exc:
        await emit("turn.failed", error=type(exc).__name__)
        return TurnResult("failed", error=str(exc), steps=session.step_count, usage=total)

    await emit("turn.finished", outcome="step_limit")
    return TurnResult("step_limit", steps=session.step_count, usage=total,
                      error=f"Step limit {session.max_steps} reached.")


def _add_optional(left: int | None, right: int | None) -> int | None:
    if left is None and right is None:
        return None
    return (left or 0) + (right or 0)
