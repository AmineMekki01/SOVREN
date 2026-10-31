"""Deterministic contracts for the standalone coding runtime loop."""
import asyncio

import pytest

from app.domains.coding.runtime import (
    CodingSession, Message, PermissionDecision, ProviderDone, TextDelta, ToolCall, ToolCalls,
    ToolResult, Usage, UsageEvent, capabilities, provider_value, run_turn, select_level,
)
from app.domains.coding.runtime.types import ToolSpec


class FakeProvider:
    def __init__(self, turns):
        self.turns = list(turns)
        self.requests = []

    async def stream(self, request):
        self.requests.append(request)
        text, calls, usage = self.turns.pop(0)
        for piece in text:
            yield TextDelta(piece)
        if calls:
            yield ToolCalls(tuple(calls))
        if usage:
            yield UsageEvent(usage)
        yield ProviderDone()


class FakeExecutor:
    def __init__(self, results):
        self.results = results
        self.calls = []

    async def execute(self, call, session):
        self.calls.append(call)
        return self.results[call.name]


class FakePolicy:
    def __init__(self, decision=None):
        self.decision = decision or PermissionDecision()

    def decide(self, call, session):
        return self.decision


class FakeApprovals:
    def __init__(self, approved):
        self.approved = approved
        self.calls = []

    async def request(self, call, session):
        self.calls.append(call)
        return self.approved


class MemoryStore:
    def __init__(self):
        self.saves = 0
        self.events = []

    async def save(self, session):
        self.saves += 1

    async def append_event(self, session_id, event):
        self.events.append(event)


class EventSink:
    def __init__(self):
        self.events = []

    async def emit(self, event):
        self.events.append(event)


def session(**overrides):
    values = dict(id="session", repository="repo", model="strong-model",
                  reasoning_level="high", max_steps=4)
    values.update(overrides)
    return CodingSession(**values)


def tools():
    return (
        ToolSpec("read_file", "Read a file"),
        ToolSpec("finish", "Finish the turn"),
    )


@pytest.mark.asyncio
async def test_loop_executes_tools_and_stops_on_terminal_finish():
    provider = FakeProvider([
        ("", [ToolCall("1", "read_file", {"path": "App.js"})], Usage(100, 10, 80, 0)),
        ("", [ToolCall("2", "finish", {"summary": "done"})], Usage(200, 20, 150, 0)),
    ])
    executor = FakeExecutor({
        "read_file": ToolResult("1", "file contents"),
        "finish": ToolResult("2", "done", terminal=True, outcome="completed"),
    })
    result = await run_turn(
        session(), "fix it",
        provider=provider, tools=tools(), executor=executor,
        policy=FakePolicy(), events=EventSink(), store=MemoryStore(),
    )
    assert result.status == "completed"
    assert result.text == "done"
    assert result.steps == 2
    assert result.usage.input_tokens == 300
    assert result.usage.output_tokens == 30
    assert result.usage.cache_read_tokens == 230
    assert [call.name for call in executor.calls] == ["read_file", "finish"]
    assert [message.role.value for message in provider.requests[1].messages] == [
        "user", "assistant", "tool",
    ]
    assert provider.requests[1].messages[-1].role.value == "tool"
    assert provider.requests[1].reasoning_level == "high"


class CommandPolicy:
    def decide(self, call, session):
        return PermissionDecision(needs_approval=call.name == "run_command")


@pytest.mark.asyncio
async def test_denied_approval_is_not_executed_and_is_reported_to_the_model():
    provider = FakeProvider([
        ("", [ToolCall("1", "run_command", {"command": "npm test"})], None),
        ("", [ToolCall("2", "finish", {})], None),
    ])
    executor = FakeExecutor({
        "run_command": ToolResult("1", "should not run"),
        "finish": ToolResult("2", "done", terminal=True, outcome="partial"),
    })
    approvals = FakeApprovals(False)
    store = MemoryStore()
    await run_turn(
        session(), "run tests",
        provider=provider, tools=(ToolSpec("run_command", "Run"), ToolSpec("finish", "Finish")),
        executor=executor, policy=CommandPolicy(),
        approvals=approvals, events=EventSink(), store=store,
    )
    assert approvals.calls[0].name == "run_command"
    assert [call.name for call in executor.calls] == ["finish"]
    denied = provider.requests[1].messages[-1]
    assert denied.role.value == "tool"
    assert "Approval was not granted" in denied.content
    assert any(event.kind == "approval.required" for event in store.events)


@pytest.mark.asyncio
async def test_step_limit_terminates_without_claiming_success():
    provider = FakeProvider([
        ("", [ToolCall("1", "read_file", {})], None),
        ("", [ToolCall("2", "read_file", {})], None),
    ])
    executor = FakeExecutor({"read_file": ToolResult("1", "contents")})
    result = await run_turn(
        session(max_steps=1), "inspect",
        provider=provider, tools=tools(), executor=executor,
        policy=FakePolicy(), events=EventSink(), store=MemoryStore(),
    )
    assert result.status == "step_limit"
    assert len(executor.calls) == 1


@pytest.mark.asyncio
async def test_pre_cancelled_turn_does_not_call_the_provider():
    cancelled = asyncio.Event()
    cancelled.set()
    provider = FakeProvider([])
    result = await run_turn(
        session(), "inspect",
        provider=provider, tools=tools(), executor=FakeExecutor({}),
        policy=FakePolicy(), events=EventSink(), store=MemoryStore(), cancelled=cancelled,
    )
    assert result.status == "cancelled"
    assert provider.requests == []


def test_reasoning_capabilities_filter_and_default_without_guessing():
    caps = capabilities(
        supports_effort=True, configured=("low", "high", "max", "ultra"),
        default="high", provider_map={"max": "xhigh"},
    )
    assert caps.supported == ("low", "high", "max")
    assert select_level("max", caps) == "max"
    assert select_level("medium", caps) == "high"
    assert select_level("bad", caps) == "high"
    assert provider_value("max", caps) == "xhigh"
    assert provider_value("high", caps) == "high"


def test_reasoning_is_unavailable_when_the_model_does_not_support_it():
    caps = capabilities(supports_effort=False, default="high")
    assert caps.supported == ()
    assert select_level("high", caps) is None
    assert provider_value("max", caps) is None


def _with_context():
    import uuid as _uuid
    from app.core.execution_context import ExecutionContext, set_execution_context, reset_execution_context
    token = set_execution_context(ExecutionContext(
        user_id=str(_uuid.uuid4()), tenant_id=str(_uuid.uuid4()),
        conversation_id=str(_uuid.uuid4()), agent_slug="coding_agent-1",
    ))
    return lambda: reset_execution_context(token)


@pytest.mark.asyncio
async def test_focused_tools_call_the_owner_aware_service_directly(monkeypatch):
    from unittest.mock import AsyncMock
    from app.domains.coding.runtime.adapters.local_tools import WorkspaceToolExecutor

    reset = _with_context()
    operation = AsyncMock(return_value={"content": "file", "sha256": "a" * 64})
    monkeypatch.setattr("app.domains.coding.service.operate", operation)
    monkeypatch.setattr("app.domains.coding.instructions.valid_instructions", lambda *_: True)
    try:
        result = await WorkspaceToolExecutor().execute(
            ToolCall("1", "read_file", {"path": "App.js", "start_line": 1, "line_count": 50}),
            session(),
        )
    finally:
        reset()
    body = operation.await_args.args[4]
    assert body["operation"] == "read" and body["path"] == "App.js"
    assert result.is_error is False and "file" in result.content


@pytest.mark.asyncio
async def test_finish_is_terminal_and_does_not_call_the_workspace():
    from app.domains.coding.runtime.adapters.local_tools import WorkspaceToolExecutor

    result = await WorkspaceToolExecutor().execute(
        ToolCall("1", "finish", {"outcome": "partial", "summary": "remaining", "remaining_work": "next"}), session(),
    )
    assert result.terminal is True and result.outcome == "partial"


def test_postgres_state_round_trip_preserves_messages_and_tool_calls():
    from types import SimpleNamespace
    from app.domains.coding.runtime.adapters.postgres_store import _dump, _load

    original = session()
    original.messages.append(Message.user("hello"))
    original.messages.append(Message.assistant("", (ToolCall("1", "read_file", {"path": "App.js"}),)))
    original.messages.append(Message.tool("1", "contents", "read_file"))
    row = SimpleNamespace(
        id="00000000-0000-4000-8000-000000000001", state=_dump(original),
        model_id=original.model, reasoning_level=original.reasoning_level,
        workspace_id="00000000-0000-4000-8000-000000000002",
        conversation_id="00000000-0000-4000-8000-000000000003",
        agent_slug="coding_agent-1", user_id="00000000-0000-4000-8000-000000000004",
    )
    loaded = _load(row)
    assert loaded.id == row.id
    assert [message.role.value for message in loaded.messages] == ["user", "assistant", "tool"]
    assert loaded.messages[1].tool_calls[0].arguments == {"path": "App.js"}
    assert loaded.metadata["workspace_id"] == row.workspace_id


@pytest.mark.asyncio
async def test_step_limit_resets_for_each_turn():
    value = session(max_steps=2)
    value.step_count = 2
    provider = FakeProvider([("continued", [], None)])
    result = await run_turn(
        value, "continue",
        provider=provider, tools=(), executor=FakeExecutor({}),
        policy=FakePolicy(), events=EventSink(), store=MemoryStore(),
    )
    assert result.status == "completed"
    assert result.text == "continued"
    assert result.steps == 1
    assert value.step_count == 1


def test_runtime_prompt_teaches_playwright_locators():
    from app.domains.coding.runtime.prompt import SYSTEM_PROMPT

    assert "Playwright locator" in SYSTEM_PROMPT
    assert 'text="Notes"' in SYSTEM_PROMPT
    assert "getByText" in SYSTEM_PROMPT
    assert "about:blank" in SYSTEM_PROMPT
    assert "substring text match is not proof" in SYSTEM_PROMPT


def test_runtime_events_map_to_existing_coding_activity_sse():
    import json
    from app.domains.coding.runtime.adapters.sse import to_sse
    from app.domains.coding.runtime.types import RuntimeEvent

    delta = to_sse(RuntimeEvent("message.delta", {"text": "hello"}))
    assert delta == {"event": "token", "data": json.dumps({"delta": "hello"})}

    started = to_sse(RuntimeEvent("tool.started", {
        "tool": "read_file", "call_id": "1", "arguments": {"path": "App.js"},
    }))
    payload = json.loads(started["data"])
    assert payload["step"] == "coding_activity"
    assert payload["operation"] == "read"
    assert payload["path"] == "App.js"
    assert payload["status"] == "running"

    finished = to_sse(RuntimeEvent("tool.finished", {
        "tool": "read_file", "call_id": "1", "arguments": {"path": "App.js"},
        "result_preview": json.dumps({"content": "file", "sha256": "a" * 64}),
        "duration_ms": 12,
    }))
    payload = json.loads(finished["data"])
    assert payload["status"] == "completed"
    assert payload["duration_ms"] == 12
    assert payload["output"] == "file"


def test_truncated_success_preview_uses_the_executor_status():
    import json
    from app.domains.coding.runtime.adapters.sse import to_sse
    from app.domains.coding.runtime.types import RuntimeEvent

    review = json.dumps({
        "revision": "a" * 64,
        "files": [{"path": "App.js", "status": "modified"}],
        "diff": "diff --git a/App.js b/App.js\n" + ("+" + "x" * 120) * 100,
    })
    truncated = review[:8000]
    assert len(truncated) == 8000

    finished = to_sse(RuntimeEvent("tool.finished", {
        "tool": "review", "call_id": "review-1", "arguments": {},
        "result_preview": truncated, "result_truncated": True,
        "is_error": False, "duration_ms": 25,
    }))
    payload = json.loads(finished["data"])
    assert payload["operation"] == "review"
    assert payload["status"] == "completed"
    assert payload["truncated"] is True

    failed = to_sse(RuntimeEvent("tool.finished", {
        "tool": "review", "call_id": "review-2", "arguments": {},
        "result_preview": json.dumps({"error": "review failed"}),
        "is_error": True,
    }))
    assert json.loads(failed["data"])["status"] == "failed"

    assert to_sse(RuntimeEvent("tool.finished", {
        "tool": "update_plan", "call_id": "plan-1",
        "arguments": {"tasks": []}, "result_preview": "{}",
    })) is None


def test_shared_browser_capture_is_event_evidence_not_model_text():
    import json
    from app.domains.coding.runtime.adapters.sse import to_sse
    from app.domains.coding.runtime.types import RuntimeEvent

    image = "data:image/jpeg;base64,/9j/4A=="
    finished = to_sse(RuntimeEvent("tool.finished", {
        "tool": "browser_screenshot", "call_id": "shot", "arguments": {},
        "result_preview": json.dumps({"title": "Morrow"}),
        "image_data": image, "is_error": False,
    }))
    payload = json.loads(finished["data"])
    assert payload["operation"] == "browser_screenshot"
    assert payload["image_data"] == image


@pytest.mark.asyncio
async def test_browser_capture_is_kept_out_of_the_model_tool_result(monkeypatch):
    from unittest.mock import AsyncMock
    from app.domains.coding.runtime.adapters.local_tools import WorkspaceToolExecutor

    reset = _with_context()
    image = "data:image/jpeg;base64,/9j/4A=="
    operation = AsyncMock(return_value={"title": "Morrow", "image_data": image})
    monkeypatch.setattr("app.domains.coding.service.operate", operation)
    monkeypatch.setattr("app.domains.coding.instructions.valid_instructions", lambda *_: True)
    try:
        result = await WorkspaceToolExecutor().execute(
            ToolCall("shot", "browser_screenshot", {}), session(),
        )
    finally:
        reset()
    assert image not in result.content
    assert result.display["image_data"] == image


def test_coding_activity_maps_shared_artifact_references():
    import json
    from app.domains.coding.activity import coding_activity

    payload = coding_activity('shot', {'operation': 'browser_screenshot'}, json.dumps({
        'artifact_url': 'https://bucket.example/artifact.jpg',
        'artifact_record_id': '00000000-0000-4000-8000-000000000001',
        'artifact_share_error': '',
    }))
    assert payload['artifact_url'] == 'https://bucket.example/artifact.jpg'
    assert payload['artifact_record_id'] == '00000000-0000-4000-8000-000000000001'
    assert 'image_data' not in payload


@pytest.mark.asyncio
async def test_shared_artifact_is_stored_under_the_user_workspace_prefix(monkeypatch):
    import base64
    import hashlib
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    from app.domains.coding import artifacts

    image = b'jpeg-bytes'
    digest = hashlib.sha256(image).hexdigest()
    settings = SimpleNamespace(enabled=True, s3_bucket='bucket', s3_base_prefix='uploads/', s3_connector_id=None,
                               encryption='AES256', retention_days=30)
    client = SimpleNamespace(put_object=Mock())
    monkeypatch.setattr(artifacts, '_upload_settings', AsyncMock(return_value=(settings, client, 'uploads/', {})))
    monkeypatch.setattr(artifacts, 'presigned_get_url', lambda *_args: 'https://signed.example/artifact')
    db = SimpleNamespace(add=Mock(), flush=AsyncMock())
    user = SimpleNamespace(id='00000000-0000-4000-8000-000000000001', tenant_id='00000000-0000-4000-8000-000000000002')
    workspace = SimpleNamespace(id='00000000-0000-4000-8000-000000000003', conversation_id='00000000-0000-4000-8000-000000000004')
    result = {
        'artifact_id': '2026-10-31T12-28-53-682Z-a7dad0a6.jpg',
        'artifact_sha256': digest,
        'image_data': 'data:image/jpeg;base64,' + base64.b64encode(image).decode(),
        'artifact_shared': True,
    }
    artifact, url = await artifacts.store_shared_artifact(db, user, workspace, result)
    assert artifact.s3_key == 'uploads/00000000-0000-4000-8000-000000000001/workspaces/00000000-0000-4000-8000-000000000003/2026-10-31T12-28-53-682Z-a7dad0a6.jpg'
    assert artifact.sha256 == digest and artifact.shared is True
    assert url == 'https://signed.example/artifact'
    assert client.put_object.call_args.kwargs['Bucket'] == 'bucket'
    assert client.put_object.call_args.kwargs['ServerSideEncryption'] == 'AES256'


def test_runtime_context_keeps_active_turn_and_bounds_older_history():
    from app.domains.coding.runtime.context import RuntimeContext
    from app.domains.coding.runtime.types import Role

    value = session()
    value.messages = [
        Message(Role.SYSTEM, "system"),
        Message.user("old request " + "x" * 40),
        Message.assistant("old answer " + "y" * 40),
        Message.user("current request"),
        Message.assistant("current answer " + "z" * 80),
    ]
    context = RuntimeContext(
        max_input_tokens=200, history_budget=60,
        count=lambda message: len(message.content),
    )
    visible = context.build(value)
    assert visible[0].content == "system"
    assert visible[-2].content == "current request"
    assert all("old request" not in message.content for message in visible)


def test_runtime_context_fails_closed_when_the_active_turn_is_oversized():
    from app.domains.coding.runtime.context import ContextBudgetError, RuntimeContext

    value = session()
    value.messages = [Message.user("x" * 500)]
    context = RuntimeContext(max_input_tokens=200, count=lambda message: len(message.content))
    with pytest.raises(ContextBudgetError):
        context.build(value)


@pytest.mark.asyncio
async def test_loop_reports_context_limit_without_a_provider_call():
    from app.domains.coding.runtime.context import RuntimeContext

    value = session()
    value.messages = [Message.user("x" * 500)]
    context = RuntimeContext(max_input_tokens=5, count=lambda message: len(message.content))
    provider = FakeProvider([])
    result = await run_turn(
        value, "continue",
        provider=provider, tools=tools(), executor=FakeExecutor({}),
        policy=FakePolicy(), events=EventSink(), store=MemoryStore(), context=context,
    )
    assert result.status == "context_limit", result.error
    assert provider.requests == []


@pytest.mark.asyncio
async def test_finish_requires_change_evidence_or_explicit_inspect():
    from app.domains.coding.runtime.adapters.local_tools import WorkspaceToolExecutor

    executor = WorkspaceToolExecutor()
    rejected = await executor.execute(
        ToolCall("1", "finish", {"outcome": "completed", "summary": "done"}), session(),
    )
    assert rejected.terminal is False and rejected.is_error is True

    inspected = await executor.execute(
        ToolCall("1", "finish", {"outcome": "completed", "summary": "reviewed", "task_kind": "inspect"}),
        session(),
    )
    assert inspected.terminal is True

    value = session()
    value.messages.append(Message.tool("2", "{}", "apply_patch", operation="patch", path="App.js"))
    value.messages.append(Message.tool("4", "{}", "review", operation="review"))
    edited = await executor.execute(
        ToolCall("3", "finish", {"outcome": "completed", "summary": "patched"}), value,
    )
    assert edited.terminal is True


@pytest.mark.asyncio
async def test_review_and_saved_output_use_the_owner_aware_service(monkeypatch):
    from unittest.mock import AsyncMock
    from app.domains.coding.runtime.adapters.local_tools import WorkspaceToolExecutor

    reset = _with_context()
    operation = AsyncMock(return_value={"diff": "ok"})
    monkeypatch.setattr("app.domains.coding.service.operate", operation)
    monkeypatch.setattr("app.domains.coding.instructions.valid_instructions", lambda *_: True)
    try:
        executor = WorkspaceToolExecutor()
        await executor.execute(ToolCall("1", "review", {}), session())
        assert operation.await_args.args[4] == {"operation": "review"}
        operation.return_value = {"content": "saved", "historical_output": True}
        await executor.execute(
            ToolCall("2", "read_output", {"operation_record_id": "00000000-0000-4000-8000-000000000001"}),
            session(),
        )
        body = operation.await_args.args[4]
        assert body["operation"] == "read_output"
        assert body["path"] == "00000000-0000-4000-8000-000000000001"
    finally:
        reset()


@pytest.mark.asyncio
async def test_runtime_plan_and_finish_require_recorded_evidence():
    from app.domains.coding.runtime.adapters.local_tools import WorkspaceToolExecutor

    value = session()
    value.metadata["request_id"] = "request-1"
    executor = WorkspaceToolExecutor()
    task = {
        "id": "edit", "title": "Edit App", "requirement": "fix it", "acceptance": "patched",
        "kind": "change", "verification": "command", "status": "pending",
        "paths": ["App.js"], "evidence_call_ids": ["edit-call"], "verification_call_ids": ["check-call"],
    }
    plan = await executor.execute(ToolCall("plan", "update_plan", {"tasks": [task]}), value)
    assert plan.is_error is False and value.metadata["plan"]["tasks"][0]["id"] == "edit"

    value.messages.extend([
        Message.tool("edit-call", "{}", "apply_patch", operation="patch", path="App.js"),
        Message.tool("review-call", "{}", "review", operation="review"),
    ])
    incomplete = await executor.execute(
        ToolCall("finish-early", "finish", {"outcome": "completed", "summary": "done"}), value,
    )
    assert incomplete.is_error is True and "planned task" in incomplete.content

    await executor.execute(
        ToolCall("plan-2", "update_plan", {"tasks": [{**task, "status": "completed"}]}), value,
    )
    value.messages.append(Message.tool("check-call", "{}", "run_command", operation="command", exit_code=0))
    finished = await executor.execute(
        ToolCall("finish", "finish", {"outcome": "completed", "summary": "done"}), value,
    )
    assert finished.terminal is True


@pytest.mark.asyncio
async def test_finish_rejects_a_failed_review_as_evidence():
    from app.domains.coding.runtime.adapters.local_tools import WorkspaceToolExecutor

    value = session()
    value.messages.extend([
        Message.tool("edit", "{}", "apply_patch", operation="patch", path="App.js", is_error=False),
        Message.tool("review", '{"error":"review failed"}', "review", operation="review", is_error=True),
    ])
    result = await WorkspaceToolExecutor().execute(
        ToolCall("finish", "finish", {"outcome": "completed", "summary": "done"}), value,
    )
    assert result.terminal is False and result.is_error is True


@pytest.mark.asyncio
async def test_visual_change_requires_browser_evidence_and_accepts_browser_assert():
    from app.domains.coding.runtime.adapters.local_tools import WorkspaceToolExecutor

    value = session()
    value.metadata["visual_task"] = True
    value.messages.extend([
        Message.tool("edit", "{}", "apply_patch", operation="patch", path="App.js", is_error=False),
        Message.tool("review", "{}", "review", operation="review", is_error=False),
    ])
    executor = WorkspaceToolExecutor()
    rejected = await executor.execute(
        ToolCall("finish", "finish", {"outcome": "completed", "summary": "layout fixed"}), value,
    )
    assert rejected.is_error is True and "visual layout" in rejected.content
    value.messages.append(Message.tool("shot", "{}", "browser_screenshot",
                                       operation="browser_screenshot", is_error=False))
    accepted = await executor.execute(
        ToolCall("finish", "finish", {"outcome": "completed", "summary": "layout fixed"}), value,
    )
    assert accepted.terminal is True


@pytest.mark.asyncio
async def test_claimed_passing_checks_require_a_successful_command():
    from app.domains.coding.runtime.adapters.local_tools import WorkspaceToolExecutor

    value = session()
    value.messages.extend([
        Message.tool("edit", "{}", "apply_patch", operation="patch", path="App.js", is_error=False),
        Message.tool("review", "{}", "review", operation="review", is_error=False),
    ])
    result = await WorkspaceToolExecutor().execute(
        ToolCall("finish", "finish", {"outcome": "completed", "summary": "tests passed"}), value,
    )
    assert result.is_error is True and "no successful command evidence" in result.content
