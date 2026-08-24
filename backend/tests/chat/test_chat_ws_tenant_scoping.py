"""WebSocket chat never went through TenantMiddleware (it only handles ASGI
scope type "http") and opened its DB sessions via async_session_factory()
directly, bypassing get_db() entirely. So the whole path ran with no tenant
in context: no RLS, and no tenant_id auto-stamp -- every Message insert on a
WebSocket deep-research turn failed a NOT NULL constraint, on every single
message, not intermittently.
"""

import uuid

import pytest

from app.core.redis_state import store_exchange_code
from app.core.security import create_access_token, hash_password


async def _issue_ticket(token: str, ticket: str = "test-ticket") -> str:
    """_authenticate_ws now redeems a one-time ticket for the real token
    (see SEC-07 / create_ws_ticket) rather than trusting a token straight
    off the URL -- these tests mint that mapping directly, the way
    POST /auth/ws-ticket would."""
    await store_exchange_code(ticket, token, ttl_seconds=60)
    return ticket


@pytest.mark.asyncio
async def test_authenticate_ws_extracts_tenant_id_from_the_token(session_factory, monkeypatch):
    from app.domains.chat.routers import ws as chat_ws
    from app.models import User

    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)

    tid = uuid.uuid4()
    async with session_factory() as s:
        user = User(id=uuid.uuid4(), email="wsauth@example.com",
                    password_hash=hash_password("x"), tenant_id=tid)
        s.add(user)
        await s.commit()
        await s.refresh(user)

    token = create_access_token(user.id, user.role, tid)
    ticket = await _issue_ticket(token)

    class FakeWebSocket:
        query_params = {"ticket": ticket}

    result = await chat_ws._authenticate_ws(FakeWebSocket())
    assert result is not None
    got_user, got_tenant = result
    assert got_user.id == user.id
    assert got_tenant == tid


@pytest.mark.asyncio
async def test_authenticate_ws_rejects_a_reused_ticket(session_factory, monkeypatch):
    from app.domains.chat.routers import ws as chat_ws
    from app.models import User

    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)

    tid = uuid.uuid4()
    async with session_factory() as s:
        user = User(id=uuid.uuid4(), email="wsreuse@example.com",
                    password_hash=hash_password("x"), tenant_id=tid)
        s.add(user)
        await s.commit()
        await s.refresh(user)

    token = create_access_token(user.id, user.role, tid)
    ticket = await _issue_ticket(token)

    class FakeWebSocket:
        query_params = {"ticket": ticket}

    assert await chat_ws._authenticate_ws(FakeWebSocket()) is not None
    assert await chat_ws._authenticate_ws(FakeWebSocket()) is None


@pytest.mark.asyncio
async def test_authenticate_ws_rejects_when_user_missing(session_factory, monkeypatch):
    from app.domains.chat.routers import ws as chat_ws

    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)
    token = create_access_token(uuid.uuid4(), "user", uuid.uuid4())
    ticket = await _issue_ticket(token)

    class FakeWebSocket:
        query_params = {"ticket": ticket}

    assert await chat_ws._authenticate_ws(FakeWebSocket()) is None


@pytest.mark.asyncio
async def test_authenticate_ws_rejects_a_deactivated_user(session_factory, monkeypatch):
    from app.domains.chat.routers import ws as chat_ws
    from app.models import User

    monkeypatch.setattr(chat_ws, "async_session_factory", session_factory)

    tid = uuid.uuid4()
    async with session_factory() as s:
        user = User(id=uuid.uuid4(), email="wsdeactivated@example.com",
                    password_hash=hash_password("x"), tenant_id=tid, is_active=False)
        s.add(user)
        await s.commit()
        await s.refresh(user)

    token = create_access_token(user.id, user.role, tid)
    ticket = await _issue_ticket(token)

    class FakeWebSocket:
        query_params = {"ticket": ticket}

    assert await chat_ws._authenticate_ws(FakeWebSocket()) is None


@pytest.mark.asyncio
async def test_authenticate_ws_rejects_an_unknown_ticket():
    from app.domains.chat.routers import ws as chat_ws

    class FakeWebSocket:
        query_params = {"ticket": "never-issued"}

    assert await chat_ws._authenticate_ws(FakeWebSocket()) is None


@pytest.mark.asyncio
async def test_authenticate_ws_rejects_missing_ticket():
    from app.domains.chat.routers import ws as chat_ws

    class FakeWebSocket:
        query_params: dict = {}

    assert await chat_ws._authenticate_ws(FakeWebSocket()) is None


@pytest.mark.asyncio
async def test_message_insert_succeeds_once_tenant_context_is_set(session_factory, monkeypatch):
    """The actual regression: without tenant context, this insert raised
    NotNullViolationError on every WebSocket deep-research message."""
    from app.core.tenant_context import reset_current_tenant, set_current_tenant
    from app.db import session as db_session
    from app.models import Message, Conversation, User, Tenant

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)

    tid = uuid.uuid4()
    async with session_factory() as s:
        s.add(Tenant(id=tid, slug="wstest", name="WS Test"))
        user = User(id=uuid.uuid4(), email="wsmsg@example.com",
                    password_hash=hash_password("x"), tenant_id=tid)
        s.add(user)
        await s.flush()
        convo = Conversation(id=uuid.uuid4(), user_id=user.id, tenant_id=tid)
        s.add(convo)
        await s.commit()
        await s.refresh(convo)

    token = set_current_tenant(tid)
    try:
        async with db_session.tenant_scoped_session() as s:
            msg = Message(conversation_id=convo.id, role="user", content="hello")
            s.add(msg)
            await s.commit()
            await s.refresh(msg)
            assert msg.tenant_id == tid
    finally:
        reset_current_tenant(token)


@pytest.mark.asyncio
async def test_message_insert_fails_without_tenant_context(session_factory, monkeypatch):
    """Pins the bug itself: skip the fix (no tenant set) and the same insert
    that chat_ws.py performs raises the exact NOT NULL violation reported.

    conftest.py's autouse fixture always puts SOME tenant in context for
    every test, which would otherwise mask this -- the insert would succeed,
    just silently stamped with the wrong (ambient) tenant_id instead of
    failing. That autouse tenant has to be explicitly cleared here to
    reproduce the actual pre-fix scenario: no tenant in context at all.
    """
    from app.core.tenant_context import set_current_tenant, reset_current_tenant
    from app.db import session as db_session
    from app.models import Message, Conversation, User, Tenant
    from sqlalchemy.exc import IntegrityError

    monkeypatch.setattr(db_session, "async_session_factory", session_factory)

    tid = uuid.uuid4()
    async with session_factory() as s:
        s.add(Tenant(id=tid, slug="wstest2", name="WS Test 2"))
        user = User(id=uuid.uuid4(), email="wsmsg2@example.com",
                    password_hash=hash_password("x"), tenant_id=tid)
        s.add(user)
        await s.flush()
        convo = Conversation(id=uuid.uuid4(), user_id=user.id, tenant_id=tid)
        s.add(convo)
        await s.commit()
        await s.refresh(convo)

    no_tenant_token = set_current_tenant(None)  # simulate chat_ws.py before the fix
    try:
        with pytest.raises(IntegrityError):
            async with db_session.tenant_scoped_session() as s:
                msg = Message(conversation_id=convo.id, role="user", content="hello")
                s.add(msg)
                await s.commit()
    finally:
        reset_current_tenant(no_tenant_token)
