"""Rolling history summary: folds messages that aged out of the verbatim
window into a running summary instead of discarding them.

trim_history keeps only the tail of a conversation that fits the token
budget. Without this, a long conversation both costs a lot per turn (up to
the whole context window, resent every turn) AND forgets everything before
the recent tail the moment it falls out of budget.
"""

import uuid
from contextlib import asynccontextmanager

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.domains.agents.runtime.catalogue import DEFAULT_MODEL, is_premium_model
from app.domains.chat.services import history_summary
from app.domains.chat.services.history_summary import FULL_REBUILD_EVERY, maintain_history_summary


@pytest.fixture(autouse=True)
def _use_test_db(session_factory, monkeypatch):
    """history_summary opens its own session rather than depending on request
    scope (a fold can happen mid-stream, outside any request's DB session), so
    it must be pointed at the SQLite test engine explicitly like token_tracker
    already is."""
    monkeypatch.setattr(history_summary, "tenant_scoped_session", session_factory)


def _messages(n: int) -> list:
    out = []
    for i in range(n):
        out.append(HumanMessage(content=f"user message {i}"))
        out.append(AIMessage(content=f"assistant reply {i}"))
    return out


@pytest.fixture
async def a_conversation(session_factory):
    from app.core.security import hash_password
    from app.models import Conversation, User

    async with session_factory() as session:
        user = User(email="summary@example.com", password_hash=hash_password("x"))
        session.add(user)
        await session.flush()
        convo = Conversation(id=uuid.uuid4(), user_id=user.id)
        session.add(convo)
        await session.commit()
        await session.refresh(convo)
        return convo.id


@pytest.mark.asyncio
async def test_nothing_to_summarize_when_everything_fits(a_conversation, monkeypatch):
    """The common case: a short conversation costs nothing extra -- no LLM
    call, no DB write."""
    called = False

    def fake_get_chat_model(*a, **k):
        nonlocal called
        called = True
        raise AssertionError("should not be called when nothing has aged out")

    monkeypatch.setattr("app.domains.chat.services.history_summary.get_chat_model", fake_get_chat_model)

    all_msgs = _messages(3)
    summary = await maintain_history_summary(a_conversation, all_msgs, all_msgs)

    assert summary is None
    assert not called


@pytest.mark.asyncio
async def test_first_fold_summarizes_the_overflow(a_conversation, session_factory, monkeypatch):
    class FakeLLM:
        async def ainvoke(self, messages):
            class Resp:
                content = "SUMMARY: earlier discussion about onboarding."
            return Resp()

    monkeypatch.setattr("app.domains.chat.services.history_summary.get_chat_model", lambda *a, **k: FakeLLM())

    all_msgs = _messages(10)
    recent = all_msgs[-4:]
    summary = await maintain_history_summary(a_conversation, all_msgs, recent)

    assert summary == "SUMMARY: earlier discussion about onboarding."

    from app.models import Conversation

    async with session_factory() as session:
        convo = await session.get(Conversation, a_conversation)
        assert convo.history_summary == summary
        assert convo.history_summary_message_count == len(all_msgs) - len(recent)
        assert convo.history_summary_fold_count == 1


@pytest.mark.asyncio
async def test_repeated_call_with_no_new_overflow_does_not_refold(a_conversation, monkeypatch):
    """Nothing new aged out since the last fold -> return the stored summary,
    do not call the LLM again."""
    calls = []

    class FakeLLM:
        async def ainvoke(self, messages):
            calls.append(messages)
            class Resp:
                content = "first summary"
            return Resp()

    monkeypatch.setattr("app.domains.chat.services.history_summary.get_chat_model", lambda *a, **k: FakeLLM())

    all_msgs = _messages(10)
    recent = all_msgs[-4:]
    await maintain_history_summary(a_conversation, all_msgs, recent)
    assert len(calls) == 1

    summary = await maintain_history_summary(a_conversation, all_msgs, recent)
    assert summary == "first summary"
    assert len(calls) == 1, "must not re-summarize when the cutoff hasn't moved"


@pytest.mark.asyncio
async def test_second_fold_summarizes_only_the_new_delta(a_conversation, monkeypatch):
    """Cost must not grow with total conversation length. Each fold after the
    first should see the previous summary plus only the NEWLY displaced
    messages, not the whole conversation -- otherwise the summarization call
    itself reproduces the cost problem it exists to solve."""
    seen_prompts = []

    class FakeLLM:
        async def ainvoke(self, messages):
            seen_prompts.append(messages[-1].content)
            class Resp:
                content = f"summary after {len(seen_prompts)} folds"
            return Resp()

    monkeypatch.setattr("app.domains.chat.services.history_summary.get_chat_model", lambda *a, **k: FakeLLM())

    all_msgs = _messages(20)
    await maintain_history_summary(a_conversation, all_msgs[:16], all_msgs[12:16])
    await maintain_history_summary(a_conversation, all_msgs, all_msgs[-4:])

    assert "message 0\n" not in seen_prompts[1] or "user message 0" not in seen_prompts[1], (
        "second fold's prompt should not contain the earliest messages verbatim"
    )
    assert len(seen_prompts) == 2


@pytest.mark.asyncio
async def test_every_tenth_fold_rebuilds_from_the_full_prefix(a_conversation, session_factory, monkeypatch):
    """Incremental folding (summary-of-a-summary) drifts over many folds.
    Every FULL_REBUILD_EVERYth fold uses the complete prefix instead, to
    bound that drift."""
    from app.models import Conversation

    async with session_factory() as session:
        convo = await session.get(Conversation, a_conversation)
        convo.history_summary = "stale drifting summary"
        convo.history_summary_message_count = 4
        convo.history_summary_fold_count = FULL_REBUILD_EVERY - 1
        await session.commit()

    seen_prompts = []

    class FakeLLM:
        async def ainvoke(self, messages):
            seen_prompts.append(messages[-1].content)
            class Resp:
                content = "rebuilt summary"
            return Resp()

    monkeypatch.setattr("app.domains.chat.services.history_summary.get_chat_model", lambda *a, **k: FakeLLM())

    all_msgs = _messages(10)
    await maintain_history_summary(a_conversation, all_msgs, all_msgs[-4:])

    assert "stale drifting summary" not in seen_prompts[0], "a rebuild must not reuse the old summary text"
    assert "user message 0" in seen_prompts[0], "a rebuild must see the full prefix from the start"


@pytest.mark.asyncio
async def test_llm_failure_keeps_the_previous_summary(a_conversation, session_factory, monkeypatch):
    """Never let summarization break a chat turn, and never let a transient
    failure erase memory that was already captured."""
    from app.models import Conversation

    async with session_factory() as session:
        convo = await session.get(Conversation, a_conversation)
        convo.history_summary = "existing good summary"
        convo.history_summary_message_count = 4
        await session.commit()

    class FailingLLM:
        async def ainvoke(self, messages):
            raise RuntimeError("provider down")

    monkeypatch.setattr("app.domains.chat.services.history_summary.get_chat_model", lambda *a, **k: FailingLLM())

    all_msgs = _messages(10)
    summary = await maintain_history_summary(a_conversation, all_msgs, all_msgs[-4:])

    assert summary == "existing good summary"


@pytest.mark.asyncio
async def test_uses_the_included_default_model(a_conversation, monkeypatch):
    """Must never be a premium model -- this runs on every turn of every long
    conversation, so metering it against the seat allowance would burn budget
    on bookkeeping rather than on what the user actually asked for."""
    seen_models = []

    def fake_get_chat_model(model, **kw):
        seen_models.append(model)
        class FakeLLM:
            async def ainvoke(self, messages):
                class Resp:
                    content = "ok"
                return Resp()
        return FakeLLM()

    monkeypatch.setattr("app.domains.chat.services.history_summary.get_chat_model", fake_get_chat_model)

    all_msgs = _messages(10)
    await maintain_history_summary(a_conversation, all_msgs, all_msgs[-4:])

    assert seen_models == [DEFAULT_MODEL]
    assert not is_premium_model(DEFAULT_MODEL)


@pytest.mark.asyncio
async def test_unknown_conversation_returns_none(monkeypatch):
    monkeypatch.setattr(
        "app.domains.chat.services.history_summary.get_chat_model",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not be called")),
    )
    all_msgs = _messages(10)
    summary = await maintain_history_summary(uuid.uuid4(), all_msgs, all_msgs[-4:])
    assert summary is None


async def test_summary_provider_call_holds_no_database_session(
    a_conversation, session_factory, monkeypatch,
):
    active = 0

    @asynccontextmanager
    async def tracked_session():
        nonlocal active
        async with session_factory() as session:
            active += 1
            try:
                yield session
            finally:
                active -= 1

    async def summarize(*args):
        assert active == 0, "summary generation must release the DB session"
        return "new summary"

    monkeypatch.setattr(history_summary, "tenant_scoped_session", tracked_session)
    monkeypatch.setattr(history_summary, "_summarize", summarize)
    messages = _messages(10)
    assert await maintain_history_summary(a_conversation, messages, messages[-4:]) == "new summary"


async def test_stale_fold_cannot_overwrite_a_concurrent_summary(
    a_conversation, session_factory, monkeypatch,
):
    from app.models import Conversation

    async def summarize(*args):
        # Another request completes a newer fold while our provider is running.
        async with session_factory() as session:
            convo = await session.get(Conversation, a_conversation)
            convo.history_summary = "newer summary"
            convo.history_summary_message_count = 18
            convo.history_summary_fold_count = 2
            await session.commit()
        return "stale summary"

    monkeypatch.setattr(history_summary, "_summarize", summarize)
    messages = _messages(10)
    assert await maintain_history_summary(a_conversation, messages, messages[-4:]) == "newer summary"
    async with session_factory() as session:
        convo = await session.get(Conversation, a_conversation)
        assert convo.history_summary == "newer summary"
        assert convo.history_summary_message_count == 18
        assert convo.history_summary_fold_count == 2
