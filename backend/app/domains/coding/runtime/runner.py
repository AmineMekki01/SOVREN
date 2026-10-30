"""Composition used by the chat route for one coding turn."""
from __future__ import annotations

import asyncio
import re
import uuid
from collections.abc import Awaitable, Callable

from app.core.config import settings
from app.domains.coding.runtime.adapters.local_tools import TOOL_SPECS, WorkspaceToolExecutor
from app.domains.coding.runtime.adapters.postgres_store import PostgresSessionStore
from app.domains.coding.runtime.adapters.tokens import ManagedTokenCounter
from app.domains.coding.runtime.context import RuntimeContext
from app.domains.coding.runtime.plan import request_id
from app.domains.coding.runtime.prompt import SYSTEM_PROMPT
from app.domains.coding.runtime.service import CodingRuntimeService
from app.domains.coding.runtime.types import (
    CodingSession, Message, PermissionDecision, Role, RuntimeEvent, ToolCall, TurnResult,
)


class AllowAllPolicy:
    """Execution permissions are enforced inside the existing workspace adapter."""

    def decide(self, call: ToolCall, session: CodingSession) -> PermissionDecision:
        return PermissionDecision()


class CallbackEventSink:
    def __init__(self, callback: Callable[[RuntimeEvent], Awaitable[None]]):
        self.callback = callback

    async def emit(self, event: RuntimeEvent) -> None:
        await self.callback(event)


async def run_coding_turn(
    *,
    tenant_id,
    user_id,
    conversation_id,
    workspace_id,
    agent_slug: str,
    repository: str,
    model: str,
    reasoning_level: str | None,
    user_message: str,
    emit: Callable[[RuntimeEvent], Awaitable[None]],
    cancelled: asyncio.Event | None = None,
    max_steps: int = 40,
) -> TurnResult:
    store = PostgresSessionStore()
    session = await store.load_by_conversation(conversation_id)
    if session is None:
        session = CodingSession(
            id=str(uuid.uuid4()), repository=repository, model=model,
            reasoning_level=reasoning_level, max_steps=max_steps,
            metadata={"workflow": "auto", "workspace_id": str(workspace_id),
                      "conversation_id": str(conversation_id), "agent_slug": agent_slug},
        )
        session = await store.create(
            session, tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id,
            workspace_id=workspace_id, agent_slug=agent_slug,
        )
    else:
        session.model = model
        session.reasoning_level = reasoning_level
        session.repository = repository
        session.max_steps = max_steps

    # The runtime system prompt is code-owned. Refresh it on every turn so an
    # existing conversation picks up selector and verification corrections.
    session.messages = [message for message in session.messages if message.role is not Role.SYSTEM]
    session.messages.insert(0, Message(Role.SYSTEM, SYSTEM_PROMPT))
    session.metadata["request_id"] = request_id(user_message)
    session.metadata["visual_task"] = bool(re.search(
        r"\b(layout|spacing|padding|margin|size|style|styling|color|font|chip|filter|responsive|"
        r"screenshot|visual|design|align|width|height|wrap|overflow|clipped)\b",
        user_message, re.I,
    ))

    from app.domains.agents.runtime.catalogue import get_entry
    entry = get_entry(model)
    max_input = max(8_000, (entry.context_window if entry else 128_000) - 32_768)
    session.max_input_tokens = max_input
    context = RuntimeContext(
        max_input_tokens=max_input, history_budget=min(max_input, settings.coding_history_max_tokens),
        count=ManagedTokenCounter(model),
    )
    service = CodingRuntimeService(
        executor=WorkspaceToolExecutor(),
        policy=AllowAllPolicy(),
        events=CallbackEventSink(emit),
        store=store,
        tools=TOOL_SPECS,
        context=context,
    )
    return await service.run_turn(session, user_message, cancelled=cancelled)
