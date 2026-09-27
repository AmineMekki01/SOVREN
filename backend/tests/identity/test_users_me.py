"""Tests for the self-serve user data export/erasure endpoints."""
import pytest

pytestmark = pytest.mark.asyncio


async def _seed_conversation_with_a_message(session_factory, user_id):
    from app.models import Conversation, Message

    async with session_factory() as session:
        convo = Conversation(user_id=user_id, title="Test convo")
        session.add(convo)
        await session.flush()
        msg = Message(
            conversation_id=convo.id, role="user", content="Hello there",
        )
        session.add(msg)
        await session.commit()
        return convo.id


async def test_export_includes_own_conversations_and_messages(
    client, create_test_user, session_factory
):
    from app.core.security import create_access_token

    user = await create_test_user("exporter@example.com", "pass123")
    await _seed_conversation_with_a_message(session_factory, user.id)
    token = create_access_token(user.id, user.role, user.tenant_id)
    headers = {"Authorization": f"Bearer {token}"}

    res = await client.get("/api/users/me/export-data", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert "exported_at" in body
    assert len(body["conversations"]) == 1
    assert body["conversations"][0]["title"] == "Test convo"
    assert body["conversations"][0]["messages"][0]["content"] == "Hello there"
    assert body["memories"] == []
    assert body["feedback"] == []


async def test_export_never_includes_another_users_conversations(
    client, create_test_user, session_factory
):
    from app.core.security import create_access_token

    other = await create_test_user("other-owner@example.com", "pass123")
    await _seed_conversation_with_a_message(session_factory, other.id)

    user = await create_test_user("exporter2@example.com", "pass123")
    token = create_access_token(user.id, user.role, user.tenant_id)
    headers = {"Authorization": f"Bearer {token}"}

    res = await client.get("/api/users/me/export-data", headers=headers)
    assert res.status_code == 200
    assert res.json()["conversations"] == []


async def test_export_requires_authentication(client):
    res = await client.get("/api/users/me/export-data")
    assert res.status_code == 401


async def _headers_for(user):
    from app.core.security import create_access_token

    token = create_access_token(user.id, user.role, user.tenant_id)
    return {"Authorization": f"Bearer {token}"}


async def test_delete_rejects_wrong_password(client, create_test_user):
    user = await create_test_user("wrongpass@example.com", "correctpass123")
    headers = await _headers_for(user)

    res = await client.request(
        "DELETE", "/api/users/me/data", headers=headers,
        json={"password": "wrong-password"},
    )
    assert res.status_code == 401


async def test_clear_my_data_is_rate_limited(client, create_test_user, monkeypatch):
    from app.core.config import settings as app_settings

    monkeypatch.setattr(app_settings, "rate_limit_actions", "2/minute")
    user = await create_test_user("ratelimited@example.com", "correctpass123")
    headers = await _headers_for(user)

    for _ in range(2):
        res = await client.request(
            "DELETE", "/api/users/me/data", headers=headers,
            json={"password": "wrong-password"},
        )
        assert res.status_code == 401

    res = await client.request(
        "DELETE", "/api/users/me/data", headers=headers,
        json={"password": "wrong-password"},
    )
    assert res.status_code == 429


async def test_delete_wipes_conversations_memories_and_feedback(
    client, create_test_user, session_factory
):
    from sqlalchemy import select
    from app.models import AgentMemory, Conversation, Message, MessageFeedback

    user = await create_test_user("deleter@example.com", "correctpass123")
    convo_id = await _seed_conversation_with_a_message(session_factory, user.id)

    async with session_factory() as session:
        msg = await session.scalar(select(Message).where(Message.conversation_id == convo_id))
        session.add(AgentMemory(
            user_id=user.id, agent_slug="chat", category="fact",
            content="Likes dark mode", conversation_id=convo_id,
        ))
        session.add(MessageFeedback(
            message_id=msg.id, conversation_id=convo_id, user_id=user.id,
            agent_id="chat", thumbs_up=True,
        ))
        await session.commit()

    headers = await _headers_for(user)
    res = await client.request(
        "DELETE", "/api/users/me/data", headers=headers,
        json={"password": "correctpass123"},
    )
    assert res.status_code == 204

    async with session_factory() as session:
        assert (await session.scalar(
            select(Conversation).where(Conversation.user_id == user.id)
        )) is None
        assert (await session.scalar(
            select(Message).where(Message.conversation_id == convo_id)
        )) is None
        assert (await session.scalar(
            select(AgentMemory).where(AgentMemory.user_id == user.id)
        )) is None
        assert (await session.scalar(
            select(MessageFeedback).where(MessageFeedback.user_id == user.id)
        )) is None


async def test_delete_never_touches_token_usage(client, create_test_user, session_factory):
    from sqlalchemy import select
    from app.models import TokenUsage

    user = await create_test_user("keepusage@example.com", "correctpass123")
    async with session_factory() as session:
        session.add(TokenUsage(
            user_id=user.id, agent_slug="chat", model="glm-5.2",
            input_tokens=10, output_tokens=5, total_tokens=15,
        ))
        await session.commit()

    headers = await _headers_for(user)
    await client.request(
        "DELETE", "/api/users/me/data", headers=headers,
        json={"password": "correctpass123"},
    )

    async with session_factory() as session:
        row = await session.scalar(select(TokenUsage).where(TokenUsage.user_id == user.id))
        assert row is not None, "token_usage must survive -- it's billing data, not personal content"


async def test_delete_removes_s3_objects_for_attachments(
    client, create_test_user, session_factory, monkeypatch
):
    from unittest.mock import MagicMock
    from sqlalchemy import select
    from app.models import ChatAttachment, Connector, Secret, UploadSettings

    user = await create_test_user("s3deleter@example.com", "correctpass123")
    convo_id = await _seed_conversation_with_a_message(session_factory, user.id)

    async with session_factory() as session:
        secret = Secret(
            slug="s3-test", name="S3 test", secret_type="s3",
            credentials_encrypted="unused-in-this-test",
        )
        session.add(secret)
        await session.flush()
        connector = Connector(
            slug="s3-uploads", name="S3 uploads", connector_type="s3", secret_id=secret.id,
        )
        session.add(connector)
        await session.flush()
        session.add(UploadSettings(s3_connector_id=connector.id, s3_bucket="test-bucket"))
        session.add(ChatAttachment(
            conversation_id=convo_id, user_id=user.id, filename="doc.pdf",
            s3_bucket="test-bucket", s3_key="uploads/doc.pdf",
        ))
        await session.commit()

    mock_s3 = MagicMock()
    monkeypatch.setattr("app.domains.identity.routers.users_me.get_connector_credentials", lambda c: {
        "access_key": "x", "secret_key": "y", "region": "eu-west-3", "endpoint_url": None,
    })
    monkeypatch.setattr("boto3.client", lambda *a, **kw: mock_s3)

    headers = await _headers_for(user)
    res = await client.request(
        "DELETE", "/api/users/me/data", headers=headers,
        json={"password": "correctpass123"},
    )
    assert res.status_code == 204
    mock_s3.delete_object.assert_called_once_with(Bucket="test-bucket", Key="uploads/doc.pdf")

    async with session_factory() as session:
        assert (await session.scalar(
            select(ChatAttachment).where(ChatAttachment.user_id == user.id)
        )) is None


async def test_delete_removes_qdrant_vectors_for_memories(
    client, create_test_user, session_factory, monkeypatch
):
    from unittest.mock import AsyncMock, MagicMock
    from sqlalchemy import select
    from app.models import AgentMemory

    user = await create_test_user("qdrantdeleter@example.com", "correctpass123")
    async with session_factory() as session:
        session.add(AgentMemory(
            user_id=user.id, agent_slug="chat", category="fact",
            content="Prefers concise answers", qdrant_point_id="test-point-id",
        ))
        await session.commit()

    mock_qdrant = MagicMock()
    mock_qdrant.delete = AsyncMock()
    monkeypatch.setattr("app.domains.agents.services.memory._get_qdrant", lambda: mock_qdrant)

    headers = await _headers_for(user)
    res = await client.request(
        "DELETE", "/api/users/me/data", headers=headers,
        json={"password": "correctpass123"},
    )
    assert res.status_code == 204
    assert mock_qdrant.delete.await_count == 2
    selectors = [c.kwargs["points_selector"] for c in mock_qdrant.delete.await_args_list]
    assert any(getattr(s, "points", None) == ["test-point-id"] for s in selectors)

    async with session_factory() as session:
        assert (await session.scalar(
            select(AgentMemory).where(AgentMemory.user_id == user.id)
        )) is None


async def test_delete_is_audited(client, create_test_user, session_factory):
    from sqlalchemy import select
    from app.models.audit_log import AuditLog

    user = await create_test_user("auditeddelete@example.com", "correctpass123")
    headers = await _headers_for(user)
    await client.request(
        "DELETE", "/api/users/me/data", headers=headers,
        json={"password": "correctpass123"},
    )

    async with session_factory() as session:
        entry = await session.scalar(
            select(AuditLog).where(AuditLog.action == "user.data_erasure_self")
        )
        assert entry is not None
        assert entry.target_id == str(user.id)
