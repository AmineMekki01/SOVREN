"""Pure coding-runtime types and protocol boundaries.

The core loop must stay independent of FastAPI, SQLAlchemy, settings and the
desktop bridge. Adapters in the parent package provide those concerns.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Mapping


class Role(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Message:
    role: Role
    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None
    name: str | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def user(cls, content: str, **metadata: Any) -> "Message":
        return cls(Role.USER, content, metadata=metadata)

    @classmethod
    def assistant(cls, content: str, tool_calls: tuple[ToolCall, ...] = (), **metadata: Any) -> "Message":
        return cls(Role.ASSISTANT, content, tool_calls=tool_calls, metadata=metadata)

    @classmethod
    def tool(cls, call_id: str, content: str, name: str | None = None, **metadata: Any) -> "Message":
        return cls(Role.TOOL, content, tool_call_id=call_id, name=name, metadata=metadata)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    content: str
    is_error: bool = False
    terminal: bool = False
    outcome: str | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)
    # UI/event-only evidence (for example a consented screenshot). Never sent
    # to the model as part of the tool result text.
    display: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int | None = None
    cache_write_tokens: int | None = None


@dataclass
class CodingSession:
    id: str
    repository: str
    model: str
    reasoning_level: str | None
    messages: list[Message] = field(default_factory=list)
    step_count: int = 0
    max_steps: int = 40
    max_input_tokens: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ProviderRequest:
    messages: tuple[Message, ...]
    tools: tuple[ToolSpec, ...]
    reasoning_level: str | None = None
    max_output_tokens: int | None = None


class ProviderEvent:
    """Marker base for streamed provider events."""


@dataclass(frozen=True)
class TextDelta(ProviderEvent):
    text: str


@dataclass(frozen=True)
class ToolCalls(ProviderEvent):
    calls: tuple[ToolCall, ...]


@dataclass(frozen=True)
class UsageEvent(ProviderEvent):
    usage: Usage


@dataclass(frozen=True)
class ProviderDone(ProviderEvent):
    pass


@dataclass(frozen=True)
class RuntimeEvent:
    kind: str
    payload: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PermissionDecision:
    allowed: bool = True
    needs_approval: bool = False


@dataclass(frozen=True)
class TurnResult:
    status: str
    text: str = ""
    usage: Usage = field(default_factory=Usage)
    steps: int = 0
    error: str | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)
