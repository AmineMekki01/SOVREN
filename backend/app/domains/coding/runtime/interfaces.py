"""Narrow protocols implemented by runtime adapters."""
from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol

from .types import (
    CodingSession, PermissionDecision, ProviderEvent, ProviderRequest,
    RuntimeEvent, ToolCall, ToolResult,
)


class Provider(Protocol):
    def stream(self, request: ProviderRequest) -> AsyncIterator[ProviderEvent]:
        """Yield text/tool/usage events for one model turn."""
        ...


class ToolExecutor(Protocol):
    async def execute(self, call: ToolCall, session: CodingSession) -> ToolResult:
        ...


class PermissionPolicy(Protocol):
    def decide(self, call: ToolCall, session: CodingSession) -> PermissionDecision:
        ...


class ApprovalBroker(Protocol):
    async def request(self, call: ToolCall, session: CodingSession) -> bool:
        """Return True only for an explicit current approval."""
        ...


class ContextBuilder(Protocol):
    def build(self, session: CodingSession) -> tuple:
        """Return the bounded model-visible messages for the next call."""
        ...


class EventSink(Protocol):
    async def emit(self, event: RuntimeEvent) -> None:
        ...


class SessionStore(Protocol):
    async def save(self, session: CodingSession) -> None:
        ...

    async def append_event(self, session_id: str, event: RuntimeEvent) -> None:
        ...

