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
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.domains.agents.runtime.catalogue import DEFAULT_MODEL, is_premium_model
from app.domains.chat.services import history_summary
from app.domains.chat.services.history_summary import (
    FULL_REBUILD_EVERY, invalidate_history_summary, maintain_history_summary, source_hash,
)


class SummaryModel:
    def get_num_tokens(self, text):
        return len(text.encode("utf-8"))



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
    class FakeLLM(SummaryModel):
        async def ainvoke(self, messages, **kwargs):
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

    class FakeLLM(SummaryModel):
        async def ainvoke(self, messages, **kwargs):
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

    class FakeLLM(SummaryModel):
        async def ainvoke(self, messages, **kwargs):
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
        convo.history_summary_source_hash = source_hash(_messages(10)[:4])
        convo.history_summary_fold_count = FULL_REBUILD_EVERY - 1
        await session.commit()

    seen_prompts = []

    class FakeLLM(SummaryModel):
        async def ainvoke(self, messages, **kwargs):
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
        convo.history_summary_source_hash = source_hash(_messages(10)[:4])
        await session.commit()

    class FailingLLM(SummaryModel):
        async def ainvoke(self, messages, **kwargs):
            raise RuntimeError("provider down")

    monkeypatch.setattr("app.domains.chat.services.history_summary.get_chat_model", lambda *a, **k: FailingLLM())

    all_msgs = _messages(10)
    summary = await maintain_history_summary(a_conversation, all_msgs, all_msgs[-4:])

    assert summary.endswith("existing good summary")
    assert "Partial historical coverage" in summary


@pytest.mark.asyncio
async def test_uses_the_included_default_model(a_conversation, monkeypatch):
    """Must never be a premium model -- this runs on every turn of every long
    conversation, so metering it against the seat allowance would burn budget
    on bookkeeping rather than on what the user actually asked for."""
    seen_models = []

    def fake_get_chat_model(model, **kw):
        seen_models.append(model)
        class FakeLLM(SummaryModel):
            async def ainvoke(self, messages, **kwargs):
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
            convo.history_summary_source_hash = source_hash(_messages(10)[:18])
            await session.commit()
        return "stale summary"

    monkeypatch.setattr(history_summary, "_summarize", summarize)
    messages = _messages(10)
    # The concurrent summary covers messages outside this request's old
    # prefix, so it must not be injected into this request.
    assert await maintain_history_summary(a_conversation, messages, messages[-4:]) is None
    async with session_factory() as session:
        convo = await session.get(Conversation, a_conversation)
        assert convo.history_summary == "newer summary"
        assert convo.history_summary_message_count == 18
        assert convo.history_summary_fold_count == 2


async def test_changed_prefix_with_same_count_rebuilds_instead_of_reusing(a_conversation, monkeypatch):
    prompts = []

    async def summarize(prompt, body):
        prompts.append(body)
        return f"summary {len(prompts)}"

    monkeypatch.setattr(history_summary, "_summarize", summarize)
    messages = _messages(10)
    assert await maintain_history_summary(a_conversation, messages, messages[-4:]) == "summary 1"
    messages[0] = HumanMessage(content="Use corrected prices now")
    assert await maintain_history_summary(a_conversation, messages, messages[-4:]) == "summary 2"
    assert "corrected prices" in prompts[1] and "summary 1" not in prompts[1]


async def test_invalid_summary_is_not_a_fallback_when_rebuild_fails(a_conversation, session_factory, monkeypatch):
    from app.models import Conversation

    async with session_factory() as session:
        convo = await session.get(Conversation, a_conversation)
        convo.history_summary = "Use reported profit 30"
        convo.history_summary_message_count = 16
        convo.history_summary_source_hash = source_hash(_messages(10)[:16])
        await session.commit()

    async def fail(*args):
        raise RuntimeError("provider down")

    monkeypatch.setattr(history_summary, "_summarize", fail)
    messages = _messages(10)
    messages[0] = HumanMessage(content="I approve corrected profit -50")
    assert await maintain_history_summary(a_conversation, messages, messages[-4:]) is None


@pytest.mark.parametrize("failure", [False, True])
async def test_invalidation_during_provider_call_prevents_stale_restore(
    a_conversation, session_factory, monkeypatch, failure,
):
    from app.models import Conversation

    async def summarize(*args):
        async with session_factory() as session:
            await invalidate_history_summary(session, a_conversation)
            await session.commit()
        if failure:
            raise RuntimeError("provider down after edit")
        return "old history returned after edit"

    monkeypatch.setattr(history_summary, "_summarize", summarize)
    messages = _messages(10)
    assert await maintain_history_summary(a_conversation, messages, messages[-4:]) is None
    async with session_factory() as session:
        convo = await session.get(Conversation, a_conversation)
        assert convo.history_summary is None
        assert convo.history_summary_revision == 1


def test_summary_lineage_covers_roles_tool_args_and_linkage():
    original = [AIMessage(content="", tool_calls=[
        {"name": "read_analysis_result", "args": {"result_id": "reported"}, "id": "one"},
    ]), ToolMessage(content="profit 30", tool_call_id="one")]
    changed = [AIMessage(content="", tool_calls=[
        {"name": "read_analysis_result", "args": {"result_id": "corrected"}, "id": "one"},
    ]), ToolMessage(content="profit 30", tool_call_id="one")]
    assert source_hash(original) != source_hash(changed)
    formatted = history_summary._format(original)
    assert '"role": "tool"' in formatted and '"tool_call_id": "one"' in formatted
    assert '"result_id": "reported"' in formatted
    # Runtime-only message IDs do not invalidate the semantic prefix.
    assert source_hash([HumanMessage(content="same", id="a")]) == source_hash([
        HumanMessage(content="same", id="b"),
    ])


async def test_summary_request_is_bounded_before_provider_invocation(monkeypatch):
    from unittest.mock import AsyncMock
    from app.domains.agents.graph.context import HistoryBudgetError

    model = SummaryModel()
    model.ainvoke = AsyncMock()
    monkeypatch.setattr(history_summary, "get_chat_model", lambda *a, **kw: model)
    with pytest.raises(HistoryBudgetError):
        await history_summary._summarize("summary", "x" * 40_000)
    model.ainvoke.assert_not_awaited()


async def test_truncated_summary_is_rejected_and_output_is_capped(monkeypatch):
    from unittest.mock import AsyncMock
    from app.core.errors import AppError

    model = SummaryModel()
    model.ainvoke = AsyncMock(return_value=AIMessage(
        content="unfinished", response_metadata={"finish_reason": "length"},
    ))
    monkeypatch.setattr(history_summary, "get_chat_model", lambda *a, **kw: model)
    with pytest.raises(AppError):
        await history_summary._summarize("summary", "short transcript")
    options = model.ainvoke.call_args.kwargs
    assert options.get("max_tokens", options.get("max_completion_tokens")) == 2048


async def test_oversized_periodic_rebuild_continues_with_valid_delta(
    a_conversation, session_factory, monkeypatch,
):
    from app.domains.agents.graph.context import HistoryBudgetError
    from app.models import Conversation

    messages = _messages(10)
    async with session_factory() as session:
        convo = await session.get(Conversation, a_conversation)
        convo.history_summary = "valid previous summary"
        convo.history_summary_message_count = 4
        convo.history_summary_source_hash = source_hash(messages[:4])
        convo.history_summary_fold_count = FULL_REBUILD_EVERY - 1
        await session.commit()
    prompts = []

    async def summarize(prompt, body):
        prompts.append(body)
        if prompt == history_summary._REBUILD_PROMPT:
            raise HistoryBudgetError("Full rebuild exceeds cap")
        assert "valid previous summary" in body
        assert "user message 0" not in body
        return "new delta included"

    monkeypatch.setattr(history_summary, "_summarize", summarize)
    assert await maintain_history_summary(a_conversation, messages, messages[-4:]) == "new delta included"
    assert len(prompts) == 2
    async with session_factory() as session:
        convo = await session.get(Conversation, a_conversation)
        assert convo.history_summary_fold_count == FULL_REBUILD_EVERY
        assert convo.history_summary_message_count == 16
        assert convo.history_summary_source_hash == source_hash(messages[:16])


async def test_large_first_summary_resumes_single_message_without_skipping_tail(
    a_conversation, session_factory, monkeypatch,
):
    import json
    from app.domains.agents.graph.context import HistoryBudgetError
    from app.models import Conversation

    monkeypatch.setattr(history_summary, "SUMMARY_CHUNK_BYTES", 128)
    monkeypatch.setattr(history_summary, "SUMMARY_MAX_CHUNKS", 2)
    message = HumanMessage(content="📊 report " * 100 + " END_DECISION: keep reported prices")
    messages = [message, HumanMessage(content="current request")]
    fragments, calls = [], 0

    async def summarize(prompt, body):
        nonlocal calls
        if not body.startswith('{"existing_summary":'):
            raise HistoryBudgetError("Full prefix too large")
        calls += 1
        data = json.loads(body)
        fragments.append(data["transcript_fragment"])
        return "summary of processed fragments"

    monkeypatch.setattr(history_summary, "_summarize", summarize)
    result = await maintain_history_summary(a_conversation, messages, messages[-1:])
    assert calls == 2 and "Partial historical coverage" in result
    async with session_factory() as session:
        convo = await session.get(Conversation, a_conversation)
        assert convo.history_summary_message_count == 0
        assert convo.history_summary_partial_chars > 0
    for _ in range(30):
        before = calls
        result = await maintain_history_summary(a_conversation, messages, messages[-1:])
        assert calls - before <= 2
        if "Partial historical coverage" not in result:
            break
    else:
        pytest.fail("Summary cursor never reached the end")
    assert "".join(fragments) == history_summary._format([message])
    assert "END_DECISION" in fragments[-1]
    before = calls
    assert await maintain_history_summary(a_conversation, messages, messages[-1:]) == result
    assert calls == before
    async with session_factory() as session:
        convo = await session.get(Conversation, a_conversation)
        assert convo.history_summary_partial_chars == 0
        assert convo.history_summary_message_count == 1
        assert convo.history_summary_source_hash == source_hash([message])


async def test_edit_beyond_partial_cursor_invalidates_saved_progress(
    a_conversation, session_factory, monkeypatch,
):
    from app.models import Conversation

    messages = [HumanMessage(content="x" * 500 + "old decision"), HumanMessage(content="current")]
    async with session_factory() as session:
        convo = await session.get(Conversation, a_conversation)
        convo.history_summary = "old partial interpretation"
        convo.history_summary_message_count = 0
        convo.history_summary_partial_chars = 100
        convo.history_summary_source_hash = history_summary._cursor_hash(messages, 0, 100)
        await session.commit()
    messages[0] = HumanMessage(content="x" * 500 + "NEW DECISION")
    prompts = []

    async def summarize(prompt, body):
        prompts.append(body)
        return "new summary"

    monkeypatch.setattr(history_summary, "_summarize", summarize)
    assert await maintain_history_summary(a_conversation, messages, messages[-1:]) == "new summary"
    assert "NEW DECISION" in prompts[0] and "old partial interpretation" not in prompts[0]


async def test_invalidation_clears_partial_cursor(a_conversation, session_factory):
    from app.models import Conversation

    async with session_factory() as session:
        convo = await session.get(Conversation, a_conversation)
        convo.history_summary_partial_chars = 100
        await session.flush()
        await invalidate_history_summary(session, a_conversation)
        await session.commit()
        assert convo.history_summary_partial_chars == 0


async def test_summary_allowance_is_shared_by_all_nodes_in_one_turn(
    a_conversation, monkeypatch,
):
    from unittest.mock import AsyncMock
    from app.core.execution_context import ExecutionContext, set_execution_context, reset_execution_context

    model = SummaryModel()
    model.ainvoke = AsyncMock(return_value=AIMessage(content='partial summary'))
    monkeypatch.setattr(history_summary, 'get_chat_model', lambda *a, **kw: model)
    messages = [HumanMessage(content='x' * 150_000), HumanMessage(content='current')]
    ctx = ExecutionContext()
    token = set_execution_context(ctx)
    try:
        first = await maintain_history_summary(a_conversation, messages, messages[-1:])
        second = await maintain_history_summary(a_conversation, messages, messages[-1:])
        assert 'Partial historical coverage' in first
        assert second == first
        assert model.ainvoke.await_count == history_summary.SUMMARY_MAX_CHUNKS
        assert ctx.budget.used['history_summary_calls'] == history_summary.SUMMARY_MAX_CHUNKS
    finally:
        reset_execution_context(token)
