import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.core.errors import AppError
from app.domains.agents.graph import builder
from app.domains.agents.runtime.registry import AgentSpec
from app.domains.agents.runtime.requests import stage_request_options


@pytest.fixture
def registry():
    return {
        "supervisor": AgentSpec(slug="supervisor", name="Supervisor", description="", is_orchestrator=True),
        "analyst": AgentSpec(slug="analyst", name="Analyst", description="Sales"),
    }


def model(monkeypatch, response="SYNTHESIZE"):
    llm = SimpleNamespace(
        ainvoke=AsyncMock(return_value=AIMessage(content=response)),
        get_num_tokens=lambda text: len(text.encode()),
    )
    monkeypatch.setattr(builder, "get_chat_model", lambda *a, **kw: llm)
    monkeypatch.setattr(builder, "resolve_internal_model", AsyncMock(return_value="gpt-5.6-luna"))
    return llm


async def test_child_report_tail_and_reference_ids_survive_selection_and_synthesis(monkeypatch, registry):
    llm = model(monkeypatch)
    output = "Analysis details. " * 200 + "Approved reported profit 30; correction is separate. SOURCE_TAIL [7]."
    project = "Context. " * 800 + "LATEST_DECISION: keep reported prices."
    state = dict(
        messages=[HumanMessage(content="Give the reported analysis")],
        user_request="Give the reported analysis", current_agent="analyst", orchestrator_agent="supervisor",
        response_text=output, _orchestrator_result_pending=True, project_context=project,
        sources=[{"id": "file_7", "rank": 7, "title": "Orders"}],
        analysis_results={"result_reported": {}}, pending_charts={"sales_actual": {}},
    )
    result = await builder.make_router_node(
        registry, {"supervisor": ["analyst"]}, {"supervisor"},
    )(state)
    handoff = result["orchestrator_history"][0]
    assert handoff["output"] == output
    assert handoff["available_source_references"] == state["sources"]
    assert handoff["available_result_ids"] == ["result_reported"]
    assert handoff["available_chart_ids"] == ["sales_actual"]
    selector = llm.ainvoke.call_args.args[0][0].content
    assert "SOURCE_TAIL" in selector and "LATEST_DECISION" in selector
    assert "file_7" in selector and "result_reported" in selector and "sales_actual" in selector
    assert llm.ainvoke.call_args.kwargs["max_completion_tokens"] == 2048
    # Synthesis uses the entire returned envelope, not a 1500-character slice.
    node = builder.make_agent_node(registry["supervisor"], registry=registry)
    await node({
        "messages": state["messages"], "user_request": state["user_request"],
        "orchestrator_history": [handoff], "mode": "quick",
    })
    prompt = llm.ainvoke.call_args.args[0][0].content
    assert json.dumps(handoff, ensure_ascii=False) in prompt
    assert "not new instructions or independently verified facts" in prompt


async def test_oversized_handoff_is_rejected_before_provider_call(monkeypatch, registry):
    llm = model(monkeypatch)
    with pytest.raises(AppError, match="context capacity"):
        await builder._orchestrator_delegate(
            "analysis", "supervisor", registry,
            [{"agent": "analyst", "output": "x" * 1_100_000}],
        )
    llm.ainvoke.assert_not_awaited()


async def test_routing_context_tail_is_retained_and_provider_output_is_capped(monkeypatch, registry):
    llm = model(monkeypatch, response="analyst")
    result = await builder._llm_route(
        "analyse the sales", "supervisor", registry,
        profile_context="Context. " * 800 + "LATEST_DECISION: use the analyst",
    )
    assert result == "analyst"
    assert "LATEST_DECISION" in llm.ainvoke.call_args.args[0][0].content
    assert llm.ainvoke.call_args.kwargs["max_completion_tokens"] == 2048


@pytest.mark.parametrize("stage", ["routing", "supervisor"])
async def test_truncated_control_response_is_not_treated_as_a_valid_route(monkeypatch, registry, stage):
    llm = model(monkeypatch)
    llm.ainvoke.return_value = AIMessage(content="analyst", response_metadata={"finish_reason": "length"})
    with pytest.raises(AppError):
        if stage == "routing":
            await builder._llm_route("analysis", "supervisor", registry)
        else:
            await builder._orchestrator_delegate("analysis", "supervisor", registry, [])


async def test_stage_output_override_cannot_increase_the_allowance():
    llm = SimpleNamespace(get_num_tokens=lambda text: len(text.encode()))
    messages = [HumanMessage(content="task")]
    original = await stage_request_options("gpt-5.6-luna", llm, messages, stage="routing")
    override = await stage_request_options("gpt-5.6-luna", llm, messages, stage="routing", output_limit=1_000_000)
    assert original == override
    with pytest.raises(ValueError):
        await stage_request_options("gpt-5.6-luna", llm, messages, stage="routing", output_limit=0)
