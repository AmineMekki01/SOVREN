"""End-to-end: a workflow tool call during a real chat turn must attach its
full step trace to the triggering Message, not just the reduced
last_run_skipped_steps summary on AgentWorkflow."""
from pydantic import PrivateAttr

import pytest

from tests.conftest import seed_runtime
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import MemorySaver

from app.domains.agents.graph import builder as graph_module
from app.domains.agents.runtime import llm as llm_module
from app.domains.agents.runtime.registry import AgentSpec
from app.domains.agents.runtime.loader import AgentRuntime
from app.domains.chat.routers import chat as chat_module
from app.main import app as fastapi_app
from app.models import AgentSettings, AgentWorkflow

from tests.chat.test_chat import chat_env  # noqa: F401  # imported pytest fixture

pytestmark = pytest.mark.asyncio

FAKE_FINAL_REPLY = "Done -- Jordan Lee has been offboarded."

WORKFLOW_DEFINITION = {
    "nodes": [
        {"id": "input", "type": "input", "input_config": {"fields": [{"name": "employee_name", "description": ""}]}},
        {"id": "step_1", "type": "transform", "label": "Echo",
         "transform_config": {"outputs": [{"name": "result", "path": "input.employee_name"}]},
         "output_var": "result"},
        {"id": "output", "type": "output", "output_config": {"source": "step_1.result"}},
    ],
    "edges": [{"id": "e1", "source": "step_1", "target": "output"}],
}


class ScriptedChatModel(BaseChatModel):
    """A minimal fake chat model that returns pre-scripted responses in
    order -- see test_data_analysis_flow.py's ScriptedChatModel for why
    GenericFakeChatModel doesn't work for a tool-calls-only first turn."""

    responses: list

    _call_count: int = PrivateAttr(default=0)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _next_message(self) -> AIMessage:
        idx = min(self._call_count, len(self.responses) - 1)
        self._call_count += 1
        return self.responses[idx]

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._next_message())])

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._next_message())])


@pytest.fixture
async def workflow_chat_env(monkeypatch, session_factory):
    monkeypatch.setattr(chat_module, "tenant_scoped_session", session_factory)

    tool_call_msg = AIMessage(
        content="",
        tool_calls=[{"name": "run_offboarding", "args": {"employee_name": "Jordan Lee"}, "id": "call_1"}],
    )
    final_msg = AIMessage(content=FAKE_FINAL_REPLY)

    def fake_chat_model(model: str, temperature: float = 0.3):
        return ScriptedChatModel(responses=[tool_call_msg, final_msg, final_msg, final_msg, final_msg])

    monkeypatch.setattr(graph_module, "get_chat_model", fake_chat_model)
    monkeypatch.setattr(llm_module, "get_chat_model", fake_chat_model)

    from langchain_core.language_models.base import BaseLanguageModel
    monkeypatch.setattr(BaseLanguageModel, "get_num_tokens", lambda self, text: len(text.split()))

    async with session_factory() as session:
        session.add(AgentSettings(slug="hr-wf-test", name="HR", agent_type="standard", is_published=True))
        session.add(AgentWorkflow(
            slug="offboarding", name="Employee Offboarding",
            trigger_description="Use this to offboard an employee.",
            enabled=True, is_published=True, definition=WORKFLOW_DEFINITION,
            assigned_agent_slugs=["hr-wf-test"],
        ))
        await session.commit()

    agent_registry = {
        "hr-wf-test": AgentSpec(
            slug="hr-wf-test", name="HR", description="HR test agent",
            system_prompt="You are HR.", tools=[],
        ),
    }
    agent_settings = {"hr-wf-test": {"model": None, "system_prompt": None, "connected_sources": None}}
    workflows = {"hr-wf-test": [{
        "slug": "offboarding", "name": "Employee Offboarding",
        "trigger_description": "Use this to offboard an employee.", "description": "",
        "definition": WORKFLOW_DEFINITION,
    }]}

    runtime = AgentRuntime()
    seed_runtime(runtime, agent_registry, graph_module.build_graph(
        MemorySaver(), agent_registry=agent_registry, agent_settings=agent_settings, workflows=workflows,
    ))
    fastapi_app.state.runtime = runtime
    yield runtime
    fastapi_app.state.runtime = None


async def test_workflow_tool_call_attaches_full_step_trace_to_the_message(client, auth_headers, workflow_chat_env):
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    res = await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "please offboard Jordan Lee", "agent": "hr-wf-test"},
    )

    assert res.status_code == 200
    assert "Employee Offboarding" in res.text

    detail = (await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)).json()
    assistant_messages = [m for m in detail["messages"] if m["role"] == "assistant"]
    assert assistant_messages, "expected at least one assistant message"
    runs = assistant_messages[-1]["workflow_runs"]
    assert runs[0]["workflow_slug"] == "offboarding"
    assert runs[0]["workflow_name"] == "Employee Offboarding"
    # "input" and "step_1" are both level 0 (a reference, not an edge, is
    # what connects them), so their relative trace order isn't guaranteed.
    step_1 = next(s for s in runs[0]["steps"] if s["node_id"] == "step_1")
    assert step_1["status"] == "ok"


async def test_a_turn_with_no_workflow_call_leaves_workflow_runs_empty(
    client, auth_headers, chat_env  # noqa: F811  # fixture shadows its registration import
):
    """chat_env (from test_chat.py) has no workflow registered at all --
    confirms this feature doesn't leak a stray value onto ordinary turns."""
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    await client.post(
        f"/api/chat/{convo['id']}/stream",
        headers=auth_headers,
        json={"content": "What is the vacation policy?"},
    )

    detail = (await client.get(f"/api/conversations/{convo['id']}", headers=auth_headers)).json()
    assistant_messages = [m for m in detail["messages"] if m["role"] == "assistant"]
    assert not assistant_messages[-1].get("workflow_runs")
