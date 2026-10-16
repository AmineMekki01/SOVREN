"""Full wire requests, output limits and conservative tokenizer fallback."""

import asyncio
from unittest.mock import Mock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import StructuredTool

from app.domains.agents.graph.context import HistoryBudgetError, RequestBudget, request_tokens
from app.domains.agents.runtime.llm import (
    _ConcurrencyLimitedChatModel,
    _TenantLocalChatModel,
    output_token_kwargs,
)


class Counter:
    def get_num_tokens(self, text):
        return len(text)


def test_wire_count_includes_legacy_arguments_results_and_tool_definitions():
    messages = [SystemMessage(content="policy"), HumanMessage(content="question")]
    baseline = request_tokens(messages, [], Counter())
    messages += [
        AIMessage(
            content="", additional_kwargs={"function_call": {"name": "fn", "arguments": "x" * 8000}}
        ),
        ToolMessage(content="r" * 6000, tool_call_id="id"),
    ]
    fn = StructuredTool.from_function(lambda query: query, name="fn", description="schema" * 1000)
    assert request_tokens(messages, [fn], Counter()) > baseline + 20000


@pytest.mark.parametrize(
    "model,parameter",
    [
        ("gpt-5.6-luna", "max_completion_tokens"),
        ("claude-haiku-4-5", "max_tokens"),
        ("mistral-large-2512", "max_tokens"),
        ("glm-5.2", "max_tokens"),
        ("local:customer", "max_tokens"),
    ],
)
def test_output_limit_uses_one_supported_parameter(model, parameter):
    assert output_token_kwargs(model, 8192) == {parameter: 8192}


def test_detailed_reports_and_reasoning_have_room_without_exceeding_provider_limit():
    normal = RequestBudget.for_model("gpt-5.6-luna", 1_050_000, "deep", "standard")
    analyst = RequestBudget.for_model("gpt-5.6-luna", 1_050_000, "deep", "data_analysis")
    small = RequestBudget.for_model("glm-5.2", 262144, "deep", "data_analysis")
    assert analyst.output > normal.output >= 16384
    assert small.output == 16000
    with pytest.raises(HistoryBudgetError):
        normal.check([HumanMessage(content="x" * normal.window)], [], Counter())


def test_unknown_tokenizer_fallback_covers_multibyte_text(monkeypatch):
    import litellm

    monkeypatch.setattr(litellm, "token_counter", Mock(side_effect=ValueError("unknown model")))
    text = "会計📊" * 50
    wrapper = _ConcurrencyLimitedChatModel(Mock(), asyncio.Semaphore(1), "unknown")
    assert wrapper.get_num_tokens(text) == len(text.encode("utf-8"))
    assert _TenantLocalChatModel("local:customer", 0).get_num_tokens(text) == len(
        text.encode("utf-8")
    )
