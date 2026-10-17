from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.core.errors import AppError, ErrorCode
from app.domains.agents.runtime import requests
from app.domains.agents.specialties import deep_research, legal_review

pytestmark = pytest.mark.asyncio


@pytest.fixture
def model(monkeypatch):
    model = MagicMock()
    model.get_num_tokens.side_effect = len
    model.bind_tools.return_value = model
    model.with_structured_output.return_value = model
    model.ainvoke = AsyncMock(return_value=AIMessage(content="done"))
    model.astream = MagicMock()
    monkeypatch.setattr(deep_research, "get_chat_model", lambda *a, **kw: model)
    monkeypatch.setattr(legal_review, "get_chat_model", lambda *a, **kw: model)
    monkeypatch.setattr(requests, "resolve_runtime_context_window", AsyncMock(return_value=4000))
    return model


@pytest.mark.parametrize(
    "stage",
    [
        "supervisor",
        "researcher",
        "compress_research",
        "final_report_generation",
        "write_research_brief",
        "clarify_with_user",
    ],
)
async def test_every_research_stage_blocks_oversized_evidence_before_provider_call(stage, model):
    text = "required evidence " * 10000
    messages = [HumanMessage(content=text)]
    state = {
        "messages": messages,
        "supervisor_messages": messages,
        "researcher_messages": messages,
        "notes": [text],
        "research_brief": "task",
    }
    with pytest.raises(AppError) as caught:
        await getattr(deep_research, stage)(state, deep_research.DeepResearchConfig())
    assert caught.value.public.code == ErrorCode.INVALID_REQUEST
    model.ainvoke.assert_not_awaited()
    assert state["messages"][0].content == text


async def test_full_legal_contract_and_schema_are_counted_without_silent_truncation(model):
    with pytest.raises(AppError, match="Required evidence was not discarded"):
        await legal_review.run_legal_review(
            "contract" * 10000, "contract.pdf", legal_review.LegalReviewConfig()
        )
    model.ainvoke.assert_not_awaited()


async def test_streaming_report_checks_budget_before_streaming(model):
    chunks = [
        chunk
        async for chunk in deep_research._stream_final_report(
            {"notes": ["evidence" * 10000]},
            deep_research.DeepResearchConfig(),
        )
    ]
    assert "Partial report" in "".join(chunks)
    model.astream.assert_not_called()


async def test_truncated_structured_review_is_not_accepted_as_complete(model, monkeypatch):
    monkeypatch.setattr(requests, "resolve_runtime_context_window", AsyncMock(return_value=262144))
    model.ainvoke.return_value = {
        "raw": AIMessage(content="{}", response_metadata={"finish_reason": "length"}),
        "parsed": legal_review._ReviewFindings(findings=[]),
        "parsing_error": None,
    }
    with pytest.raises(AppError, match="output limit"):
        await legal_review.run_legal_review(
            "full text", "contract.pdf", legal_review.LegalReviewConfig()
        )
    assert model.ainvoke.call_args.kwargs["max_tokens"] > 8192
