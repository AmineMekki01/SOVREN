"""Tests for Pydantic schemas."""

import uuid

import pytest


from app.models import Conversation, Message, User
from app.domains.agents.schemas.settings import AgentSettingCreate, AgentSettingUpdate
from app.domains.identity.schemas import LoginRequest, UserOut
from app.domains.chat.schemas import (
    ConversationDetail,
    ConversationFolderCreate,
    ConversationOut,
    MessageFeedbackCreate,
    MessageOut,
)
from app.domains.connectors.schemas import ConnectorCreate
from app.domains.knowledge.schemas import KnowledgeSourceCreate
from app.domains.settings.schemas import UploadSettingsUpdate



async def test_conversation_out_serialization(session_factory):
    async with session_factory() as session:
        user = User(email="schema@example.com", password_hash="x")
        session.add(user)
        await session.commit()
        await session.refresh(user)
        convo = Conversation(user_id=user.id, title="Test")
        session.add(convo)
        await session.commit()
        await session.refresh(convo)
        out = ConversationOut.model_validate(convo)
        assert out.id == convo.id
        assert out.title == "Test"


async def test_conversation_detail_with_messages(session_factory):
    async with session_factory() as session:
        user = User(email="detail@example.com", password_hash="x")
        session.add(user)
        await session.commit()
        await session.refresh(user)
        convo = Conversation(user_id=user.id, title="Detail Test")
        session.add(convo)
        await session.commit()
        await session.refresh(convo)
        msg = Message(conversation_id=convo.id, role="user", content="hello")
        session.add(msg)
        await session.commit()
        await session.refresh(msg)
        out = ConversationOut.model_validate(convo)
        msg_out = MessageOut.model_validate(msg)
        detail = ConversationDetail(**out.model_dump(), messages=[msg_out])
        assert len(detail.messages) == 1
        assert detail.messages[0].content == "hello"


def test_message_feedback_create_validation():
    fb = MessageFeedbackCreate(thumbs_up=True, comment="good")
    assert fb.thumbs_up is True
    assert fb.comment == "good"


def test_message_feedback_create_no_comment():
    fb = MessageFeedbackCreate(thumbs_up=False)
    assert fb.thumbs_up is False
    assert fb.comment is None


def test_agent_setting_create_validation():
    agent = AgentSettingCreate(slug="hr", name="HR")
    assert agent.slug == "hr"
    assert agent.retrieval_top_k == 5
    assert agent.visibility == "all"


def test_agent_setting_update_defaults():
    update = AgentSettingUpdate()
    assert update.retrieval_top_k == 5
    assert update.is_orchestrator is False


def test_connector_create_validation():

    secret_id = uuid.uuid4()
    conn = ConnectorCreate(
        slug="s3", name="S3", connector_type="s3",
        secret_id=secret_id,
    )
    assert conn.slug == "s3"
    assert conn.secret_id == secret_id


def test_connector_create_public_mcp_needs_no_secret():
    endpoint = "https://mcp.example.com/mcp"
    conn = ConnectorCreate(
        slug="pub", name="Pub", connector_type="mcp",
        config={"url": endpoint, "auth_type": "none"},
    )
    assert conn.secret_id is None
    assert conn.config == {"url": endpoint, "enabled": True, "auth_type": "none"}

    # Bearer MCP, non-MCP, and public-with-secret all still reject.
    with pytest.raises(ValueError):
        ConnectorCreate(slug="b1", name="B", connector_type="mcp",
                        config={"url": endpoint})
    with pytest.raises(ValueError):
        ConnectorCreate(slug="b2", name="B", connector_type="mcp")
    with pytest.raises(ValueError):
        ConnectorCreate(slug="b3", name="B", connector_type="s3")
    with pytest.raises(ValueError):
        ConnectorCreate(slug="b4", name="B", connector_type="mcp",
                        secret_id=uuid.uuid4(),
                        config={"url": endpoint, "auth_type": "none"})


def test_connector_create_mcp_requires_config_even_with_secret():
    """A bearer MCP connector with a real secret but no config must fail
    validation instead of reaching the router with config None."""
    endpoint = "https://mcp.example.com/mcp"
    secret_id = uuid.uuid4()
    with pytest.raises(ValueError):
        ConnectorCreate(slug="m1", name="M", connector_type="mcp", secret_id=secret_id)
    with pytest.raises(ValueError):
        ConnectorCreate(slug="m2", name="M", connector_type="mcp",
                        secret_id=secret_id, config=None)
    conn = ConnectorCreate(
        slug="m3", name="M", connector_type="mcp",
        secret_id=secret_id, config={"url": endpoint},
    )
    assert conn.config == {"url": endpoint, "enabled": True, "auth_type": "bearer"}


def test_knowledge_source_create_validation():
    ks = KnowledgeSourceCreate(slug="ks1", name="KS1", source_type="s3")
    assert ks.slug == "ks1"
    assert ks.config is None
    assert ks.connector_id is None


def test_upload_settings_update_partial():
    update = UploadSettingsUpdate(enabled=True)
    assert update.enabled is True
    assert update.retention_days == 30
    assert update.max_file_size_mb == 25


def test_login_request_validation():
    req = LoginRequest(email="user@example.com", password="pass")
    assert req.email == "user@example.com"


def test_user_out_from_model(session_factory):
    import asyncio

    async def _test():
        async with session_factory() as session:
            user = User(email="out@example.com", password_hash="x", role="user")
            session.add(user)
            await session.commit()
            await session.refresh(user)
            out = UserOut.model_validate(user)
            assert out.email == "out@example.com"
            assert out.role == "user"

    asyncio.get_event_loop().run_until_complete(_test())


def test_conversation_folder_create_validation():
    folder = ConversationFolderCreate(name="Work")
    assert folder.name == "Work"
    assert folder.color is None
