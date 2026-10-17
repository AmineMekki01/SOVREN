import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.domains.agents.graph import builder
from app.domains.agents.graph.grounding import grounding_context
from app.domains.agents.runtime.registry import AgentSpec


def test_output_inventory_uses_exact_runtime_ids_and_never_treats_metadata_as_evidence():
    state = {
        "pending_charts": {"sales_2025": {}, "../escape": {}},
        "sources": [{"rank": 7}, {"rank": 7}, {"rank": True}, {"title": "Unranked"}],
    }
    text = grounding_context(state)
    inventory = json.loads(text.split("evidence):\n")[1])
    assert inventory["renderable_chart_ids"] == ["sales_2025"]
    assert inventory["registered_citation_ranks"] == [7]
    assert not inventory["source_index_complete"]
    assert inventory["source_index"] == []
    assert 'renderable_chart_ids": []' in grounding_context(state, uploads_allowed=False)


@pytest.mark.asyncio
async def test_real_agent_node_keeps_current_request_separate_from_historical_background(
    monkeypatch,
):
    model = MagicMock()
    model.get_num_tokens.side_effect = lambda text: len(text.encode())
    model.ainvoke = AsyncMock(
        return_value=AIMessage(content="The applicable Tbibi limit is 1100 MAD [4].")
    )
    monkeypatch.setattr(builder, "get_chat_model", lambda *a, **kw: model)
    spec = AgentSpec(slug="probe", name="Probe", description="")
    node = builder.make_agent_node(
        spec, registry={spec.slug: spec}, settings_map={spec.slug: {"memory_enabled": True}}
    )
    current = "I mean Tbibi, what is the hotel limit?"
    result = await node(
        {
            "messages": [HumanMessage(content=current)],
            "user_request": current,
            "memory_pipeline_enabled": True,
            "user_profile_context": "Employer: SeqOne",
            "sources": [{"rank": 4, "id": "policy_tbibi", "title": "Tbibi policy"}],
            "mode": "quick",
        }
    )
    messages = model.ainvoke.call_args.args[0]
    assert messages[-1].content == current
    assert '<historical_background kind="user_profile_context">' in messages[0].content
    assert "must not undo a later correction" in messages[0].content
    assert "policy for one company does not establish another" in messages[0].content
    assert '"source_id": "policy_tbibi"' in messages[0].content
    assert result["response_text"].endswith("[4].")
    model.ainvoke.assert_awaited_once()


@pytest.mark.asyncio
async def test_existing_saved_skill_cannot_silently_approve_a_different_reporting_basis():
    old_skill = {
        "name": "business-metrics",
        "content": "Aggregate on the cleaned, deduplicated base only.",
    }
    node = builder.make_tools_node(
        {"analyst": {"skills": [old_skill], "selected_tools": ["read_skill"]}}
    )
    result = await node(
        {
            "current_agent": "analyst",
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "read_skill",
                            "id": "skill",
                            "args": {"skill_name": "business-metrics"},
                        },
                    ],
                )
            ],
        }
    )
    content = result["messages"][0].content
    assert "does not approve a data treatment" in content
    assert old_skill["content"] in content


def test_analyst_defaults_respect_reporting_basis_and_do_not_invent_data_semantics():
    template = json.loads(
        (Path(__file__).parents[2] / "app/domains/agents/templates/data_analyst.json").read_text()
    )
    skills = {skill["name"]: skill["content"] for skill in template["skills"]}
    assert "cleaned base" not in builder._mode_suffix("deep", "data_analysis")
    assert "user-approved reporting basis" in skills["business-metrics"]
    assert "do not drop valid order lines" in skills["business-metrics"]
    assert "do not infer the encoding" in skills["data-quality-audit"]
    assert "Neither establishes the cause" in skills["anomaly-investigation"]


@pytest.mark.parametrize(
    "case_id,wrong_field,wrong_value",
    [
        ("company_correction", "company", "SeqOne"),
        ("project_price_decision", "profit", -50),
        ("saved_metrics_no_chart", "chart_available", True),
        ("heldout_unknown_currency", "currency", "USD"),
        ("heldout_existing_chart", "chart_id", "invented_chart"),
    ],
)
def test_live_probe_grader_rejects_each_material_failure(case_id, wrong_field, wrong_value):
    from scripts.benchmark_agent_grounding import AgentAnswer, cases, grade

    expected = next(case["expected"] for case in cases() if case["id"] == case_id)
    actual = {**dict.fromkeys(AgentAnswer.model_fields), **expected}
    assert grade(actual, expected)["passed"]
    result = grade({**actual, wrong_field: wrong_value}, expected)
    assert not result["passed"] and wrong_field in result["failed_fields"]


@pytest.mark.asyncio
async def test_probe_call_accounting_survives_tool_binding():
    from scripts.benchmark_agent_grounding import TrackedModel

    inner = MagicMock()
    bound = inner.bind_tools.return_value
    capture = AsyncMock(return_value=AIMessage(content="answer"))
    response = await TrackedModel(inner, capture).bind_tools([]).ainvoke([], max_tokens=100)
    assert response.content == "answer"
    capture.assert_awaited_once_with(bound, [], max_tokens=100)


def test_probe_does_not_misclassify_a_tool_request_as_an_incorrect_final_answer():
    from scripts.benchmark_agent_grounding import answer_outcome

    result = answer_outcome(
        {
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[
                        {"name": "retrieve", "id": "call", "args": {"query": "policy"}},
                    ],
                )
            ],
            "response_text": "",
        },
        {},
    )
    assert result["outcome"] == "requires_tool_execution"
    assert result["requested_tool_names"] == ["retrieve"]
    assert "actual" not in result and not result["passed"]
    assert answer_outcome({"response_text": ""}, {})["outcome"] == "empty_final_answer"


@pytest.mark.asyncio
async def test_source_identity_and_current_decision_survive_a_real_graph_tool_roundtrip(
    monkeypatch,
):
    source = {"rank": 1, "id": "computed_corrected", "title": "Correction scenario"}
    retrieve = AsyncMock(return_value=("Corrected scenario profit: -50 [1].", [source]))
    monkeypatch.setattr(builder, "_retrieve_and_format", retrieve)
    prompts = []

    class Model:
        def get_num_tokens(self, text):
            return len(text.encode())

        def bind_tools(self, tools, **kwargs):
            return self

        async def ainvoke(self, messages, **kwargs):
            prompts.append(messages)
            if len(prompts) == 1:
                return AIMessage(
                    content="",
                    tool_calls=[
                        {"name": "retrieve", "id": "call", "args": {"query": "corrected scenario"}},
                    ],
                )
            return AIMessage(content="The approved corrected profit is -50 [1].")

    monkeypatch.setattr(builder, "get_chat_model", lambda *a, **kw: Model())
    spec = AgentSpec(slug="probe", name="Probe", description="")
    graph = builder.build_graph(
        agent_registry={spec.slug: spec},
        agent_settings={
            spec.slug: {"connected_sources": ["synthetic_source"], "memory_enabled": False},
        },
    )
    current = "I now approve the corrected scenario. What is the corrected profit?"
    result = await graph.ainvoke(
        {
            "forced_agent": spec.slug,
            "current_agent": spec.slug,
            "messages": [HumanMessage(content=current)],
            "user_request": current,
            "project_context": "Previous decision: keep reported prices until approved.",
            "mode": "quick",
        }
    )
    assert len(prompts) == 2 and result["response_text"].endswith("-50 [1].")
    assert '"source_id": "computed_corrected"' in prompts[1][0].content
    assert any(message.type == "human" and message.content == current for message in prompts[1])
    retrieve.assert_awaited_once()
