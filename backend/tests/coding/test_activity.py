"""Evidence-based activity stream and coding task allowance regressions."""
import json
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage

from app.core.config import settings
from app.core.execution_context import ExecutionContext, set_execution_context, reset_execution_context
from app.domains.agents.graph import builder
from app.domains.agents.graph.budgets import loop_budget, graph_recursion_limit
from app.domains.coding.activity import coding_activity, public_text
from app.domains.chat.routers.chat import _step_payload_for


def test_coding_continues_beyond_chat_cap_and_recursion_supports_all_rounds(monkeypatch):
    monkeypatch.setattr(settings, 'coding_max_rounds', 120)
    for mode in ('auto', 'quick', 'mid', 'deep'):
        assert loop_budget('coding', mode).steps == 120
        state = {'agent_type': 'coding', 'effective_mode': mode, 'step_count': 40,
                 'messages': [AIMessage(content='', tool_calls=[{'id': 'x', 'name': 'coding_workspace', 'args': {'operation': 'review'}}])]}
        assert builder._route_from_agent(state) == 'tools'
        assert graph_recursion_limit(mode) >= 2 * (120 + 1) + 20
        assert builder._route_from_agent({**state, 'step_count': 121}) == 'turn_end'
    assert loop_budget('standard', 'quick').steps == 5


@pytest.mark.parametrize('operation', ['write', 'create', 'patch'])
def test_activity_uses_real_failure_and_never_includes_write_content(operation):
    args = {'operation': operation, 'path': 'main.py', 'content': 'SECRET FILE CONTENT', 'old_text': 'SECRET OLD TEXT', 'new_text': 'SECRET NEW TEXT', 'task': 'Fix parser'}
    start = coding_activity('call-1', args)
    end = coding_activity('call-1', args, json.dumps({'error': 'Hash mismatch'}), 12)
    assert start['status'] == 'running'
    assert end['status'] == 'failed' and end['output'] == 'Hash mismatch'
    assert 'SECRET FILE CONTENT' not in json.dumps([start, end])
    assert 'SECRET OLD TEXT' not in json.dumps([start, end]) and 'SECRET NEW TEXT' not in json.dumps([start, end])
    result = coding_activity('call-2', {'operation': 'command', 'command': 'pytest -q'}, json.dumps({'stdout': '1 failed', 'exit_code': 1}))
    assert result['status'] == 'failed' and result['exit_code'] == 1
    assert _step_payload_for({'event': 'on_custom_event', 'name': 'coding_activity', 'data': result}, set(), {}) == result


def test_activity_redacts_common_credentials_and_bounds_output():
    text = public_text('TOKEN=abc Authorization: Bearer super-secret https://user:password@example.com sk-12345678901234567890')
    for secret in ('abc', 'super-secret', 'user:password', 'sk-12345678901234567890'):
        assert secret not in text
    assert len(public_text('x' * 100000)) < 8100


@pytest.mark.parametrize('operation', ['create', 'patch', 'write', 'delete'])
def test_completed_file_activity_has_a_safe_result_receipt(operation):
    result = {'status': operation, 'path': 'App.js', 'sha256': 'a' * 64,
              'content': 'PRIVATE SOURCE', 'stdout': 'PRIVATE OUTPUT'}
    payload = coding_activity('call', {'operation': operation, 'path': 'App.js'}, json.dumps(result))
    assert json.loads(payload['output']) == {key: result[key] for key in ('status', 'path', 'sha256')}
    assert 'PRIVATE' not in json.dumps(payload)


def test_empty_instruction_inventory_does_not_render_as_an_unexplained_json_array():
    payload = coding_activity('rules', {'operation': 'instructions'}, json.dumps({
        'repository_instructions': {'files': [], 'issues': [], 'complete': True},
    }))
    assert payload['output'] == ''
    assert payload['instructions_complete'] is True


def test_command_activity_uses_actual_returned_directory_and_keeps_task_description():
    args = {'operation': 'command', 'path': 'frontend', 'command': 'npm test', 'task': 'Run frontend tests'}
    start = coding_activity('call', args)
    assert start['cwd'] == 'frontend' and 'path' not in start
    end = coding_activity('call', args, json.dumps({'exit_code': 0, 'cwd': 'frontend', 'stdout': 'passed'}))
    assert end['cwd'] == 'frontend' and end['detail'] == 'Run frontend tests'


@pytest.mark.asyncio
async def test_tool_dispatch_streams_real_results_with_matching_ids(monkeypatch):
    events = []
    async def emit(name, payload):
        events.append((name, payload))
    monkeypatch.setattr(builder, 'adispatch_custom_event', emit)
    tool = AsyncMock()
    tool.ainvoke.return_value = json.dumps({'stdout': '3 passed', 'exit_code': 0})
    monkeypatch.setitem(builder.TOOL_REGISTRY, 'coding_workspace', tool)
    ctx = ExecutionContext()
    token = set_execution_context(ctx)
    try:
        node = builder.make_tools_node(agent_settings={'coder': {'selected_tools': ['coding_workspace']}})
        result = await node({'messages': [AIMessage(content='', tool_calls=[{'id': 'actual-id', 'name': 'coding_workspace', 'args': {'operation': 'command', 'command': 'pytest -q'}}])], 'current_agent': 'coder', 'sources': [], 'trace_id': None})
    finally:
        reset_execution_context(token)
    activity = [payload for name, payload in events if name == 'coding_activity']
    assert [row['id'] for row in activity] == ['actual-id', 'actual-id']
    assert [row['status'] for row in activity] == ['running', 'completed']
    assert activity[-1]['output'] == '3 passed' and activity[-1]['exit_code'] == 0
    # The reference must be visible in plain content even if a provider does
    # not expose ToolMessage.tool_call_id to the model.
    content = json.loads(result['messages'][0].content)
    assert content['verification_call_id'] == 'actual-id'
    assert content['stdout'] == '3 passed' and content['exit_code'] == 0


@pytest.mark.parametrize('text', [
    'I’ll inspect the app structure and existing message-rendering styles first, then make a focused UI pass.',
    'I’ll focus specifically on the message list/bubbles: first I’ll locate the relevant UI files.',
    '1. I’ll inspect the repository instructions and the current chat/message UI, then make a focused visual improvement.',
])
def test_screenshot_plan_only_responses_are_progress_not_completion(text):
    from app.domains.agents.specialties.coding import coding_progress_only
    assert coding_progress_only(text)


def test_concrete_blockers_and_completed_reports_do_not_force_actions():
    from app.domains.agents.specialties.coding import coding_progress_only
    assert not coding_progress_only('Which part of the message display should change?')
    assert not coding_progress_only('I cannot run the checks because the user declined this command.')
    assert not coding_progress_only('Updated MessageList.tsx and verified with 12 passing tests.')


def test_finish_requires_review_in_this_turn_and_reports_concrete_unfinished_work():
    from langchain_core.messages import HumanMessage, ToolMessage
    from app.domains.agents.specialties.coding import finish_result
    final = {'outcome': 'completed', 'summary': 'Updated the message UI.', 'review_revision': 'reviewed'}
    write = AIMessage(content='', tool_calls=[{'id': 'w', 'name': 'coding_workspace', 'args': {'operation': 'write'}}])
    review = AIMessage(content='', tool_calls=[{'id': 'r', 'name': 'coding_workspace', 'args': {'operation': 'review'}}])
    evidence = [HumanMessage(content='Fix the message UI'), write, ToolMessage(tool_call_id='w', content='{"status":"write"}'), review, ToolMessage(tool_call_id='r', content=json.dumps({'revision': 'reviewed', 'files': [{'path': 'MessagesPanel.tsx'}], 'diff': '-old\n+new'}))]
    result, issue = finish_result({'messages': evidence}, final)
    assert result is None and 'requires update_coding_plan' in issue
    assert finish_result({'messages': evidence + [HumanMessage(content='Make another change')]}, final)[1]
    assert finish_result({'messages': []}, final)[1]
    assert finish_result({'messages': []}, {'outcome': 'blocked', 'summary': 'The tests require unavailable dependencies.'})[1]
    text, issue = finish_result({'messages': []}, {'outcome': 'blocked', 'summary': 'The required environment is unavailable.', 'remaining_work': 'Install the dependencies before checking the change.'})
    assert text is None and 'Before stopping' in issue


@pytest.mark.asyncio
async def test_commands_require_effect_and_purpose_before_execution(monkeypatch, repo_result):
    import uuid
    from app.domains.agents.tools import coding
    operation = AsyncMock(return_value=repo_result({'stdout': 'passed', 'exit_code': 0}))
    monkeypatch.setattr(coding, 'operate', operation)
    ctx = ExecutionContext(user_id=str(uuid.uuid4()), tenant_id=str(uuid.uuid4()), conversation_id=str(uuid.uuid4()), agent_slug='coder')
    token = set_execution_context(ctx)
    try:
        missing = json.loads(await coding.coding_workspace.ainvoke({'operation': 'command', 'command': 'npm run build'}))
        assert 'provide task' in missing['error']
        assert missing['executed'] is False and missing['error_code'] == 'invalid_arguments'
        operation.assert_not_awaited()
        result = json.loads(await coding.coding_workspace.ainvoke({'operation': 'command', 'command': 'npm run build', 'task': 'Compile the frontend', 'reason': 'Verify that the updated message component typechecks'}))
        assert result['exit_code'] == 0
        assert operation.await_args.args[-1]['reason'] == 'Verify that the updated message component typechecks'
    finally:
        reset_execution_context(token)


@pytest.mark.asyncio
async def test_rejected_command_arguments_do_not_claim_execution_or_block_a_corrected_request(monkeypatch, repo_result):
    import uuid
    from app.domains.agents.tools import coding
    events = []
    async def emit(name, payload):
        events.append((name, payload))
    operation = AsyncMock(return_value=repo_result({'exit_code': 0, 'stdout': 'checked'}))
    monkeypatch.setattr(coding, 'operate', operation)
    monkeypatch.setattr(builder, 'adispatch_custom_event', emit)
    monkeypatch.setitem(builder.TOOL_REGISTRY, 'coding_workspace', coding.coding_workspace)
    ctx = ExecutionContext(user_id=str(uuid.uuid4()), tenant_id=str(uuid.uuid4()),
                           conversation_id=str(uuid.uuid4()), agent_slug='coder')
    token = set_execution_context(ctx)
    try:
        node = builder.make_tools_node(agent_settings={'coder': {'selected_tools': ['coding_workspace']}})
        messages = []
        for attempt in range(3):
            args = {'operation': 'command', 'command': 'npm run build', 'task': 'Compile the app'}
            if attempt == 2:
                args['reason'] = 'Check that the changed app compiles'
            messages.append(AIMessage(content='', tool_calls=[{'id': f'call-{attempt}', 'name': 'coding_workspace', 'args': args}]))
            result = await node({'messages': messages, 'current_agent': 'coder', 'sources': [], 'trace_id': None})
            messages.extend(result['messages'])
            if attempt < 2:
                operation.assert_not_awaited()
                assert messages[-1].additional_kwargs['coding_dispatched'] is False
                assert events[-1][1]['status'] == 'blocked' and events[-1][1]['executed'] is False
        operation.assert_awaited_once()
        assert json.loads(messages[-1].content)['exit_code'] == 0
        assert events[-1][1]['status'] == 'completed'
    finally:
        reset_execution_context(token)
