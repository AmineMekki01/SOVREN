import json
import re
from types import SimpleNamespace

from langchain_core.messages import AIMessage

from app.domains.agents.runtime.catalogue import get_entry
from scripts import benchmark_agent_tool_loop as probe
from scripts.benchmark_agent_grounding import AgentAnswer


class Model:
    def __init__(self):
        self._model_id = get_entry("gpt-5.6-luna").litellm_model
        self._model = SimpleNamespace(model_kwargs={})
        self._model.model_copy = lambda **kw: self._model

    def get_num_tokens(self, text):
        return len(text.encode())

    def bind_tools(self, tools, **kwargs):
        return self

    async def ainvoke(self, messages, **kwargs):
        evidence = [message for message in messages if message.type == "tool"]
        ids = list(dict.fromkeys(re.findall(r'"id": "((?:computed|result)_[a-z_]+)"', messages[0].content)))
        if not evidence:
            calls = [dict(name="read_analysis_result", id=f"call{i}", args={"result_id": id}) for i, id in enumerate(ids)]
            return AIMessage(content="", tool_calls=calls or [dict(name="retrieve", id="policy", args={"query": "Tbibi hotel"})])
        answer = dict.fromkeys(AgentAnswer.model_fields)
        if ids:
            results = [json.loads(message.content) for message in evidence]
            chosen = next((r for r in results if "corrected" in r["id"]), results[0]) if "I now approve" in messages[1].content else results[0]
            data = json.loads(chosen["text"])
            answer.update(profit=data["profit"], treatment=data["treatment"], source_id=chosen["id"])
            if "sales_actual" in messages[0].content:
                answer.update(chart_available=True, chart_id="sales_actual")
        else:
            assert "1100 MAD" in evidence[0].content
            answer.update(company="Tbibi", amount=1100, currency="MAD", source_id="policy_tbibi")
        return AIMessage(content=json.dumps(answer))


async def test_probe_executes_real_graph_and_result_reader_before_grading(tmp_path, monkeypatch):
    monkeypatch.setattr(probe.settings, get_entry("gpt-5.6-luna").api_key_setting, "synthetic-not-a-key")
    monkeypatch.setattr(probe, "get_chat_model", lambda *a, **kw: Model())
    output = tmp_path / "report.json"
    await probe.run(output, "gpt-5.6-luna", 0.25)
    report = json.loads(output.read_text())
    assert report["status"] == "completed" and report["passed"] == 4
    assert report["calls"] == 8
    for case in report["cases"]:
        assert case["executed_tools"]
        assert case["answer_fields_passed"]
    selected = next(case for case in report["cases"] if case["id"] == "heldout_new_decision")
    assert {tool["result_id"] for tool in selected["executed_tools"]} == {"computed_reported", "computed_corrected"}
    assert selected["actual"]["source_id"] == "computed_corrected"


async def test_probe_stops_before_provider_when_reservation_is_exhausted(tmp_path, monkeypatch):
    monkeypatch.setattr(probe.settings, get_entry("gpt-5.6-luna").api_key_setting, "synthetic-not-a-key")
    monkeypatch.setattr(probe, "get_chat_model", lambda *a, **kw: Model())
    output = tmp_path / "report.json"
    await probe.run(output, "gpt-5.6-luna", 0.000001)
    report = json.loads(output.read_text())
    assert report["status"] == "stopped_after_error"
    assert report["calls"] == 0
    assert len(report["cases"]) == 1
    assert report["passed"] == 0
    assert "synthetic-not-a-key" not in output.read_text()


def test_new_heldout_evidence_is_independent_of_expected_answers():
    from copy import deepcopy

    for case in probe.heldout_cases():
        original = probe.fixtures(case)
        poisoned_grader = deepcopy(case)
        poisoned_grader['expected'] = {'profit': 999999, 'source_id': 'invented'}
        assert probe.fixtures(poisoned_grader) == original
    assert {c['id'] for c in probe.heldout_cases()}.isdisjoint(probe.CASE_IDS)
