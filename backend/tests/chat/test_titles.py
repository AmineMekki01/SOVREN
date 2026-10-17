"""Tests for titles service."""

import asyncio

import pytest

from app.domains.chat.services.titles import (
    _truncate, ensure_conversation_title, generate_title, start_title_generation,
)



def test_truncate_short():
    assert _truncate("hello") == "hello"


def test_truncate_long():
    text = "a" * 100
    result = _truncate(text, limit=60)
    assert len(result) == 60
    assert result.endswith("…")


def test_truncate_collapses_whitespace():
    assert _truncate("hello    world") == "hello world"


async def test_generate_title_no_api_key(monkeypatch):
    """Must check the key DEFAULT_MODEL actually needs. A deployment running
    only Mistral (no OpenAI key at all) is a real, targeted customer profile,
    not an edge case -- it must still get real titles."""
    monkeypatch.setattr("app.domains.chat.services.titles.is_available", lambda entry: False)
    title = await generate_title("What is the vacation policy?")
    assert "vacation" in title.lower()


async def test_generate_title_with_llm(monkeypatch):
    monkeypatch.setattr("app.domains.chat.services.titles.is_available", lambda entry: True)

    class FakeLLM:
        async def ainvoke(self, messages, **kwargs):
            class Resp:
                content = "Vacation Policy Inquiry"
            return Resp()

    monkeypatch.setattr("app.domains.chat.services.titles.get_chat_model", lambda model, **kw: FakeLLM())
    title = await generate_title("What is the vacation policy?")
    assert title == "Vacation Policy Inquiry"


async def test_generate_title_llm_failure(monkeypatch):
    monkeypatch.setattr("app.domains.chat.services.titles.is_available", lambda entry: True)

    class FakeLLM:
        async def ainvoke(self, messages, **kwargs):
            raise RuntimeError("LLM error")

    monkeypatch.setattr("app.domains.chat.services.titles.get_chat_model", lambda model, **kw: FakeLLM())
    title = await generate_title("What is the vacation policy?")
    assert "vacation" in title.lower()


@pytest.mark.parametrize("rename", [None, "My custom title"])
async def test_background_title_preserves_renames_and_turn_identity(
    session_factory, create_test_user, monkeypatch, rename,
):
    from app.core.execution_context import (
        ExecutionContext, current_context, reset_execution_context, set_execution_context,
    )
    from app.core.tenant_context import get_current_tenant
    from app.models import Conversation

    user = await create_test_user("title-background@example.com", "password")
    async with session_factory() as session:
        convo = Conversation(user_id=user.id)
        session.add(convo)
        await session.commit()
        conversation_id = convo.id

    started = asyncio.Event()
    release = asyncio.Event()
    parent = ExecutionContext(
        tenant_id=str(get_current_tenant()), user_id=str(user.id),
        conversation_id=str(conversation_id), message_id="message-identity", tracing_mode="masked",
    )

    async def slow_title(_content):
        ctx = current_context()
        assert ctx.tenant_id == parent.tenant_id
        assert ctx.user_id == parent.user_id
        assert ctx.message_id == parent.message_id
        assert ctx.tracing_mode == "masked"
        assert ctx.usage is not parent.usage
        assert ctx.cancel is not parent.cancel
        started.set()
        await release.wait()
        assert not ctx.cancel.cancelled
        return "Generated title"

    monkeypatch.setattr("app.domains.chat.services.titles.generate_title", slow_title)
    token = set_execution_context(parent)
    task = start_title_generation(conversation_id, "first question")
    reset_execution_context(token)
    try:
        await asyncio.wait_for(started.wait(), timeout=5)
        parent.cancel.cancel()
        async with session_factory() as session:
            assert await ensure_conversation_title(session, conversation_id, "first question") == "first question"
            if rename:
                convo = await session.get(Conversation, conversation_id)
                convo.title = rename
            await session.commit()
    finally:
        release.set()
        await task

    async with session_factory() as session:
        convo = await session.get(Conversation, conversation_id)
        assert convo.title == (rename or "Generated title")
