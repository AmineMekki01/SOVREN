"""Bounded model-visible history for the coding runtime.

The runtime keeps the full session for audit/resume but only sends a bounded
tail. System instructions and the active user turn are never dropped. Older
turns are admitted newest-first; an active turn that alone exceeds the budget
fails closed before a provider call.
"""
from __future__ import annotations

from collections.abc import Callable

from app.domains.coding.runtime.types import CodingSession, Message, Role


class ContextBudgetError(RuntimeError):
    pass


class RuntimeContext:
    def __init__(self, *, max_input_tokens: int, history_budget: int | None = None,
                 count: Callable[[Message], int]):
        self.max_input_tokens = max_input_tokens
        self.history_budget = min(max_input_tokens, history_budget or max_input_tokens)
        self.count = count

    def build(self, session: CodingSession) -> tuple[Message, ...]:
        messages = list(session.messages)
        system = [message for message in messages if message.role is Role.SYSTEM]
        rest = [message for message in messages if message.role is not Role.SYSTEM]
        if not rest:
            return tuple(system)
        starts = [index for index, message in enumerate(rest) if message.role is Role.USER]
        active_start = starts[-1] if starts else 0
        active = rest[active_start:]
        if not _valid_turn(active):
            raise ContextBudgetError("The current tool exchange is incomplete. Retry the request.")
        selected = [_clone(message) for message in active]
        used = sum(self.count(message) for message in [*system, *selected])
        if used > self.max_input_tokens:
            raise ContextBudgetError(
                "The current coding turn is too large for the context budget. "
                "Read smaller file sections or command output."
            )
        older_budget = max(0, min(self.history_budget, self.max_input_tokens - used))
        older_used = 0
        older = []
        for position in range(len(starts) - 2, -1, -1):
            start, end = starts[position], starts[position + 1]
            turn = [_clone(message) for message in rest[start:end]]
            if not _valid_turn(turn):
                continue
            cost = sum(self.count(message) for message in turn)
            if older_used + cost > older_budget:
                break
            older = [*turn, *older]
            older_used += cost
        return tuple([*system, *older, *selected])


def _clone(message: Message) -> Message:
    return Message(
        role=message.role, content=message.content, tool_calls=message.tool_calls,
        tool_call_id=message.tool_call_id, name=message.name, metadata=message.metadata,
    )


def _valid_turn(turn: list[Message]) -> bool:
    pending: set[str] = set()
    for message in turn:
        if message.role is Role.ASSISTANT:
            for call in message.tool_calls:
                if call.id in pending:
                    return False
                pending.add(call.id)
        elif message.role is Role.TOOL:
            if message.tool_call_id not in pending:
                return False
            pending.remove(message.tool_call_id)
        elif pending:
            return False
    return not pending
