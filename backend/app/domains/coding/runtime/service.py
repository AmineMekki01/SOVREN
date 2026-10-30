"""Composition root for the coding runtime.

The chat route will construct this service when the coding-runtime flag is on.
Adapters are injectable so tests and future CLI/standalone hosts share the loop.
"""
from __future__ import annotations

from collections.abc import Sequence

from app.domains.coding.runtime.adapters.llm import ManagedLLMProvider
from app.domains.coding.runtime.interfaces import (
    ApprovalBroker, ContextBuilder, EventSink, PermissionPolicy, SessionStore, ToolExecutor,
)
from app.domains.coding.runtime.loop import run_turn
from app.domains.coding.runtime.types import CodingSession, ToolSpec, TurnResult


class CodingRuntimeService:
    def __init__(
        self,
        *,
        executor: ToolExecutor,
        policy: PermissionPolicy,
        events: EventSink,
        store: SessionStore,
        tools: Sequence[ToolSpec],
        approvals: ApprovalBroker | None = None,
        context: ContextBuilder | None = None,
    ):
        self.executor = executor
        self.policy = policy
        self.events = events
        self.store = store
        self.tools = tuple(tools)
        self.approvals = approvals
        self.context = context

    async def run_turn(self, session: CodingSession, user_message: str, **kwargs) -> TurnResult:
        provider = ManagedLLMProvider(session.model)
        return await run_turn(
            session,
            user_message,
            provider=provider,
            tools=self.tools,
            executor=self.executor,
            policy=self.policy,
            events=self.events,
            store=self.store,
            approvals=self.approvals,
            context=self.context,
            **kwargs,
        )
