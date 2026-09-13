"""Tests for database models."""

import uuid

import pytest

from app.models import (
    AgentSettings,
    Conversation,
    ConversationFolder,
    Message,
    TokenUsage,
    User,
    UserRole,
)

pytestmark = pytest.mark.asyncio


async def test_conversation_defaults(session_factory):
    async with session_factory() as session:
        user = User(email="model@example.com", password_hash="x")
        session.add(user)
        await session.commit()
        await session.refresh(user)
        convo = Conversation(user_id=user.id)
        session.add(convo)
        await session.commit()
        await session.refresh(convo)
        assert convo.title is None
        assert convo.folder_id is None


async def test_message_fields(session_factory):
    async with session_factory() as session:
        user = User(email="msg@example.com", password_hash="x")
        session.add(user)
        await session.commit()
        await session.refresh(user)
        convo = Conversation(user_id=user.id)
        session.add(convo)
        await session.commit()
        await session.refresh(convo)
        msg = Message(conversation_id=convo.id, role="user", content="hello", agent_id="hr")
        session.add(msg)
        await session.commit()
        await session.refresh(msg)
        assert msg.role == "user"
        assert msg.content == "hello"
        assert msg.agent_id == "hr"
        assert msg.citations is None


async def test_contract_review_column(session_factory):
    async with session_factory() as session:
        user = User(email="legal@example.com", password_hash="x")
        session.add(user)
        await session.commit()
        await session.refresh(user)
        convo = Conversation(user_id=user.id)
        session.add(convo)
        await session.commit()
        await session.refresh(convo)
        review = {"critical_count": 1, "moderate_count": 0, "compliant_count": 2, "findings": []}
        msg = Message(conversation_id=convo.id, role="assistant", content="Reviewed.", contract_review=review)
        session.add(msg)
        await session.commit()
        await session.refresh(msg)
        assert msg.contract_review == review


async def test_agent_settings_defaults(session_factory):
    async with session_factory() as session:
        agent = AgentSettings(slug="test-agent", is_published=False, allow_uploads=True)
        session.add(agent)
        await session.commit()
        await session.refresh(agent)
        assert agent.slug == "test-agent"
        assert agent.visibility == "all"
        assert agent.is_published is False


async def test_legal_config_column(session_factory):
    async with session_factory() as session:
        config = {"guidelines_text": "Do not accept unlimited liability.", "guidelines_filename": "guidelines.pdf"}
        agent = AgentSettings(slug="legal-agent", agent_type="legal", legal_config=config)
        session.add(agent)
        await session.commit()
        await session.refresh(agent)
        assert agent.legal_config == config


async def test_token_usage_cost_calculation(session_factory):
    async with session_factory() as session:
        user = User(email="tu@example.com", password_hash="x")
        session.add(user)
        await session.commit()
        await session.refresh(user)
        usage = TokenUsage(
            user_id=user.id,
            agent_slug="hr",
            model="glm-5.2",
            input_tokens=1000,
            output_tokens=500,
            total_tokens=1500,
            estimated_cost_usd=0.002,
        )
        session.add(usage)
        await session.commit()
        await session.refresh(usage)
        assert usage.estimated_cost_usd == 0.002


async def test_connector_encrypted_field(session_factory):
    from sqlalchemy import select

    from app.models import Connector, Secret
    async with session_factory() as session:
        secret = Secret(
            slug="test-secret",
            name="Test Secret",
            secret_type="s3",
            credentials_encrypted="encrypted-string-here",
        )
        session.add(secret)
        await session.flush()
        conn = Connector(
            slug="test-conn",
            name="Test",
            connector_type="s3",
            secret_id=secret.id,
        )
        session.add(conn)
        await session.commit()

        loaded = await session.scalar(select(Connector).where(Connector.slug == "test-conn"))
        assert loaded.secret.credentials_encrypted == "encrypted-string-here"


async def test_knowledge_source_fields(session_factory):
    from app.models import KnowledgeSource
    async with session_factory() as session:
        ks = KnowledgeSource(slug="test-ks", name="Test KS", source_type="s3")
        session.add(ks)
        await session.commit()
        await session.refresh(ks)
        assert ks.slug == "test-ks"
        assert ks.source_type == "s3"
        assert ks.status == "pending"


async def test_user_role_enum():
    assert UserRole.USER == "user"
    assert UserRole.ADMIN == "admin"


def test_all_tenant_owned_models_have_tenant_id():
    import app.models
    from app.db.base import Base
    owned = {
        "users", "agent_settings", "agent_versions", "agent_workflows", "agent_skills",
        "skills", "agent_memories",
        "agent_eval_tests", "agent_eval_test_sets", "agent_eval_runs", "agent_eval_results",
        "agent_eval_schedules", "conversations", "conversation_folders", "messages",
        "chat_attachments", "message_feedback", "feedback_attachments", "connectors",
        "secrets", "knowledge_sources", "token_usage", "upload_settings",
        "llm_connections", "llm_connection_models",
    }
    tables = Base.metadata.tables
    missing = [t for t in owned if "tenant_id" not in tables[t].columns]
    assert not missing, f"missing tenant_id: {missing}"


async def test_tenant_and_settings_link(session_factory):
    from app.models.tenant import Tenant
    from app.models.llm_settings import LLMSettings
    async with session_factory() as s:
        t = Tenant(slug="acme", name="Acme")
        s.add(t)
        await s.flush()
        s.add(LLMSettings(tenant_id=t.id))
        await s.commit()
        assert t.status == "active"
