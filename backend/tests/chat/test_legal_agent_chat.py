"""End-to-end test of the legal agent's attachment routing through chat.py:
a contract attachment on a `legal`-type agent's turn routes to the review
pipeline (not generic text injection), and the resulting ContractReview is
streamed and persisted onto the assistant Message."""

import uuid
from unittest.mock import AsyncMock, patch

import pytest

from tests.conftest import seed_runtime
from langchain_core.messages import AIMessage
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langgraph.checkpoint.memory import MemorySaver
from sqlalchemy import select

from app.domains.agents.graph import builder as graph_module
from app.domains.agents.runtime import llm as llm_module
from app.domains.agents.specialties.legal_review import ClauseFinding, ContractReview
from app.domains.agents.runtime.registry import AgentSpec
from app.domains.agents.runtime.loader import AgentRuntime
from app.domains.chat.routers import chat as chat_module
from app.main import app as fastapi_app
from app.models import AgentSettings, ChatAttachment, User

pytestmark = pytest.mark.asyncio


def _fake_review() -> ContractReview:
    return ContractReview(
        critical_count=1,
        moderate_count=0,
        compliant_count=0,
        findings=[
            ClauseFinding(
                clause_id="4.2",
                clause_title="Limitation of Liability",
                contract_text_excerpt="Liability capped at fees paid.",
                verdict="critical",
                issue_explanation="Cap too low per company guidelines.",
                citations=[],
                suggested_text="Liability shall not exceed 2x annual contract value.",
            ),
        ],
    )


@pytest.fixture
async def legal_chat_env(monkeypatch, session_factory):
    monkeypatch.setattr(chat_module, "tenant_scoped_session", session_factory)
    monkeypatch.setattr("app.db.session.async_session_factory", session_factory)
    monkeypatch.setattr("app.domains.usage.services.token_tracker.tenant_scoped_session", session_factory)

    def fake_chat_model(model: str, temperature: float = 0.3, reasoning_effort=None):
        return GenericFakeChatModel(messages=iter([AIMessage(content="General legal answer.")]))

    monkeypatch.setattr(graph_module, "get_chat_model", fake_chat_model)
    monkeypatch.setattr(llm_module, "get_chat_model", fake_chat_model)
    from langchain_core.language_models.base import BaseLanguageModel
    monkeypatch.setattr(BaseLanguageModel, "get_num_tokens", lambda self, text: len(text.split()))

    async with session_factory() as session:
        session.add(AgentSettings(slug="legal", name="Legal", agent_type="legal", is_published=True))
        await session.commit()

    agent_registry = {
        "legal": AgentSpec(
            slug="legal", name="Legal", description="Legal", system_prompt="You are a legal assistant.",
            tools=[], agent_type="legal", legal_config={"guidelines_text": "No unlimited liability."},
        )
    }
    agent_settings = {
        "legal": {
            "model": None, "system_prompt": None, "connected_sources": None,
            "agent_type": "legal", "legal_config": {"guidelines_text": "No unlimited liability."},
        }
    }

    runtime = AgentRuntime()
    mock_run_review = AsyncMock(return_value=_fake_review())
    # make_agent_node's "legal" branch local-imports run_legal_review at
    # build time, binding the closure to whatever object this patch is
    # active for right now -- a later patch on the module attribute would
    # never reach the already-built node, so tests must assert against
    # this exact mock instance, not a fresh one of their own.
    with patch("app.domains.agents.specialties.legal_review.run_legal_review", mock_run_review):
        seed_runtime(runtime, agent_registry, graph_module.build_graph(
            MemorySaver(), agent_registry=agent_registry, agent_settings=agent_settings,
        ))
    fastapi_app.state.runtime = runtime
    yield session_factory, mock_run_review
    fastapi_app.state.runtime = None


async def test_contract_attachment_routes_to_review_and_persists_report(client, auth_headers, legal_chat_env):
    session_factory, mock_run_review = legal_chat_env

    async with session_factory() as session:
        user = (await session.execute(select(User).where(User.email == "tester@example.com"))).scalar_one()

    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    async with session_factory() as session:
        attachment = ChatAttachment(
            id=uuid.uuid4(),
            conversation_id=uuid.UUID(convo["id"]),
            user_id=user.id,
            filename="vendor-contract.pdf",
            mime_type="application/pdf",
            file_size=1024,
            s3_bucket="test-bucket",
            s3_key="test-key",
            extracted_text="Full contract text with a liability clause.",
        )
        session.add(attachment)
        await session.commit()
        await session.refresh(attachment)

    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "Please review this.", "agent": "legal", "attachment_ids": [str(attachment.id)]},
    )
    assert res.status_code == 200
    assert "event: contract_review" in res.text
    assert "1 critical" in res.text
    mock_run_review.assert_awaited_once()
    assert mock_run_review.await_args.kwargs["contract_filename"] == "vendor-contract.pdf"

    detail = (await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)).json()
    assistant = next(m for m in detail["messages"] if m["role"] == "assistant")
    assert assistant["contract_review"]["critical_count"] == 1
    assert assistant["contract_review"]["findings"][0]["clause_title"] == "Limitation of Liability"


async def test_no_attachment_does_not_trigger_review(client, auth_headers, legal_chat_env):
    session_factory, mock_run_review = legal_chat_env
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "What is our standard liability cap?", "agent": "legal"},
    )
    assert res.status_code == 200
    mock_run_review.assert_not_called()
    assert "General legal answer." in res.text

    detail = (await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)).json()
    assistant = next(m for m in detail["messages"] if m["role"] == "assistant")
    assert assistant["contract_review"] is None
