"""Tests for the deep-research WebSocket chat endpoint (app/domains/chat/routers/ws.py).

_authenticate_ws and the tenant-scoping regression already have dedicated
coverage in test_chat_ws_tenant_scoping.py. agent_visible (shared with chat.py
and the Slack integration) has its own coverage in
tests/agents/test_visibility.py. This file covers the rest: the chat_ws
connection loop and the two message handlers.

The endpoint bypasses FastAPI dependency injection entirely (it opens its own
sessions via async_session_factory()/tenant_scoped_session()), so these tests
call the router's coroutines directly with a FakeWebSocket rather than going
through a real ASGI websocket connection.
"""

import asyncio
import json
import uuid
from contextlib import asynccontextmanager

import pytest
from starlette.websockets import WebSocketDisconnect

from app.core.redis_state import store_exchange_code
from app.core.security import create_access_token, hash_password
from app.domains.chat.routers import ws as chat_ws
from app.domains.chat.services import credits as credits_module
from app.models import AgentSettings, Conversation, Message, Tenant, TenantCreditPlan, TokenUsage, User
from tests.conftest import DEFAULT_TEST_TENANT


@pytest.fixture(autouse=True)
async def _finish_background_titles(session_factory):
    from app.domains.agents.background import drain_background

    yield
    await drain_background(timeout=2)

# _credit_check_uses_test_db (tests/conftest.py) autouse-patches credits.py's
# async_session_factory to the test DB for every test in the suite.


async def _issue_ticket(token: str) -> str:
    """_authenticate_ws redeems a one-time ticket for the real token (see
    SEC-07 / create_ws_ticket) rather than trusting a token straight off the
    connect URL -- mint that mapping directly here, the way
    POST /auth/ws-ticket would."""
    ticket = f"test-ticket-{uuid.uuid4()}"
    await store_exchange_code(ticket, token, ttl_seconds=60)
    return ticket


class FakeWebSocket:
    def __init__(self, ticket: str | None = None, messages: list[dict | str] | None = None):
        self.query_params = {"ticket": ticket} if ticket else {}
        self._to_receive = [m if isinstance(m, str) else json.dumps(m) for m in (messages or [])]
        self.sent: list[dict] = []
        self.closed: tuple[int, str] | None = None
        self.accepted = False

    async def accept(self):
        self.accepted = True

    async def close(self, code: int = 1000, reason: str = ""):
        self.closed = (code, reason)

    async def receive_text(self):
        # Yield per call: turns now run in spawned tasks, and a real ASGI
        # receive always suspends long enough for them to be scheduled. Two
        # ticks: one runs the task step, the next runs its done-callback.
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        if not self._to_receive:
            raise WebSocketDisconnect()
        return self._to_receive.pop(0)

    async def send_text(self, text: str):
        self.sent.append(json.loads(text))


def _error_frame(detail: str, code: str, *, retryable: bool = False) -> dict:
    return {"type": "error", "detail": detail, "code": code, "retryable": retryable}


async def _seed_user(session_factory, email="ws@example.com"):
    async with session_factory() as s:
        user = User(email=email, password_hash=hash_password("x"))
        s.add(user)
        await s.commit()
        await s.refresh(user)
        return user


async def _seed_conversation(session_factory, user):
    async with session_factory() as s:
        conv = Conversation(id=uuid.uuid4(), user_id=user.id)
        s.add(conv)
        await s.commit()
        await s.refresh(conv)
        return conv


async def _seed_agent(session_factory, slug="researcher", **kwargs):
    async with session_factory() as s:
        agent = AgentSettings(
            slug=slug,
            name=kwargs.pop("name", "Researcher"),
            agent_type=kwargs.pop("agent_type", "deep_research"),
            is_published=kwargs.pop("is_published", True),
            visibility=kwargs.pop("visibility", "all"),
            **kwargs,
        )
        s.add(agent)
        await s.commit()
        await s.refresh(agent)
        return agent


def _make_user_obj(role="user", email="x@example.com"):
    return User(id=uuid.uuid4(), email=email, role=role, password_hash="x")


def _pending(agent_slug="researcher", original_message="original question"):
    return chat_ws.PendingClarification(
        agent_slug=agent_slug,
        original_message=original_message,
    )


# ---------------------------------------------------------------------------
# chat_ws connection loop
# ---------------------------------------------------------------------------


async def test_chat_ws_closes_when_unauthenticated():
    ws = FakeWebSocket(ticket=None)
    await chat_ws.chat_ws(ws, uuid.uuid4())
    assert ws.closed == (4001, "authentication_required")
    assert ws.accepted is False


async def test_chat_ws_closes_when_rate_limited(session_factory, monkeypatch):
    user = await _seed_user(session_factory)
    token = create_access_token(user.id, user.role, user.tenant_id)
    ticket = await _issue_ticket(token)
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: False)

    ws = FakeWebSocket(ticket=ticket)
    await chat_ws.chat_ws(ws, uuid.uuid4())
    assert ws.closed == (4008, "invalid_request")
    assert ws.accepted is False


async def test_chat_ws_unknown_message_type_sends_error(session_factory, monkeypatch):
    user = await _seed_user(session_factory)
    token = create_access_token(user.id, user.role, user.tenant_id)
    ticket = await _issue_ticket(token)
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)

    ws = FakeWebSocket(ticket=ticket, messages=[{"type": "bogus"}])
    await chat_ws.chat_ws(ws, uuid.uuid4())

    assert ws.accepted is True
    assert ws.sent == [
        _error_frame("Unknown message type: bogus", "invalid_request")
    ]


async def test_chat_ws_dispatches_message_type(session_factory, monkeypatch):
    user = await _seed_user(session_factory)
    token = create_access_token(user.id, user.role, user.tenant_id)
    ticket = await _issue_ticket(token)
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)

    calls = []

    async def fake_handle_message(_websocket, data, _user, _conversation_id, _ctx_slot=None):
        calls.append(("message", data))

    monkeypatch.setattr(chat_ws, "_handle_message", fake_handle_message)

    ws = FakeWebSocket(ticket=ticket, messages=[{"type": "message", "content": "hi", "agent": "researcher"}])
    await chat_ws.chat_ws(ws, uuid.uuid4())

    assert calls == [("message", {"type": "message", "content": "hi", "agent": "researcher"})]


async def test_chat_ws_rejects_clarification_without_pending_question(session_factory, monkeypatch):
    user = await _seed_user(session_factory)
    token = create_access_token(user.id, user.role, user.tenant_id)
    ticket = await _issue_ticket(token)
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)

    ws = FakeWebSocket(ticket=ticket, messages=[{"type": "clarification_response", "content": "yes"}])
    await chat_ws.chat_ws(ws, uuid.uuid4())

    assert ws.sent == [_error_frame("No clarification response is pending", "invalid_request")]


async def test_chat_ws_consumes_a_pending_clarification_only_once(session_factory, monkeypatch):
    user = await _seed_user(session_factory)
    token = create_access_token(user.id, user.role, user.tenant_id)
    ticket = await _issue_ticket(token)
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)

    resumed: list[chat_ws.PendingClarification] = []

    async def fake_handle_message(*_args, **_kwargs):
        return _pending()

    async def fake_handle_clarification(_websocket, _data, _user, _conversation_id, pending, _ctx_slot=None):
        resumed.append(pending)

    monkeypatch.setattr(chat_ws, "_handle_message", fake_handle_message)
    monkeypatch.setattr(chat_ws, "_handle_clarification_response", fake_handle_clarification)

    ws = FakeWebSocket(ticket=ticket, messages=[
        {"type": "message", "content": "research", "agent": "researcher"},
        {"type": "clarification_response", "content": "first answer"},
        {"type": "clarification_response", "content": "replayed answer"},
    ])
    await chat_ws.chat_ws(ws, uuid.uuid4())

    assert resumed == [_pending()]
    assert ws.sent == [_error_frame("No clarification response is pending", "invalid_request")]


async def test_chat_ws_rejects_malformed_frames_and_keeps_connection_open(session_factory, monkeypatch):
    user = await _seed_user(session_factory)
    token = create_access_token(user.id, user.role, user.tenant_id)
    ticket = await _issue_ticket(token)
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)

    calls = []

    async def fake_handle_message(_websocket, data, _user, _conversation_id, _ctx_slot=None):
        calls.append(data)
        return None

    monkeypatch.setattr(chat_ws, "_handle_message", fake_handle_message)
    ws = FakeWebSocket(ticket=ticket, messages=[
        "{not json",
        [],
        {"type": "message", "content": "valid", "agent": "researcher"},
    ])
    await chat_ws.chat_ws(ws, uuid.uuid4())

    assert ws.accepted is True
    assert [frame["detail"] for frame in ws.sent] == ["Invalid JSON message", "Invalid message shape"]
    assert calls == [{"type": "message", "content": "valid", "agent": "researcher"}]


async def test_chat_ws_handler_exception_sends_error_frame(session_factory, monkeypatch):
    user = await _seed_user(session_factory)
    token = create_access_token(user.id, user.role, user.tenant_id)
    ticket = await _issue_ticket(token)
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)

    async def boom(_websocket, _data, _user, _conversation_id, _ctx_slot=None):
        raise ValueError("kaboom")

    monkeypatch.setattr(chat_ws, "_handle_message", boom)

    ws = FakeWebSocket(ticket=ticket, messages=[{"type": "message"}])
    await chat_ws.chat_ws(ws, uuid.uuid4())

    assert ws.sent == [
        _error_frame(
            "Something went wrong. Please try again.", "internal_error", retryable=True
        )
    ]


async def test_chat_ws_client_disconnect_is_handled_gracefully(session_factory, monkeypatch):
    user = await _seed_user(session_factory)
    token = create_access_token(user.id, user.role, user.tenant_id)
    ticket = await _issue_ticket(token)
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)

    ws = FakeWebSocket(ticket=ticket, messages=[])  # receive_text raises WebSocketDisconnect immediately
    await chat_ws.chat_ws(ws, uuid.uuid4())  # must not raise
    assert ws.sent == []


async def test_chat_ws_cancel_stops_a_running_turn(session_factory, monkeypatch):
    """The turn runs in a task precisely so 'cancel' can reach it mid-run:
    the loop stays on receive_text and cancels the task instead of being
    blocked inside the handler."""
    user = await _seed_user(session_factory)
    token = create_access_token(user.id, user.role, user.tenant_id)
    ticket = await _issue_ticket(token)
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)

    cancelled = False

    async def fake_handle_message(_websocket, data, _user, _conversation_id, _ctx_slot=None):
        nonlocal cancelled
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled = True
            raise

    monkeypatch.setattr(chat_ws, "_handle_message", fake_handle_message)

    ws = FakeWebSocket(ticket=ticket, messages=[
        {"type": "message", "content": "hi", "agent": "researcher"},
        {"type": "cancel"},
    ])
    await chat_ws.chat_ws(ws, uuid.uuid4())

    assert cancelled is True


async def test_chat_ws_cancel_with_no_active_turn_acks_and_clears_pending(session_factory, monkeypatch):
    user = await _seed_user(session_factory)
    token = create_access_token(user.id, user.role, user.tenant_id)
    ticket = await _issue_ticket(token)
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)

    ws = FakeWebSocket(ticket=ticket, messages=[{"type": "cancel"}])
    await chat_ws.chat_ws(ws, uuid.uuid4())

    assert ws.sent == [{"type": "done", "cancelled": True}]


# ---------------------------------------------------------------------------
# _handle_message
# ---------------------------------------------------------------------------


def _fake_run_deep_research(events):
    async def _gen(**_kwargs):
        for e in events:
            yield e

    return _gen


async def test_handle_message_missing_fields(session_factory, monkeypatch):
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    user = await _seed_user(session_factory)
    ws = FakeWebSocket()
    await chat_ws._handle_message(ws, {"content": "", "agent": ""}, user, uuid.uuid4())
    assert ws.sent == [
        _error_frame("Missing 'content' or 'agent' field", "invalid_request")
    ]


async def test_handle_message_rejects_oversized_content_before_persistence(session_factory, monkeypatch):
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    user = await _seed_user(session_factory)
    ws = FakeWebSocket()

    await chat_ws._handle_message(
        ws,
        {"content": "x" * 8_001, "agent": "researcher"},
        user,
        uuid.uuid4(),
    )

    assert ws.sent == [
        _error_frame("Message content must not exceed 8000 characters", "invalid_request")
    ]


async def test_handle_message_rate_limited(session_factory, monkeypatch):
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: False)
    user = await _seed_user(session_factory)
    ws = FakeWebSocket()
    await chat_ws._handle_message(ws, {"content": "hi", "agent": "researcher"}, user, uuid.uuid4())
    assert ws.sent == [
        _error_frame(
            "Rate limit exceeded. Please slow down.", "invalid_request", retryable=True
        )
    ]


async def test_handle_message_conversation_not_found(session_factory, monkeypatch):
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)
    user = await _seed_user(session_factory)
    ws = FakeWebSocket()
    await chat_ws._handle_message(ws, {"content": "hi", "agent": "researcher"}, user, uuid.uuid4())
    assert ws.sent == [_error_frame("Conversation not found", "invalid_request")]


async def test_handle_message_agent_not_found(session_factory, monkeypatch):
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)
    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    ws = FakeWebSocket()
    await chat_ws._handle_message(ws, {"content": "hi", "agent": "nope"}, user, conv.id)
    assert ws.sent == [_error_frame("Agent 'nope' not found", "agent_unavailable")]


async def test_handle_message_agent_not_visible(session_factory, monkeypatch):
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)
    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    await _seed_agent(session_factory, slug="researcher", is_published=False)
    ws = FakeWebSocket()
    await chat_ws._handle_message(ws, {"content": "hi", "agent": "researcher"}, user, conv.id)
    assert ws.sent == [
        _error_frame("You do not have access to agent 'researcher'", "permission_denied")
    ]


async def test_handle_message_wrong_agent_type(session_factory, monkeypatch):
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)
    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    await _seed_agent(session_factory, slug="researcher", agent_type="chat")
    ws = FakeWebSocket()
    await chat_ws._handle_message(ws, {"content": "hi", "agent": "researcher"}, user, conv.id)
    assert ws.sent == [
        {
            "type": "error",
            "detail": "WebSocket chat is only for deep research agents. Use the SSE endpoint for standard agents.",
            "code": "invalid_request",
            "retryable": False,
        }
    ]


async def test_handle_message_clarification_needed(session_factory, monkeypatch):
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)
    monkeypatch.setattr(
        chat_ws, "run_deep_research", _fake_run_deep_research([{"type": "clarification", "question": "Which region?"}])
    )
    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    await _seed_agent(session_factory, slug="researcher")
    ws = FakeWebSocket()

    await chat_ws._handle_message(ws, {"content": "hi", "agent": "researcher"}, user, conv.id)

    assert len(ws.sent) == 1
    assert ws.sent[0]["type"] == "clarification"
    assert ws.sent[0]["question"] == "Which region?"


async def test_handle_message_full_report_flow(session_factory, monkeypatch):
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)
    events = [
        {"type": "progress", "step": "planning", "detail": "..."},
        {"type": "sources", "sources": [{"title": "Doc", "url": "https://x"}]},
        {"type": "report_token", "delta": "Hello "},
        {"type": "report", "content": "Hello world"},
    ]
    monkeypatch.setattr(chat_ws, "run_deep_research", _fake_run_deep_research(events))

    async def fake_generate_title(_content):
        return "Generated Title"

    monkeypatch.setattr("app.domains.chat.services.titles.generate_title", fake_generate_title)

    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    await _seed_agent(session_factory, slug="researcher")
    ws = FakeWebSocket()

    await chat_ws._handle_message(ws, {"content": "hi", "agent": "researcher"}, user, conv.id)

    types = [m["type"] for m in ws.sent]
    assert types == ["step", "sources", "token", "done"]
    done = ws.sent[-1]
    assert done["title"] == "hi"

    from app.domains.agents.background import drain_background
    await drain_background(timeout=2)

    async with session_factory() as session:
        from sqlalchemy import select

        assert (await session.get(Conversation, conv.id)).title == "Generated Title"
        report_msg = await session.scalar(
            select(Message).where(Message.conversation_id == conv.id, Message.role == "assistant")
        )
        assert report_msg.agent_type == "deep_research"
        assert report_msg.tool_calls_log == [{"activity": {"step": "planning", "detail": "..."}}]


async def test_handle_message_persists_trace_url_when_tracing_enabled(session_factory, monkeypatch):
    """Deep research previously never attached a pinned-trace-id Langfuse
    handler to the graph run, so the persisted report message's trace_url
    stayed None forever and the "view trace" button never appeared for
    research agents -- unlike the SSE chat path, which has always pinned one.
    """
    from unittest.mock import MagicMock
    from sqlalchemy import select
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)

    fake_handler = MagicMock()
    monkeypatch.setattr(chat_ws, "new_langfuse_handler", lambda trace_id=None: fake_handler)
    monkeypatch.setattr(chat_ws, "trace_url_from_id", lambda trace_id: f"http://localhost:3000/trace/{trace_id}")

    captured_kwargs = {}

    def _capturing_run_deep_research(events):
        async def _gen(**kwargs):
            captured_kwargs.update(kwargs)
            for e in events:
                yield e

        return _gen

    monkeypatch.setattr(
        chat_ws, "run_deep_research", _capturing_run_deep_research([{"type": "report", "content": "Hello world"}])
    )

    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    await _seed_agent(session_factory, slug="researcher")
    ws = FakeWebSocket()

    await chat_ws._handle_message(ws, {"content": "hi", "agent": "researcher"}, user, conv.id)

    assert captured_kwargs["langfuse_handler"] is fake_handler

    async with session_factory() as session:
        report_msg = await session.scalar(
            select(Message).where(Message.conversation_id == conv.id, Message.role == "assistant")
        )
        assert report_msg.trace_url is not None
        assert report_msg.trace_url.startswith("http://localhost:3000/trace/")
        assert report_msg.has_trace is True

    done = ws.sent[-1]
    assert done["type"] == "done"
    assert done["has_trace"] is True


async def test_handle_message_title_generation_failure_is_swallowed(session_factory, monkeypatch):
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)
    monkeypatch.setattr(chat_ws, "run_deep_research", _fake_run_deep_research([{"type": "report", "content": "R"}]))

    async def failing_generate_title(_content):
        raise RuntimeError("llm down")

    monkeypatch.setattr("app.domains.chat.services.titles.generate_title", failing_generate_title)

    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    await _seed_agent(session_factory, slug="researcher")
    ws = FakeWebSocket()

    await chat_ws._handle_message(ws, {"content": "hi", "agent": "researcher"}, user, conv.id)

    done = ws.sent[-1]
    assert done["type"] == "done"
    assert done["title"] == "hi"


async def test_handle_message_error_event_stops_and_sends_error(session_factory, monkeypatch):
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)
    monkeypatch.setattr(
        chat_ws,
        "run_deep_research",
        _fake_run_deep_research([{"type": "progress", "step": "planning"}, {"type": "error", "detail": "boom"}]),
    )

    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    await _seed_agent(session_factory, slug="researcher")
    ws = FakeWebSocket()

    await chat_ws._handle_message(ws, {"content": "hi", "agent": "researcher"}, user, conv.id)

    types = [m["type"] for m in ws.sent]
    assert types == ["step", "error"]
    assert ws.sent[-1] == _error_frame(
        "Something went wrong. Please try again.", "internal_error", retryable=True
    )


# ---------------------------------------------------------------------------
# _handle_clarification_response
# ---------------------------------------------------------------------------


async def test_handle_clarification_response_missing_content(session_factory, monkeypatch):
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    user = await _seed_user(session_factory)
    ws = FakeWebSocket()
    await chat_ws._handle_clarification_response(ws, {"content": ""}, user, uuid.uuid4(), _pending())
    assert ws.sent == [
        _error_frame("Missing 'content' in clarification response", "invalid_request")
    ]


async def test_handle_clarification_response_agent_not_found(session_factory, monkeypatch):
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    ws = FakeWebSocket()
    await chat_ws._handle_clarification_response(ws, {"content": "yes", "agent": "nope"}, user, conv.id, _pending("nope"))
    assert ws.sent == [_error_frame("Agent 'nope' not found", "agent_unavailable")]


async def test_handle_clarification_response_full_flow(session_factory, monkeypatch):
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)

    monkeypatch.setattr(
        chat_ws,
        "run_deep_research",
        _fake_run_deep_research(
            [
                {"type": "sources", "sources": []},
                {"type": "report_token", "delta": "R"},
                {"type": "report", "content": "Final report"},
            ]
        ),
    )

    async def fake_generate_title(_content):
        return "Resumed Title"

    monkeypatch.setattr("app.domains.chat.services.titles.generate_title", fake_generate_title)

    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    await _seed_agent(session_factory, slug="researcher")

    async with session_factory() as s:
        s.add(Message(conversation_id=conv.id, role="user", content="original question"))
        await s.commit()

    ws = FakeWebSocket()
    await chat_ws._handle_clarification_response(ws, {"content": "the answer", "agent": "researcher"}, user, conv.id, _pending())

    types = [m["type"] for m in ws.sent]
    assert types == ["sources", "token", "done"]
    assert ws.sent[-1]["title"] == "the answer"

    from app.domains.agents.background import drain_background
    await drain_background(timeout=2)
    async with session_factory() as session:
        assert (await session.get(Conversation, conv.id)).title == "Resumed Title"


@pytest.mark.parametrize("resume", [False, True])
async def test_research_done_does_not_wait_for_title(session_factory, monkeypatch, resume):
    from app.domains.chat.services import titles

    request_sessions = []

    @asynccontextmanager
    async def tracked_request_db():
        async with session_factory() as session:
            request_sessions.append(session)
            try:
                yield session
            finally:
                request_sessions.remove(session)

    async def run_research(**kwargs):
        assert request_sessions
        assert all(not session.in_transaction() for session in request_sessions)
        yield {"type": "report", "content": "Finished report"}

    monkeypatch.setattr(chat_ws, "tenant_scoped_session", tracked_request_db)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)
    monkeypatch.setattr(chat_ws, "run_deep_research", run_research)
    started = asyncio.Event()
    release = asyncio.Event()
    tasks = []
    real_spawn = titles.spawn_background

    def capture_task(coro):
        task = real_spawn(coro)
        tasks.append(task)
        return task

    async def slow_title(_content):
        started.set()
        await release.wait()
        return "Research title"

    monkeypatch.setattr(titles, "spawn_background", capture_task)
    monkeypatch.setattr(titles, "generate_title", slow_title)
    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    await _seed_agent(session_factory, slug="researcher")
    ws = FakeWebSocket()
    try:
        if resume:
            handler = chat_ws._handle_clarification_response(
                ws, {"content": "more detail"}, user, conv.id, _pending(),
            )
        else:
            handler = chat_ws._handle_message(
                ws, {"content": "research this", "agent": "researcher"}, user, conv.id,
            )
        await asyncio.wait_for(handler, timeout=5)
        await asyncio.wait_for(started.wait(), timeout=5)
        assert ws.sent[-1]["type"] == "done"
        assert not tasks[0].done()
    finally:
        release.set()
        await asyncio.gather(*tasks)


async def test_clarification_resume_ignores_client_supplied_agent(session_factory, monkeypatch):
    """The client cannot substitute another agent after the pause."""
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    captured = {}

    async def fake_research(**kwargs):
        captured.update(kwargs)
        yield {"type": "report", "content": "Final report"}

    monkeypatch.setattr(chat_ws, "run_deep_research", fake_research)
    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    await _seed_agent(session_factory, slug="researcher")
    await _seed_agent(session_factory, slug="substitute")
    ws = FakeWebSocket()

    await chat_ws._handle_clarification_response(
        ws,
        {"content": "the answer", "agent": "substitute"},
        user,
        conv.id,
        _pending("researcher", "original research request"),
    )

    assert captured["user_message"] == "original research request"
    assert captured["thread_id"] == f"{conv.id}:researcher:research"
    assert "substitute" not in captured["thread_id"]


@pytest.mark.parametrize(
    ("agent_kwargs", "expected_code"),
    [
        ({"is_published": False}, "permission_denied"),
        ({"agent_type": "standard"}, "invalid_request"),
    ],
)
async def test_clarification_resume_rechecks_agent_visibility_and_type(
    session_factory, monkeypatch, agent_kwargs, expected_code,
):
    from sqlalchemy import select
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)

    async def unexpected_research(**_kwargs):
        raise AssertionError("unauthorized clarification must not resume research")
        yield  # pragma: no cover

    monkeypatch.setattr(chat_ws, "run_deep_research", unexpected_research)
    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    await _seed_agent(session_factory, slug="researcher", **agent_kwargs)
    ws = FakeWebSocket()

    await chat_ws._handle_clarification_response(
        ws, {"content": "the answer"}, user, conv.id, _pending()
    )

    assert ws.sent[-1]["code"] == expected_code
    async with session_factory() as session:
        answers = (await session.scalars(
            select(Message).where(Message.conversation_id == conv.id, Message.role == "user")
        )).all()
    assert answers == []


async def test_handle_clarification_response_error_event(session_factory, monkeypatch):
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)

    monkeypatch.setattr(
        chat_ws, "run_deep_research", _fake_run_deep_research([{"type": "error", "detail": "resume failed"}])
    )

    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    await _seed_agent(session_factory, slug="researcher")
    ws = FakeWebSocket()

    await chat_ws._handle_clarification_response(ws, {"content": "the answer", "agent": "researcher"}, user, conv.id, _pending())
    assert ws.sent == [
        _error_frame(
            "Something went wrong. Please try again.", "internal_error", retryable=True
        )
    ]


# ---------------------------------------------------------------------------
# Credit-cutoff enforcement (see credits.check_and_reserve_credit)
# ---------------------------------------------------------------------------


async def _seed_credit_plan(session_factory, *, monthly_credits: int, spend_usd: float = 0.0, overage_enabled: bool = False):
    async with session_factory() as session:
        session.add(Tenant(id=DEFAULT_TEST_TENANT, slug="default-test", name="Default Test Co"))
        session.add(TenantCreditPlan(tenant_id=DEFAULT_TEST_TENANT, monthly_credits=monthly_credits, overage_enabled=overage_enabled))
        session.add(TokenUsage(
            tenant_id=DEFAULT_TEST_TENANT, user_id=uuid.uuid4(), agent_slug="researcher", model="test-model",
            input_tokens=1, output_tokens=1, total_tokens=2, estimated_cost_usd=spend_usd,
        ))
        await session.commit()


async def test_handle_message_blocked_when_credits_exhausted(session_factory, monkeypatch):
    """The bug this closes: the WS deep-research path had no credit check at
    all, so a tenant hard-blocked on the SSE path could still run unlimited
    (and by far the most expensive) deep-research queries through here."""
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)

    async def _boom(**_kwargs):
        raise AssertionError("run_deep_research must not be called when credits are exhausted")
        yield  # pragma: no cover

    monkeypatch.setattr(chat_ws, "run_deep_research", _boom)

    await _seed_credit_plan(session_factory, monthly_credits=0)

    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    await _seed_agent(session_factory, slug="researcher")
    ws = FakeWebSocket()

    await chat_ws._handle_message(ws, {"content": "hi", "agent": "researcher"}, user, conv.id)

    assert ws.sent == [
        _error_frame(credits_module.BLOCKED_MESSAGE, "credit_exhausted")
    ]


async def test_handle_clarification_response_blocked_when_credits_exhausted(session_factory, monkeypatch):
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)

    async def _boom(**_kwargs):
        raise AssertionError("run_deep_research must not be called when credits are exhausted")
        yield  # pragma: no cover

    monkeypatch.setattr(chat_ws, "run_deep_research", _boom)

    await _seed_credit_plan(session_factory, monthly_credits=0)

    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    await _seed_agent(session_factory, slug="researcher")

    async with session_factory() as s:
        s.add(Message(conversation_id=conv.id, role="user", content="original question"))
        await s.commit()

    ws = FakeWebSocket()
    await chat_ws._handle_clarification_response(ws, {"content": "the answer", "agent": "researcher"}, user, conv.id, _pending())

    assert ws.sent == [
        _error_frame(credits_module.BLOCKED_MESSAGE, "credit_exhausted")
    ]


async def test_handle_message_proceeds_and_releases_reservation_when_under_cap(session_factory, monkeypatch):
    """A normal turn well under cap must reserve headroom for the duration
    of the research run and release it afterward, not leave it claimed."""
    from app.db import session as db_session
    from sqlalchemy import select

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "run_deep_research", _fake_run_deep_research([{"type": "report", "content": "Report"}]))

    await _seed_credit_plan(session_factory, monthly_credits=100000, spend_usd=0.0)

    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    await _seed_agent(session_factory, slug="researcher")
    ws = FakeWebSocket()

    await chat_ws._handle_message(ws, {"content": "hi", "agent": "researcher"}, user, conv.id)

    assert ws.sent[-1]["type"] == "done"

    async with session_factory() as session:
        plan = await session.scalar(select(TenantCreditPlan).where(TenantCreditPlan.tenant_id == DEFAULT_TEST_TENANT))
        assert plan.reserved_eur == pytest.approx(0.0)


async def test_handle_message_blocks_when_legacy_overage_enabled_past_cap(session_factory, monkeypatch):
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "run_deep_research", _fake_run_deep_research([{"type": "report", "content": "Report"}]))

    await _seed_credit_plan(session_factory, monthly_credits=100, spend_usd=1000.0, overage_enabled=True)

    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    await _seed_agent(session_factory, slug="researcher")
    ws = FakeWebSocket()

    await chat_ws._handle_message(ws, {"content": "hi", "agent": "researcher"}, user, conv.id)

    assert ws.sent[-1] == _error_frame(
        credits_module.BLOCKED_MESSAGE, "credit_exhausted"
    )
