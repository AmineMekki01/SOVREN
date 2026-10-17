"""Tests for the legal agent's dispatch inside make_agent_node: review pipeline
when a contract is pending, plain standard-agent chat otherwise."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.domains.agents.runtime.catalogue import DEFAULT_MODEL
from app.domains.agents.specialties.legal_review import ClauseFinding, ContractReview
from app.domains.agents.runtime.registry import AgentSpec

pytestmark = pytest.mark.asyncio


def _legal_spec() -> AgentSpec:
    return AgentSpec(
        slug="legal",
        name="legal",
        description="legal test agent",
        system_prompt="You are a legal assistant.",
        default_model=DEFAULT_MODEL,
        tools=[],
        is_orchestrator=False,
        is_router=False,
        routes_to=[],
        agent_type="legal",
        research_config=None,
        legal_config={"guidelines_text": "No unlimited liability.", "guidelines_filename": "guidelines.pdf"},
    )


def _mock_llm() -> MagicMock:
    llm = MagicMock()
    llm.get_num_tokens.return_value = 10
    llm.ainvoke = AsyncMock(return_value=AIMessage(content="General legal answer."))
    llm.bind_tools = MagicMock(return_value=llm)
    return llm


async def test_legal_agent_routes_to_review_pipeline_when_contract_pending():
    from app.domains.agents.graph.builder import make_agent_node

    review = ContractReview(
        critical_count=1,
        moderate_count=0,
        compliant_count=1,
        findings=[
            ClauseFinding(
                clause_id="4.2",
                clause_title="Limitation of Liability",
                contract_text_excerpt="Liability capped at fees paid.",
                verdict="critical",
                issue_explanation="Cap too low.",
                citations=[],
                suggested_text="Liability shall not exceed 2x annual contract value.",
            ),
        ],
    )
    mock_run_review = AsyncMock(return_value=review)

    with patch("app.domains.agents.specialties.legal_review.run_legal_review", mock_run_review):
        node = make_agent_node(_legal_spec(), agent_type="legal", legal_config=_legal_spec().legal_config)
        state = {
            "messages": [HumanMessage(content="Please review this contract.")],
            "pending_contract_review": {"filename": "vendor.pdf", "extracted_text": "Full contract text..."},
        }
        result = await node(state)

    mock_run_review.assert_awaited_once_with(
        contract_text="Full contract text...",
        contract_filename="vendor.pdf",
        config=mock_run_review.await_args.kwargs["config"],
        agent_slug="legal",
        user_id=None,
        conversation_id=None,
        project_context="",
    )
    assert result["contract_review"] == review.model_dump()
    assert "1 critical" in result["response_text"]


async def test_legal_agent_falls_back_to_standard_chat_without_attachment(monkeypatch):
    from app.domains.agents.graph import builder as graph_module

    mock_llm = _mock_llm()
    monkeypatch.setattr(graph_module, "get_chat_model", MagicMock(return_value=mock_llm))
    mock_run_review = AsyncMock()

    spec = _legal_spec()
    with patch("app.domains.agents.specialties.legal_review.run_legal_review", mock_run_review):
        node = graph_module.make_agent_node(
            spec, agent_type="legal", legal_config=spec.legal_config, registry={"legal": spec},
        )
        state = {
            "messages": [HumanMessage(content="What are our standard payment terms?")],
            "pending_contract_review": None,
        }
        result = await node(state)

    mock_run_review.assert_not_called()
    assert "contract_review" not in result
    assert result["response_text"] == "General legal answer."
