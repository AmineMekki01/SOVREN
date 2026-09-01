"""A bug in token-usage recording silently undercounts billing with no
alerting if it logs at debug -- these two call sites must surface at warning
or above (see app.domains.agents.graph)."""

import asyncio
from types import SimpleNamespace

from app.domains.agents import background as background_module
from app.domains.agents import graph as graph_module
from app.domains.agents import usage_context as usage_context_module
from app.domains.agents.graph import _extract_and_record_tokens
from app.domains.agents.usage_context import (
    record_usage_from_context,
    reset_workflow_usage_context,
    set_workflow_usage_context,
)


def test_extract_and_record_tokens_failure_logs_at_warning_not_debug(caplog):
    response = SimpleNamespace(usage_metadata={"input_tokens": 5, "output_tokens": 3})

    with caplog.at_level("WARNING", logger="app.domains.agents.graph"):
        _extract_and_record_tokens(response, "chat", "gpt-4", None)

    assert any(
        record.levelname == "WARNING" and "Could not extract/record token usage" in record.message
        for record in caplog.records
    )


def test_record_usage_from_context_failure_logs_at_warning_not_debug(caplog):
    token = set_workflow_usage_context(user_id="u1", conversation_id="c1", agent_slug="chat")
    try:
        response = SimpleNamespace(usage_metadata=42)

        with caplog.at_level("WARNING", logger="app.domains.agents.graph"):
            record_usage_from_context(response, "gpt-4")
    finally:
        reset_workflow_usage_context(token)

    assert any(
        record.levelname == "WARNING" and "Could not extract/record token usage for internal call" in record.message
        for record in caplog.records
    )


async def test_extract_and_record_tokens_holds_a_reference_via_spawn_background(monkeypatch):
    """A bare asyncio.create_task(...) with no reference held can be
    garbage-collected before it completes (per asyncio's own docs) -- these
    tasks feed TokenUsage rows that drive tenant credit billing, so a GC'd
    task here is a silent billing-accuracy gap. Must go through
    spawn_background, which holds it in _BACKGROUND_TASKS until done."""
    recorded = {}

    async def fake_record_token_usage(**kwargs):
        recorded.update(kwargs)

    monkeypatch.setattr(graph_module, "_record_token_usage", fake_record_token_usage)

    response = SimpleNamespace(usage_metadata={"input_tokens": 5, "output_tokens": 3})
    state = {"user_id": "u1", "conversation_id": "c1"}

    before = set(background_module._BACKGROUND_TASKS)
    _extract_and_record_tokens(response, "chat", "gpt-4", state)
    new_tasks = background_module._BACKGROUND_TASKS - before
    assert len(new_tasks) == 1

    await asyncio.gather(*new_tasks)
    assert recorded == {
        "user_id": "u1", "agent_slug": "chat", "model": "gpt-4",
        "input_tokens": 5, "output_tokens": 3, "conversation_id": "c1",
    }


async def test_record_usage_from_context_holds_a_reference_via_spawn_background(monkeypatch):
    recorded = {}

    async def fake_record_token_usage(**kwargs):
        recorded.update(kwargs)

    monkeypatch.setattr(usage_context_module, "_record_token_usage", fake_record_token_usage)

    token = set_workflow_usage_context(user_id="u1", conversation_id="c1", agent_slug="chat")
    try:
        response = SimpleNamespace(usage_metadata={"input_tokens": 7, "output_tokens": 2})

        before = set(background_module._BACKGROUND_TASKS)
        record_usage_from_context(response, "gpt-4")
        new_tasks = background_module._BACKGROUND_TASKS - before
        assert len(new_tasks) == 1

        await asyncio.gather(*new_tasks)
    finally:
        reset_workflow_usage_context(token)

    assert recorded == {
        "user_id": "u1", "agent_slug": "chat", "model": "gpt-4",
        "input_tokens": 7, "output_tokens": 2, "conversation_id": "c1",
    }
