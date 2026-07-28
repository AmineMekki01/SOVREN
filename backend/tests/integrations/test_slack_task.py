"""Integration-style test for the handle_slack_mention orchestration logic.

Runs the real _handle() coroutine against the test's in-memory SQLite DB
(via a monkeypatched tenant_scoped_session), with the Slack API and the
agent graph itself mocked out. This exercises identity resolution,
conversation find-or-create, and Message persistence for real, without
making network calls or running a real LLM.
"""

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.core.config import settings
from app.domains.agents.registry import AgentSpec
from app.domains.connectors.service import encrypt_credentials
from app.domains.integrations.tasks import slack as slack_task
from app.models import Connector, Conversation, Message, Secret, SlackConversation, User


class _AllowanceTier:
    exhausted = False


class _Allowance:
    plus = _AllowanceTier()
    pro = _AllowanceTier()


class _FakeGraph:
    def __init__(self, response_text: str):
        self._response_text = response_text

    async def astream_events(self, *args, **kwargs):
        yield {
            "event": "on_chain_end",
            "name": "chat",
            "data": {"output": {
                "response_text": self._response_text,
                "sources": [],
                "current_agent": "chat",
            }},
        }


async def _seed(session_factory, *, team_id="T1", signing_secret="sig", user_email="alice@example.com"):
    async with session_factory() as session:
        secret = Secret(
            slug="slack-secret", name="Slack", secret_type="slack",
            credentials_encrypted=encrypt_credentials({"bot_token": "xoxb-x", "signing_secret": signing_secret}),
        )
        session.add(secret)
        await session.flush()
        connector = Connector(
            slug="slack-conn", name="Slack WS", connector_type="slack",
            secret_id=secret.id, config={"team_id": team_id},
        )
        session.add(connector)
        user = User(email=user_email, password_hash="x")
        session.add(user)
        await session.commit()
        await session.refresh(connector)
        await session.refresh(user)
        return connector.id, user.id


def _patch_common(monkeypatch, session_factory, response_text="Q3 revenue was $5M", slack_email="alice@example.com"):
    @asynccontextmanager
    async def _fake_tenant_scoped_session():
        async with session_factory() as session:
            yield session

    monkeypatch.setattr(slack_task, "tenant_scoped_session", _fake_tenant_scoped_session)

    mock_slack = AsyncMock()
    mock_slack.get_user_email = AsyncMock(return_value=slack_email)
    mock_slack.post_message = AsyncMock(return_value={"ts": "999.1"})
    mock_slack.update_message = AsyncMock()
    mock_slack.get_thread_replies = AsyncMock(return_value=[])
    monkeypatch.setattr(slack_task, "SlackService", MagicMock(return_value=mock_slack))

    async def _fake_build_graph_config(db):
        registry = {"chat": AgentSpec(slug="chat", name="Chat", description="")}
        return registry, {}, {}

    monkeypatch.setattr(slack_task, "build_graph_config", _fake_build_graph_config)
    monkeypatch.setattr(slack_task, "build_graph", lambda **kw: _FakeGraph(response_text))
    monkeypatch.setattr(slack_task, "check_budget", AsyncMock(return_value=(False, 0, 0)))
    monkeypatch.setattr(slack_task, "check_premium_allowance", AsyncMock(return_value=_Allowance()))
    monkeypatch.setattr(slack_task, "generate_title", AsyncMock(return_value="Q3 revenue"))
    return mock_slack


async def test_handle_creates_conversation_and_posts_final_answer(session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    connector_id, _ = await _seed(session_factory)
    mock_slack = _patch_common(monkeypatch, session_factory)

    event = {"channel": "C1", "user": "U1", "text": "<@BOT> what was Q3 revenue?", "ts": "1.1"}
    await slack_task._handle(str(connector_id), event)

    final_texts = [c.args[2] for c in mock_slack.update_message.call_args_list]
    assert any("Q3 revenue was $5M" in t for t in final_texts)

    async with session_factory() as session:
        link = (await session.scalars(select(SlackConversation).where(SlackConversation.channel_id == "C1"))).first()
        assert link is not None
        conversation = await session.get(Conversation, link.conversation_id)
        assert conversation is not None
        assert conversation.title == "Q3 revenue"

        messages = (await session.scalars(
            select(Message).where(Message.conversation_id == conversation.id).order_by(Message.created_at)
        )).all()
        assert [m.role for m in messages] == ["user", "assistant"]
        assert messages[0].content == "what was Q3 revenue?"
        assert messages[1].content == "Q3 revenue was $5M"


async def test_handle_reuses_conversation_for_same_thread(session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    connector_id, _ = await _seed(session_factory)
    _patch_common(monkeypatch, session_factory)

    event = {"channel": "C1", "user": "U1", "text": "<@BOT> first question", "ts": "1.1", "thread_ts": "1.1"}
    await slack_task._handle(str(connector_id), event)

    event2 = {"channel": "C1", "user": "U1", "text": "<@BOT> follow up question", "ts": "1.2", "thread_ts": "1.1"}
    await slack_task._handle(str(connector_id), event2)

    async with session_factory() as session:
        links = (await session.scalars(select(SlackConversation).where(SlackConversation.channel_id == "C1"))).all()
        assert len(links) == 1

        messages = (await session.scalars(
            select(Message).where(Message.conversation_id == links[0].conversation_id)
        )).all()
        assert len(messages) == 4  # 2 user + 2 assistant turns in the same conversation


def test_markdown_bold_converted_to_slack_bold():
    assert slack_task._markdown_to_slack_mrkdwn("This is **important** text") == "This is *important* text"


def test_markdown_italic_converted_to_slack_italic():
    assert slack_task._markdown_to_slack_mrkdwn("This is *emphasized* text") == "This is _emphasized_ text"


def test_markdown_bold_and_italic_together():
    result = slack_task._markdown_to_slack_mrkdwn("**bold** and *italic* mixed")
    assert result == "*bold* and _italic_ mixed"


def test_markdown_header_becomes_bold_line():
    result = slack_task._markdown_to_slack_mrkdwn("## Status: Flagged\nSome body text")
    assert result == "*Status: Flagged*\nSome body text"


def test_markdown_link_converted_to_slack_format():
    result = slack_task._markdown_to_slack_mrkdwn("See the [policy](https://example.com/policy.pdf) for details")
    assert result == "See the <https://example.com/policy.pdf|policy> for details"


def test_markdown_bullet_list_converted():
    result = slack_task._markdown_to_slack_mrkdwn("- first item\n- second item")
    assert result == "• first item\n• second item"


def test_markdown_table_converted_to_bullet_lines():
    table = (
        "| Field | Detail |\n"
        "|---|---|\n"
        "| Amount | 1,800 MAD |\n"
        "| Date | July 10, 2026 |"
    )
    result = slack_task._markdown_to_slack_mrkdwn(table)
    assert result == "• *Field:* Amount  |  *Detail:* 1,800 MAD\n• *Field:* Date  |  *Detail:* July 10, 2026"


def test_markdown_table_does_not_break_surrounding_text():
    text = (
        "Intro line\n\n"
        "| A | B |\n"
        "|---|---|\n"
        "| 1 | 2 |\n\n"
        "Outro line"
    )
    result = slack_task._markdown_to_slack_mrkdwn(text)
    assert result.startswith("Intro line\n\n• *A:* 1  |  *B:* 2\n\nOutro line")


def test_chunk_by_byte_limit_ascii_splits_evenly():
    text = "x" * (slack_task._SLACK_BYTE_LIMIT + 500)
    chunks = slack_task._chunk_by_byte_limit(text, slack_task._SLACK_BYTE_LIMIT)
    assert len(chunks) == 2
    assert chunks[0] == "x" * slack_task._SLACK_BYTE_LIMIT
    assert chunks[1] == "x" * 500


def test_chunk_by_byte_limit_never_splits_multibyte_char():
    # A 3-byte emoji sitting right at the boundary must stay whole, not get
    # cut mid-encoding.
    text = "x" * (slack_task._SLACK_BYTE_LIMIT - 1) + "⚠" + "y" * 10
    chunks = slack_task._chunk_by_byte_limit(text, slack_task._SLACK_BYTE_LIMIT)
    reassembled = "".join(chunks)
    assert reassembled == text
    for chunk in chunks:
        chunk.encode("utf-8")  # would raise if a char had been split


async def test_post_reply_splits_long_text_across_thread_messages():
    mock_slack = AsyncMock()
    mock_slack.update_message = AsyncMock()
    mock_slack.post_message = AsyncMock()

    long_text = "x" * (slack_task._SLACK_BYTE_LIMIT + 500)
    await slack_task._post_reply(mock_slack, "C1", "999.1", "111.1", long_text)

    mock_slack.update_message.assert_called_once()
    edited_text = mock_slack.update_message.call_args.args[2]
    assert len(edited_text) == slack_task._SLACK_BYTE_LIMIT

    mock_slack.post_message.assert_called_once()
    followup_args = mock_slack.post_message.call_args
    assert followup_args.args[1] == "x" * 500
    assert followup_args.kwargs["thread_ts"] == "111.1"


async def test_post_reply_retries_smaller_when_slack_still_rejects_as_too_long():
    mock_slack = AsyncMock()
    call_lengths = []

    async def flaky_update(channel, ts, text):
        call_lengths.append(len(text))
        if len(text) > 50:
            raise ValueError("Slack API error (chat.update): msg_too_long")

    mock_slack.update_message = flaky_update
    mock_slack.post_message = AsyncMock()

    await slack_task._post_reply(mock_slack, "C1", "999.1", "111.1", "z" * 200)

    assert call_lengths[-1] <= 50
    assert call_lengths == sorted(call_lengths, reverse=True)


async def test_post_reply_short_text_single_update_no_followup():
    mock_slack = AsyncMock()
    mock_slack.update_message = AsyncMock()
    mock_slack.post_message = AsyncMock()

    await slack_task._post_reply(mock_slack, "C1", "999.1", "111.1", "short answer")

    mock_slack.update_message.assert_called_once_with("C1", "999.1", "short answer")
    mock_slack.post_message.assert_not_called()


async def test_handle_unknown_user_replies_without_running_agent(session_factory, monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", Fernet.generate_key().decode())
    connector_id, _ = await _seed(session_factory)
    mock_slack = _patch_common(monkeypatch, session_factory, slack_email="unknown@nowhere.com")

    event = {"channel": "C1", "user": "U-STRANGER", "text": "<@BOT> hello?", "ts": "1.1"}
    await slack_task._handle(str(connector_id), event)

    assert mock_slack.post_message.call_count == 1
    reply = mock_slack.post_message.call_args.args[1]
    assert "couldn't find a platform account" in reply

    async with session_factory() as session:
        links = (await session.scalars(select(SlackConversation))).all()
        assert links == []
