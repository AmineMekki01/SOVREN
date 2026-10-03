"""A bug in token-usage recording silently undercounts billing with no
alerting if it logs at debug -- these two call sites must surface at warning
or above (see app.domains.agents.graph.builder)."""

import asyncio
from types import SimpleNamespace

from app.domains.agents import background as background_module
from app.domains.agents.graph import builder as graph_module
from app.core.execution_context import (
    ExecutionContext,
    record_usage_from_context,
    reset_execution_context,
    set_execution_context,
)
from app.domains.agents.graph.builder import _extract_and_record_tokens


def test_extract_and_record_tokens_is_a_noop_outside_a_turn(caplog):
    response = SimpleNamespace(usage_metadata={"input_tokens": 5, "output_tokens": 3})

    with caplog.at_level("WARNING", logger="app.domains.agents.graph.builder"):
        _extract_and_record_tokens(response, "chat", "gpt-4", None)

    assert not caplog.records


def test_record_usage_from_context_failure_logs_at_warning_not_debug(caplog):
    token = set_execution_context(ExecutionContext(user_id="u1", conversation_id="c1", agent_slug="chat"))
    try:
        response = SimpleNamespace(usage_metadata=42)

        with caplog.at_level("WARNING", logger="app.core.execution_context"):
            record_usage_from_context(response, "gpt-4")
    finally:
        reset_execution_context(token)

    assert any(
        record.levelname == "WARNING" and "Could not extract/record token usage for internal call" in record.message
        for record in caplog.records
    )


def test_extract_and_record_tokens_forwards_agent_identity(monkeypatch):
    recorded = {}

    def fake_record_usage(response, model_name, **kwargs):
        recorded.update(response=response, model=model_name, **kwargs)

    monkeypatch.setattr(graph_module, "record_usage_from_context", fake_record_usage)
    response = SimpleNamespace(usage_metadata={"input_tokens": 5, "output_tokens": 3})
    state = {"user_id": "u1", "conversation_id": "c1"}

    _extract_and_record_tokens(response, "chat", "gpt-4", state)

    assert recorded == {
        "response": response,
        "model": "gpt-4",
        "agent_slug": "chat",
        "operation": "agent_completion",
        "user_id": "u1",
        "conversation_id": "c1",
    }


async def test_record_usage_from_context_holds_a_reference_via_spawn_background(monkeypatch):
    recorded = {}

    async def fake_record_token_usage(**kwargs):
        recorded.update(kwargs)

    monkeypatch.setattr("app.domains.usage.services.token_tracker.record_usage", fake_record_token_usage)

    token = set_execution_context(ExecutionContext(user_id="u1", conversation_id="c1", agent_slug="chat"))
    try:
        response = SimpleNamespace(usage_metadata={"input_tokens": 7, "output_tokens": 2})

        before = set(background_module._BACKGROUND_TASKS)
        record_usage_from_context(response, "gpt-4")
        new_tasks = background_module._BACKGROUND_TASKS - before
        assert len(new_tasks) == 1

        await asyncio.gather(*new_tasks)
    finally:
        reset_execution_context(token)

    assert recorded == {
        "user_id": "u1", "agent_slug": "chat", "model": "gpt-4",
        "input_tokens": 7, "output_tokens": 2, "conversation_id": "c1",
        "operation": "llm_call",
    }
