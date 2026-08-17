"""Tests for the deep-research WebSocket chat endpoint (app/domains/chat/routers/ws.py).

_authenticate_ws and the tenant-scoping regression already have dedicated
coverage in test_chat_ws_tenant_scoping.py. This file covers the rest:
_agent_visible, the chat_ws connection loop, and the two message handlers.

The endpoint bypasses FastAPI dependency injection entirely (it opens its own
sessions via async_session_factory()/tenant_scoped_session()), so these tests
call the router's coroutines directly with a FakeWebSocket rather than going
through a real ASGI websocket connection.
"""

import json
import uuid

import pytest
from starlette.websockets import WebSocketDisconnect

from app.core.security import create_access_token, hash_password
from app.domains.chat.routers import ws as chat_ws
from app.domains.chat.services import credits as credits_module
from app.models import AgentSettings, Conversation, Message, Tenant, TenantCreditPlan, TokenUsage, User
from tests.conftest import DEFAULT_TEST_TENANT

# _credit_check_uses_test_db (tests/conftest.py) autouse-patches credits.py's
# async_session_factory to the test DB for every test in the suite.


class FakeWebSocket:
    def __init__(self, token: str | None = None, messages: list[dict] | None = None):
        self.query_params = {"token": token} if token else {}
        self._to_receive = [json.dumps(m) for m in (messages or [])]
        self.sent: list[dict] = []
        self.closed: tuple[int, str] | None = None
        self.accepted = False

    async def accept(self):
        self.accepted = True

    async def close(self, code: int = 1000, reason: str = ""):
        self.closed = (code, reason)

    async def receive_text(self):
        if not self._to_receive:
            raise WebSocketDisconnect()
        return self._to_receive.pop(0)

    async def send_text(self, text: str):
        self.sent.append(json.loads(text))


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


# ---------------------------------------------------------------------------
# _agent_visible
# ---------------------------------------------------------------------------


def test_agent_visible_admin_bypasses_everything():
    agent = AgentSettings(slug="a", name="A", is_published=False, visibility="admin_only")
    admin = _make_user_obj(role="admin")
    assert chat_ws._agent_visible(agent, admin) is True


def test_agent_visible_ai_admin_bypasses_everything():
    agent = AgentSettings(slug="a", name="A", is_published=False)
    ai_admin = _make_user_obj(role="ai_admin")
    assert chat_ws._agent_visible(agent, ai_admin) is True


def test_agent_visible_unpublished_hidden_from_regular_user():
    agent = AgentSettings(slug="a", name="A", is_published=False, visibility="all")
    user = _make_user_obj()
    assert chat_ws._agent_visible(agent, user) is False


def test_agent_visible_beta_users_allow_list():
    agent = AgentSettings(slug="a", name="A", is_published=True, beta_users=["beta@example.com"])
    allowed = _make_user_obj(email="beta@example.com")
    denied = _make_user_obj(email="other@example.com")
    assert chat_ws._agent_visible(agent, allowed) is True
    assert chat_ws._agent_visible(agent, denied) is False


def test_agent_visible_visibility_all():
    agent = AgentSettings(slug="a", name="A", is_published=True, visibility="all")
    user = _make_user_obj()
    assert chat_ws._agent_visible(agent, user) is True


def test_agent_visible_visibility_admin_only():
    agent = AgentSettings(slug="a", name="A", is_published=True, visibility="admin_only")
    user = _make_user_obj()
    assert chat_ws._agent_visible(agent, user) is False


def test_agent_visible_visibility_restricted():
    agent = AgentSettings(slug="a", name="A", is_published=True, visibility="restricted", allowed_users=["ok@example.com"])
    allowed = _make_user_obj(email="ok@example.com")
    denied = _make_user_obj(email="nope@example.com")
    assert chat_ws._agent_visible(agent, allowed) is True
    assert chat_ws._agent_visible(agent, denied) is False


def test_agent_visible_unknown_visibility_denied():
    agent = AgentSettings(slug="a", name="A", is_published=True, visibility="bogus")
    user = _make_user_obj()
    assert chat_ws._agent_visible(agent, user) is False


# ---------------------------------------------------------------------------
# chat_ws connection loop
# ---------------------------------------------------------------------------


async def test_chat_ws_closes_when_unauthenticated():
    ws = FakeWebSocket(token=None)
    await chat_ws.chat_ws(ws, uuid.uuid4())
    assert ws.closed == (4001, "Not authenticated")
    assert ws.accepted is False


async def test_chat_ws_closes_when_rate_limited(session_factory, monkeypatch):
    user = await _seed_user(session_factory)
    token = create_access_token(user.id, user.role, user.tenant_id)
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: False)

    ws = FakeWebSocket(token=token)
    await chat_ws.chat_ws(ws, uuid.uuid4())
    assert ws.closed == (4008, "Rate limit exceeded")
    assert ws.accepted is False


async def test_chat_ws_unknown_message_type_sends_error(session_factory, monkeypatch):
    user = await _seed_user(session_factory)
    token = create_access_token(user.id, user.role, user.tenant_id)
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)

    ws = FakeWebSocket(token=token, messages=[{"type": "bogus"}])
    await chat_ws.chat_ws(ws, uuid.uuid4())

    assert ws.accepted is True
    assert ws.sent == [{"type": "error", "detail": "Unknown message type: bogus"}]


async def test_chat_ws_dispatches_message_type(session_factory, monkeypatch):
    user = await _seed_user(session_factory)
    token = create_access_token(user.id, user.role, user.tenant_id)
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)

    calls = []

    async def fake_handle_message(_websocket, data, _user, _conversation_id):
        calls.append(("message", data))

    monkeypatch.setattr(chat_ws, "_handle_message", fake_handle_message)

    ws = FakeWebSocket(token=token, messages=[{"type": "message", "content": "hi", "agent": "researcher"}])
    await chat_ws.chat_ws(ws, uuid.uuid4())

    assert calls == [("message", {"type": "message", "content": "hi", "agent": "researcher"})]


async def test_chat_ws_dispatches_clarification_response_type(session_factory, monkeypatch):
    user = await _seed_user(session_factory)
    token = create_access_token(user.id, user.role, user.tenant_id)
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)

    calls = []

    async def fake_handle_clarification(_websocket, data, _user, _conversation_id):
        calls.append(("clarification", data))

    monkeypatch.setattr(chat_ws, "_handle_clarification_response", fake_handle_clarification)

    ws = FakeWebSocket(token=token, messages=[{"type": "clarification_response", "content": "yes"}])
    await chat_ws.chat_ws(ws, uuid.uuid4())

    assert calls == [("clarification", {"type": "clarification_response", "content": "yes"})]


async def test_chat_ws_handler_exception_sends_error_frame(session_factory, monkeypatch):
    user = await _seed_user(session_factory)
    token = create_access_token(user.id, user.role, user.tenant_id)
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)

    async def boom(_websocket, _data, _user, _conversation_id):
        raise ValueError("kaboom")

    monkeypatch.setattr(chat_ws, "_handle_message", boom)

    ws = FakeWebSocket(token=token, messages=[{"type": "message"}])
    await chat_ws.chat_ws(ws, uuid.uuid4())

    assert ws.sent == [{"type": "error", "detail": "kaboom"}]


async def test_chat_ws_client_disconnect_is_handled_gracefully(session_factory, monkeypatch):
    user = await _seed_user(session_factory)
    token = create_access_token(user.id, user.role, user.tenant_id)
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)

    ws = FakeWebSocket(token=token, messages=[])  # receive_text raises WebSocketDisconnect immediately
    await chat_ws.chat_ws(ws, uuid.uuid4())  # must not raise
    assert ws.sent == []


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
    assert ws.sent == [{"type": "error", "detail": "Missing 'content' or 'agent' field"}]


async def test_handle_message_rate_limited(session_factory, monkeypatch):
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: False)
    user = await _seed_user(session_factory)
    ws = FakeWebSocket()
    await chat_ws._handle_message(ws, {"content": "hi", "agent": "researcher"}, user, uuid.uuid4())
    assert ws.sent == [{"type": "error", "detail": "Rate limit exceeded. Please slow down."}]


async def test_handle_message_conversation_not_found(session_factory, monkeypatch):
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)
    user = await _seed_user(session_factory)
    ws = FakeWebSocket()
    await chat_ws._handle_message(ws, {"content": "hi", "agent": "researcher"}, user, uuid.uuid4())
    assert ws.sent == [{"type": "error", "detail": "Conversation not found"}]


async def test_handle_message_agent_not_found(session_factory, monkeypatch):
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)
    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    ws = FakeWebSocket()
    await chat_ws._handle_message(ws, {"content": "hi", "agent": "nope"}, user, conv.id)
    assert ws.sent == [{"type": "error", "detail": "Agent 'nope' not found"}]


async def test_handle_message_agent_not_visible(session_factory, monkeypatch):
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "check_rate_limit", lambda *a, **k: True)
    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    await _seed_agent(session_factory, slug="researcher", is_published=False)
    ws = FakeWebSocket()
    await chat_ws._handle_message(ws, {"content": "hi", "agent": "researcher"}, user, conv.id)
    assert ws.sent == [{"type": "error", "detail": "You do not have access to agent 'researcher'"}]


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
    # Real (if surprising) production behavior: SQLAlchemy's bulk `update()`
    # defaults to synchronize_session="auto", which syncs the already-loaded
    # `conv` object's .title in-memory right after commit. So `conv.title is
    # None` (the guard on the outgoing "done" frame) is already False by the
    # time it's checked, even though generate_title() ran and the DB row was
    # updated -- the frontend never receives the freshly generated title over
    # the socket for the very first message of a conversation.
    assert done["title"] is None

    async with session_factory() as session:
        from sqlalchemy import select

        report_msg = await session.scalar(
            select(Message).where(Message.conversation_id == conv.id, Message.role == "assistant")
        )
        assert report_msg.agent_type == "deep_research"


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
    assert done["title"] is None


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
    assert ws.sent[-1]["detail"] == "boom"


# ---------------------------------------------------------------------------
# _handle_clarification_response
# ---------------------------------------------------------------------------


async def test_handle_clarification_response_missing_content(session_factory, monkeypatch):
    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    user = await _seed_user(session_factory)
    ws = FakeWebSocket()
    await chat_ws._handle_clarification_response(ws, {"content": ""}, user, uuid.uuid4())
    assert ws.sent == [{"type": "error", "detail": "Missing 'content' in clarification response"}]


async def test_handle_clarification_response_agent_not_found(session_factory, monkeypatch):
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    ws = FakeWebSocket()
    await chat_ws._handle_clarification_response(ws, {"content": "yes", "agent": "nope"}, user, conv.id)
    assert ws.sent == [{"type": "error", "detail": "Agent 'nope' not found"}]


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
    await chat_ws._handle_clarification_response(ws, {"content": "the answer", "agent": "researcher"}, user, conv.id)

    types = [m["type"] for m in ws.sent]
    assert types == ["sources", "token", "done"]
    assert ws.sent[-1]["title"] == "Resumed Title"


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

    await chat_ws._handle_clarification_response(ws, {"content": "the answer", "agent": "researcher"}, user, conv.id)
    assert ws.sent == [{"type": "error", "detail": "resume failed"}]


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

    assert ws.sent == [{"type": "error", "detail": credits_module.BLOCKED_MESSAGE}]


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
    await chat_ws._handle_clarification_response(ws, {"content": "the answer", "agent": "researcher"}, user, conv.id)

    assert ws.sent == [{"type": "error", "detail": credits_module.BLOCKED_MESSAGE}]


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


async def test_handle_message_proceeds_when_overage_enabled_past_cap(session_factory, monkeypatch):
    from app.db import session as db_session

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)
    monkeypatch.setattr(chat_ws, "run_deep_research", _fake_run_deep_research([{"type": "report", "content": "Report"}]))

    await _seed_credit_plan(session_factory, monthly_credits=100, spend_usd=1000.0, overage_enabled=True)

    user = await _seed_user(session_factory)
    conv = await _seed_conversation(session_factory, user)
    await _seed_agent(session_factory, slug="researcher")
    ws = FakeWebSocket()

    await chat_ws._handle_message(ws, {"content": "hi", "agent": "researcher"}, user, conv.id)

    assert ws.sent[-1]["type"] == "done"
