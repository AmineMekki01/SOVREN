"""Managed catalogue model adapter for the coding runtime."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from app.core.execution_context import record_usage_from_context
from app.domains.agents.runtime.llm import get_chat_model
from app.domains.coding.runtime.types import (
    Message, ProviderDone, ProviderRequest, Role, TextDelta, ToolCall,
    ToolCalls, Usage, UsageEvent,
)
from app.domains.usage.services.token_details import token_details


class ManagedLLMProvider:
    """One catalogue model; reasoning level is passed to the managed adapter."""

    def __init__(self, model_id: str, *, temperature: float = 0.0):
        self.model_id = model_id
        self.temperature = temperature

    async def stream(self, request: ProviderRequest):
        model_kwargs = {}
        if request.reasoning_level:
            model_kwargs["reasoning_effort"] = request.reasoning_level
        llm = get_chat_model(self.model_id, temperature=self.temperature, **model_kwargs)
        bound = llm.bind_tools([_tool_schema(tool) for tool in request.tools]) if request.tools else llm
        response = await bound.ainvoke([_to_langchain(message) for message in request.messages])
        text = _text(response.content)
        if text:
            yield TextDelta(text)
        calls = tuple(
            ToolCall(str(call.get("id") or f"call-{index}"), str(call.get("name") or ""),
                     dict(call.get("args") or {}))
            for index, call in enumerate(getattr(response, "tool_calls", None) or [])
        )
        if calls:
            yield ToolCalls(calls)
        usage = _usage(response)
        if usage is not None:
            yield UsageEvent(usage)
            try:
                record_usage_from_context(response, self.model_id, operation="coding_agent_completion")
            except Exception:
                pass
        yield ProviderDone()


def _tool_schema(tool) -> dict:
    return {"type": "function", "function": {
        "name": tool.name, "description": tool.description,
        "parameters": dict(tool.parameters),
    }}


def _to_langchain(message: Message):
    if message.role is Role.SYSTEM:
        return SystemMessage(content=message.content)
    if message.role is Role.USER:
        return HumanMessage(content=message.content)
    if message.role is Role.TOOL:
        return ToolMessage(content=message.content, tool_call_id=message.tool_call_id or "",
                           name=message.name)
    return AIMessage(content=message.content, tool_calls=[
        {"id": call.id, "name": call.name, "args": dict(call.arguments)}
        for call in message.tool_calls
    ])


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            str(part.get("text", "")) if isinstance(part, Mapping) else str(part)
            for part in content
        )
    return str(content or "")


def _usage(response) -> Usage | None:
    raw = getattr(response, "usage_metadata", None)
    if not raw:
        metadata = getattr(response, "response_metadata", None)
        raw = metadata.get("usage") if isinstance(metadata, Mapping) else None
    if not raw:
        return None
    try:
        details = token_details(raw)
    except (TypeError, ValueError):
        return None
    return Usage(
        input_tokens=details.get("input_tokens", 0),
        output_tokens=details.get("output_tokens", 0),
        cache_read_tokens=details.get("cache_read_tokens"),
        cache_write_tokens=details.get("cache_write_tokens"),
    )
