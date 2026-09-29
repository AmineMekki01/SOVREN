"""Tests for the admin trace-viewer endpoint and its Langfuse service helper.

Note: this app's SQLite test fixtures don't enforce Postgres RLS, so a real
cross-tenant HTTP test (admin from tenant A fetching a message that belongs
to tenant B) can't be meaningfully exercised here RLS enforcement itself
is a Postgres-only guarantee tested elsewhere. The tenant-tag mismatch tests
below cover the one part of the isolation story that *is* testable at this
layer: Langfuse itself has no RLS, so `get_trace_detail` must independently
verify the trace's `tenant:<id>` tag before returning any content.
"""
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.core.security import create_access_token
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.user import UserRole
from app.domains.usage.schemas import TraceDetailOut
from app.domains.usage.services.langfuse_admin import extract_trace_id, get_trace_detail, tenant_tag



# ---------------------------------------------------------------------------
# extract_trace_id
# ---------------------------------------------------------------------------


def test_extract_trace_id_from_url():
    assert extract_trace_id("http://localhost:3000/trace/abc123") == "abc123"


def test_extract_trace_id_trailing_slash():
    assert extract_trace_id("http://localhost:3000/trace/abc123/") == "abc123"


def test_extract_trace_id_malformed_url():
    assert extract_trace_id("http://localhost:3000/not-a-trace-url") is None


# ---------------------------------------------------------------------------
# app.domains.usage.services.langfuse_admin.get_trace_detail
# ---------------------------------------------------------------------------


def _fake_observation(**overrides):
    defaults = dict(
        id="obs1",
        type="GENERATION",
        name="chat-model",
        model="glm-5.2",
        input={"prompt": "hi"},
        output={"text": "hello"},
        start_time=datetime(2026, 1, 1, tzinfo=UTC),
        end_time=datetime(2026, 1, 1, 0, 0, 2, tzinfo=UTC),
        latency=2.0,
        level="DEFAULT",
        status_message=None,
        usage=SimpleNamespace(input=10, output=20, total=30),
        total_price=0.002,
        calculated_total_cost=None,
        parent_observation_id=None,
    )
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _fake_trace(tenant_id, **overrides):
    defaults = dict(
        id="trace1",
        name="chat run",
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        latency=3.5,
        total_cost=0.01,
        input={"q": "hi"},
        output={"a": "hello"},
        tags=[tenant_tag(tenant_id)],
        observations=[_fake_observation()],
    )
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def test_get_trace_detail_unconfigured(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "langfuse_public_key", "")
    monkeypatch.setattr(settings, "langfuse_secret_key", "")
    assert get_trace_detail("trace1", uuid.uuid4()) is None


def test_get_trace_detail_fetch_fails():
    client = MagicMock()
    client.api.trace.get.side_effect = RuntimeError("langfuse down")
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        assert get_trace_detail("trace1", uuid.uuid4()) is None


def test_get_trace_detail_tenant_tag_mismatch():
    tid = uuid.uuid4()
    other_tid = uuid.uuid4()
    client = MagicMock()
    client.api.trace.get.return_value = _fake_trace(other_tid)
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        assert get_trace_detail("trace1", tid) is None


def test_get_trace_detail_happy_path():
    tid = uuid.uuid4()
    client = MagicMock()
    client.api.trace.get.return_value = _fake_trace(tid)
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        detail = get_trace_detail("trace1", tid)

    assert detail is not None
    assert detail.id == "trace1"
    # Provider cost in USD is our cost basis; the tenant-facing view only
    # ever sees billed credits (1 credit = EUR 0.01 after markup).
    assert detail.total_cost is None
    assert len(detail.observations) == 1
    obs = detail.observations[0]
    assert obs.prompt_tokens == 10
    assert obs.completion_tokens == 20
    assert obs.total_tokens == 30
    assert obs.cost is None
    # 0.002 USD * 0.92 EUR/USD * 2 markup / 0.01 EUR per credit
    assert obs.cost_credits == 0.368
    assert obs.parent_observation_id is None


def test_get_trace_detail_maps_parent_observation_id():
    tid = uuid.uuid4()
    child = _fake_observation(id="child", parent_observation_id="root-span")
    client = MagicMock()
    client.api.trace.get.return_value = _fake_trace(tid, observations=[child])
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        detail = get_trace_detail("trace1", tid)

    assert detail.observations[0].parent_observation_id == "root-span"


def test_get_trace_detail_sorts_observations_by_start_time():
    tid = uuid.uuid4()
    early = _fake_observation(id="early", start_time=datetime(2026, 1, 1, tzinfo=UTC))
    late = _fake_observation(id="late", start_time=datetime(2026, 1, 2, tzinfo=UTC))
    client = MagicMock()
    client.api.trace.get.return_value = _fake_trace(tid, observations=[late, early])
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        detail = get_trace_detail("trace1", tid)

    assert [o.id for o in detail.observations] == ["early", "late"]


def test_get_trace_detail_does_not_price_spans():
    """Langfuse aggregates child costs up the tree, so a span's total_price
    would double-count. Only generations carry a credits chip."""
    tid = uuid.uuid4()
    span = _fake_observation(id="span", type="SPAN", name="tools", usage=None, total_price=0.5)
    client = MagicMock()
    client.api.trace.get.return_value = _fake_trace(tid, observations=[span])
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        detail = get_trace_detail("trace1", tid)

    assert detail.observations[0].cost_credits is None


def test_get_trace_detail_folds_ledger_events_into_nodes():
    """cost:* and tool:* ledger events must not render as detached rows:
    tool events nest under the enclosing span, tool costs merge onto them,
    and cost_total becomes the response's total_credits."""
    tid = uuid.uuid4()
    tools_span = _fake_observation(
        id="tools-span", type="SPAN", name="tools", model=None, usage=None, total_price=None,
        start_time=datetime(2026, 1, 1, 0, 0, 5, tzinfo=UTC),
        end_time=datetime(2026, 1, 1, 0, 0, 8, tzinfo=UTC),
    )
    tool_event = _fake_observation(
        id="ev-tool", type="EVENT", name="tool:execute_code", model=None, usage=None, total_price=None,
        start_time=datetime(2026, 1, 1, 0, 0, 6, tzinfo=UTC), end_time=None,
        metadata={"tool": "execute_code", "status": "ok", "duration_ms": 900},
    )
    cost_tool = _fake_observation(
        id="ev-cost-tool", type="EVENT", name="cost:sandbox_execution", model=None, usage=None, total_price=None,
        start_time=datetime(2026, 1, 1, 0, 0, 9, tzinfo=UTC), end_time=None,
        metadata={"operation": "sandbox_execution", "billed_credits": 0.5},
    )
    cost_llm = _fake_observation(
        id="ev-cost-llm", type="EVENT", name="cost:agent_completion", model=None, usage=None, total_price=None,
        start_time=datetime(2026, 1, 1, 0, 0, 9, tzinfo=UTC), end_time=None,
        metadata={"operation": "agent_completion", "billed_credits": 1.1},
    )
    cost_total = _fake_observation(
        id="ev-total", type="EVENT", name="cost_total", model=None, usage=None, total_price=None,
        start_time=datetime(2026, 1, 1, 0, 0, 10, tzinfo=UTC), end_time=None,
        metadata={"billed_credits": 3.794, "steps": 5, "step_details": []},
    )
    client = MagicMock()
    client.api.trace.get.return_value = _fake_trace(
        tid, observations=[tools_span, tool_event, cost_tool, cost_llm, cost_total]
    )
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        detail = get_trace_detail("trace1", tid)

    assert detail.total_credits == 3.794
    names = [o.name for o in detail.observations]
    assert "cost:sandbox_execution" not in names
    assert "cost:agent_completion" not in names
    assert "cost_total" not in names

    tool_ev = next(o for o in detail.observations if o.name == "execute_code")
    assert tool_ev.parent_observation_id == "tools-span"
    assert tool_ev.metadata["billed_credits"] == 0.5

    tools_node = next(o for o in detail.observations if o.id == "tools-span")
    assert tools_node.metadata["billed_credits"] == 0.5


def test_get_trace_detail_prefers_the_tools_node_for_tool_events():
    """A tool event emitted near a node boundary must nest under 'tools',
    not under a routing helper whose window happens to contain it."""
    tid = uuid.uuid4()
    tools_span = _fake_observation(
        id="tools-span", type="SPAN", name="tools", model=None, usage=None, total_price=None,
        start_time=datetime(2026, 1, 1, 0, 0, 5, tzinfo=UTC),
        end_time=datetime(2026, 1, 1, 0, 0, 9, tzinfo=UTC),
    )
    router = _fake_observation(
        id="router-span", type="SPAN", name="_dispatch_after_tools", model=None, usage=None, total_price=None,
        start_time=datetime(2026, 1, 1, 0, 0, 7, tzinfo=UTC),
        end_time=datetime(2026, 1, 1, 0, 0, 12, tzinfo=UTC),
    )
    tool_event = _fake_observation(
        id="ev-tool", type="EVENT", name="tool:web_search", model=None, usage=None, total_price=None,
        start_time=datetime(2026, 1, 1, 0, 0, 8, tzinfo=UTC), end_time=None,
        metadata={"tool": "web_search", "status": "ok", "duration_ms": 400},
    )
    client = MagicMock()
    client.api.trace.get.return_value = _fake_trace(tid, observations=[tools_span, router, tool_event])
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        detail = get_trace_detail("trace1", tid)

    names = [o.name for o in detail.observations]
    assert "_dispatch_after_tools" not in names
    tool_ev = next(o for o in detail.observations if o.name == "web_search")
    assert tool_ev.parent_observation_id == "tools-span"


def test_get_trace_detail_compacts_tools_state_and_strips_internal_metadata():
    tid = uuid.uuid4()
    tools_span = _fake_observation(
        id="tools-span", type="SPAN", name="tools", model=None, usage=None, total_price=None,
        input={"messages": [
            {"type": "human", "content": "hi"},
            {"type": "ai", "tool_calls": [{"name": "execute_code", "args": {"code": "print(1)"}}]},
        ]},
        output={"messages": [{"type": "tool", "name": "execute_code", "content": "result text"}]},
        metadata={"langgraph_node": "tools", "tenant_id": "x", "custom": "kept"},
    )
    client = MagicMock()
    client.api.trace.get.return_value = _fake_trace(tid, observations=[tools_span])
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        detail = get_trace_detail("trace1", tid)

    obs = detail.observations[0]
    assert obs.input == {"tool_calls": [{"name": "execute_code", "args": {"code": "print(1)"}}]}
    assert obs.output == {"tool_results": [{"name": "execute_code", "content": "result text"}]}
    assert obs.metadata == {"custom": "kept"}


def test_get_trace_detail_slims_node_state_io():
    """A graph node span's input/output is the whole state dict; the tenant
    view keeps compacted messages plus scalar routing fields and drops
    identity, attachment, and registry internals."""
    tid = uuid.uuid4()
    node = _fake_observation(
        id="agent-node", type="SPAN", name="data_analyst", model=None, usage=None,
        total_price=None,
        input={
            "messages": [
                {"type": "human", "content": "hi", "id": "m1", "response_metadata": {"x": 1}},
            ],
            "mode": "quick",
            "step_count": 1,
            "user_email": "a@b.c",
            "user_allowed_slugs": ["x"],
            "_citation_registry": {"a": 1},
            "pending_attachments": [{"s3_key": "k"}],
        },
        output={
            "messages": [
                {"type": "human", "content": "hi"},
                {"type": "ai", "content": "", "tool_calls": [{"name": "web_search", "args": {"q": "x"}}],
                 "additional_kwargs": {"tool_calls": [{"function": {"name": "web_search", "arguments": "{}"}}]}},
            ],
            "step_count": 2,
        },
        metadata={"ls_model_name": "x", "checkpoint_ns": "y", "tags": ["graph:step:1"]},
    )
    client = MagicMock()
    client.api.trace.get.return_value = _fake_trace(tid, observations=[node])
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        detail = get_trace_detail("trace1", tid)

    obs = detail.observations[0]
    assert obs.input == {
        "messages": [{"type": "human", "content": "hi"}],
        "mode": "quick",
        "step_count": 1,
    }
    assert obs.output == {
        "messages": [
            {"type": "human", "content": "hi"},
            {"type": "ai", "tool_calls": [{"name": "web_search", "args": {"q": "x"}}]},
        ],
        "step_count": 2,
    }
    assert obs.metadata == {"tags": ["graph:step:1"]}


def test_get_trace_detail_decorates_tool_event_with_args_and_result():
    tid = uuid.uuid4()
    tools_span = _fake_observation(
        id="tools-span", type="SPAN", name="tools", model=None, usage=None, total_price=None,
        start_time=datetime(2026, 1, 1, 0, 0, 5, tzinfo=UTC),
        end_time=datetime(2026, 1, 1, 0, 0, 8, tzinfo=UTC),
        input={"messages": [
            {"type": "ai", "tool_calls": [
                {"name": "execute_code", "args": {"task": "Sum sales", "code": "print(1)"}},
            ]},
        ]},
        output={"messages": [
            {"type": "tool", "name": "execute_code", "content": "42"},
        ]},
    )
    tool_event = _fake_observation(
        id="ev-tool", type="EVENT", name="tool:execute_code", model=None, usage=None,
        total_price=None, input=None, output=None,
        start_time=datetime(2026, 1, 1, 0, 0, 6, tzinfo=UTC), end_time=None,
        metadata={"tool": "execute_code", "status": "ok", "duration_ms": 900},
    )
    client = MagicMock()
    client.api.trace.get.return_value = _fake_trace(tid, observations=[tools_span, tool_event])
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        detail = get_trace_detail("trace1", tid)

    ev = next(o for o in detail.observations if o.type == "EVENT")
    assert ev.parent_observation_id == "tools-span"
    assert ev.name == "execute_code"
    assert ev.input == {"task": "Sum sales", "code": "print(1)"}
    assert ev.output == "42"
    assert ev.metadata["detail"] == "Sum sales"


# ---------------------------------------------------------------------------
# GET /admin/messages/{message_id}/trace
# ---------------------------------------------------------------------------


async def _make_admin(session_factory):
    from app.core.security import hash_password
    from app.models.user import User

    async with session_factory() as session:
        user = User(email="trace-admin@example.com", password_hash=hash_password("password123"), role=UserRole.ADMIN)
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user


async def _seed_message(session_factory, user, *, trace_url=None, agent_id=None):
    async with session_factory() as session:
        convo = Conversation(user_id=user.id, title="trace test")
        session.add(convo)
        await session.commit()
        await session.refresh(convo)
        msg = Message(conversation_id=convo.id, role="assistant", content="hi", trace_url=trace_url, agent_id=agent_id)
        session.add(msg)
        await session.commit()
        await session.refresh(msg)
        return msg


@pytest.mark.asyncio
async def test_get_message_trace_requires_admin(client, auth_headers):
    res = await client.get(f"/api/admin/messages/{uuid.uuid4()}/trace", headers=auth_headers)
    assert res.status_code == 403


@pytest.mark.asyncio
async def test_get_message_trace_not_found(client, session_factory):
    admin = await _make_admin(session_factory)
    token = create_access_token(admin.id, admin.role, admin.tenant_id)
    headers = {"Authorization": f"Bearer {token}"}

    res = await client.get(f"/api/admin/messages/{uuid.uuid4()}/trace", headers=headers)
    assert res.status_code == 404


@pytest.mark.asyncio
async def test_get_message_trace_no_trace_url(client, session_factory):
    admin = await _make_admin(session_factory)
    token = create_access_token(admin.id, admin.role, admin.tenant_id)
    headers = {"Authorization": f"Bearer {token}"}
    msg = await _seed_message(session_factory, admin, trace_url=None)

    res = await client.get(f"/api/admin/messages/{msg.id}/trace", headers=headers)
    assert res.status_code == 404


@pytest.mark.asyncio
async def test_get_message_trace_malformed_trace_url(client, session_factory):
    admin = await _make_admin(session_factory)
    token = create_access_token(admin.id, admin.role, admin.tenant_id)
    headers = {"Authorization": f"Bearer {token}"}
    msg = await _seed_message(session_factory, admin, trace_url="http://localhost:3000/not-a-trace-url")

    res = await client.get(f"/api/admin/messages/{msg.id}/trace", headers=headers)
    assert res.status_code == 404


@pytest.mark.asyncio
async def test_get_message_trace_langfuse_unavailable(client, session_factory):
    admin = await _make_admin(session_factory)
    token = create_access_token(admin.id, admin.role, admin.tenant_id)
    headers = {"Authorization": f"Bearer {token}"}
    msg = await _seed_message(session_factory, admin, trace_url="http://localhost:3000/trace/abc123")

    with patch("app.domains.usage.routers.traces.get_trace_detail", return_value=None):
        res = await client.get(f"/api/admin/messages/{msg.id}/trace", headers=headers)
    assert res.status_code == 404


@pytest.mark.asyncio
async def test_get_message_trace_happy_path(client, session_factory):
    admin = await _make_admin(session_factory)
    token = create_access_token(admin.id, admin.role, admin.tenant_id)
    headers = {"Authorization": f"Bearer {token}"}
    msg = await _seed_message(
        session_factory, admin, trace_url="http://localhost:3000/trace/abc123", agent_id="hr"
    )

    fake_detail = TraceDetailOut(
        id="abc123",
        name="chat run",
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        latency=1.5,
        total_cost=0.01,
        input=None,
        output=None,
        observations=[],
    )
    with patch("app.domains.usage.routers.traces.get_trace_detail", return_value=fake_detail) as mock_get:
        res = await client.get(f"/api/admin/messages/{msg.id}/trace", headers=headers)

    assert res.status_code == 200
    body = res.json()
    assert body["id"] == "abc123"
    assert body["total_cost"] == 0.01
    assert body["conversation_id"] == str(msg.conversation_id)
    assert body["agent_id"] == "hr"
    mock_get.assert_called_once_with("abc123", admin.tenant_id)


@pytest.mark.asyncio
async def test_analyst_can_read_a_trace(client, analyst_headers, session_factory):
    admin = await _make_admin(session_factory)
    msg = await _seed_message(
        session_factory, admin, trace_url="http://localhost:3000/trace/abc123", agent_id="hr"
    )
    with patch(
        "app.domains.usage.routers.traces.get_trace_detail",
        return_value=TraceDetailOut(
            id="abc123", name="chat", timestamp=datetime(2026, 1, 1, tzinfo=UTC),
            latency=1.0, total_cost=0.01, input=None, output=None, observations=[],
        ),
    ):
        res = await client.get(f"/api/admin/messages/{msg.id}/trace", headers=analyst_headers)
    assert res.status_code == 200
