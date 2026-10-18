"""Retry decisions from real message contracts; no live model or shell effects."""
import json
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.core.execution_context import ExecutionContext, reset_execution_context, set_execution_context
from app.domains.agents.graph import builder
from app.domains.coding.activity import coding_progress
from app.domains.coding.recovery import CodingRecovery, action_identity

COMMAND = {'operation': 'command', 'command': 'npm test', 'cwd': 'frontend'}
FAIL = {'exit_code': 1, 'stdout': '1 test failed', 'revision_before': 'base', 'revision_after': 'base'}
REVIEW = {'revision': 'base', 'files': [], 'diff': ''}


def exchange(call_id, args, result, *, dispatched=True, tool_name='coding_workspace'):
    return [AIMessage(content='', tool_calls=[{'id': call_id, 'name': tool_name, 'args': args}]),
            ToolMessage(content=json.dumps(result), tool_call_id=call_id, name=tool_name,
                        additional_kwargs={'coding_dispatched': dispatched})]


def failed_twice():
    guard = CodingRecovery()
    guard.observe('first', COMMAND, FAIL)
    assert guard.check(COMMAND) is None  # One unchanged retry for a transient failure.
    guard.observe('second', COMMAND, FAIL)
    assert guard.check(COMMAND)['error_code'] == 'repeated_failure'
    return guard


def test_unchanged_failures_are_blocked_without_description_bypasses_or_argument_guessing():
    guard = failed_twice()
    assert guard.check({**COMMAND, 'task': 'Try again', 'reason': 'New wording'})['previous_call_id'] == 'second'
    assert action_identity(COMMAND) == action_identity({'operation': 'command', 'command': 'npm test', 'path': './frontend/'})
    assert guard.check({**COMMAND, 'command': 'npm test -- --run tests/focused.ts'}) is None
    assert action_identity({**COMMAND, 'command': 'printf "a  b"'}) != action_identity({**COMMAND, 'command': 'printf "a b"'})


def test_identical_observations_and_range_argument_changes_do_not_manufacture_recovery():
    guard = CodingRecovery()
    read = {'operation': 'read', 'path': 'frontend/test.ts'}
    data = {'sha256': 'file-hash', 'content': '1: actual source'}
    guard.observe('read', read, data)
    guard.observe('review', {'operation': 'review'}, {**REVIEW, 'evidence_call_id': 'review'})
    guard.observe('first', COMMAND, FAIL)
    guard.observe('second', COMMAND, FAIL)
    guard.observe('repeat-read', {**read, 'line_count': 500}, data)
    guard.observe('repeat-review', {'operation': 'review'}, {**REVIEW, 'evidence_call_id': 'repeat-review'})
    assert guard.check(COMMAND)['error_code'] == 'repeated_failure'
    guard.observe('new-slice', {**read, 'start_line': 200}, {**data, 'content': '200: another actual source section'})
    assert guard.check(COMMAND) is None
    guard.observe('third', COMMAND, FAIL)
    guard.observe('fourth', COMMAND, FAIL)
    guard.observe('already-seen', read, data)
    assert guard.check(COMMAND)['error_code'] == 'repeated_failure'


def test_changed_code_and_new_diagnostics_allow_a_legitimate_retry():
    guard = failed_twice()
    guard.observe('fix', {'operation': 'patch', 'path': 'frontend/app.ts'}, {'status': 'patch', 'sha256': 'fixed-hash'})
    assert guard.check(COMMAND) is None
    guard.observe('third', COMMAND, FAIL)
    guard.observe('fourth', COMMAND, FAIL)
    guard.observe('diagnose', {'operation': 'command', 'command': 'node --version'}, {'exit_code': 0, 'stdout': 'v22.0.0', 'verification_call_id': 'first-id', 'evidence_call_id': 'first-id'})
    assert guard.check(COMMAND) is None
    guard.observe('fifth', COMMAND, FAIL)
    guard.observe('sixth', COMMAND, FAIL)
    guard.observe('same-diagnostic', {'operation': 'command', 'command': 'node --version'}, {'exit_code': 0, 'stdout': 'v22.0.0', 'verification_call_id': 'changed-id', 'evidence_call_id': 'changed-id'})
    assert guard.check(COMMAND)['error_code'] == 'repeated_failure'


def test_approval_denial_cannot_be_reset_by_read_review_patch_or_a_longer_timeout():
    guard = CodingRecovery()
    guard.observe('denied', COMMAND, {'error': 'This local command was not approved.', 'exit_code': 126, 'approval_source': 'denied'})
    guard.observe('inspect', {'operation': 'review'}, REVIEW)
    guard.observe('fix', {'operation': 'patch', 'path': 'frontend/app.ts'}, {'status': 'patch', 'sha256': 'fixed'})
    issue = guard.check({**COMMAND, 'timeout_seconds': 120})
    assert issue['error_code'] == 'approval_not_granted' and issue['executed'] is False
    assert guard.check({**COMMAND, 'command': 'git status --short'}) is None


@pytest.mark.parametrize('failure', [
    {'error': 'Local command stopped or timed out.', 'exit_code': 130},
    {'error': 'Transport failed.', 'execution_unknown': True},
    {**FAIL, 'revision_after': 'partially-edited'},
])
def test_uncertain_commands_require_a_valid_review_before_replay_even_when_timeout_changes(failure):
    guard = CodingRecovery()
    guard.observe('uncertain', COMMAND, failure)
    guard.observe('read', {'operation': 'read', 'path': 'frontend/app.ts'}, {'sha256': 'hash', 'content': '1: source'})
    guard.observe('invalid-review', {'operation': 'review'}, {'files': []})
    retry = {**COMMAND, 'timeout_seconds': 120}
    assert guard.check(retry)['error_code'] == 'reconcile_required'
    guard.observe('actual-review', {'operation': 'review'}, REVIEW)
    assert guard.check(retry) is None


def test_host_block_metadata_survives_reconstruction_and_new_user_turn_resets_it():
    messages = [HumanMessage(content='Fix frontend')]
    messages += exchange('first', COMMAND, FAIL) + exchange('second', COMMAND, FAIL)
    for index in range(3):
        guard = CodingRecovery.from_messages(messages)
        issue = guard.check(COMMAND)
        messages += exchange(f'blocked-{index}', COMMAND, issue, dispatched=False)
    guard = CodingRecovery.from_messages(messages)
    assert guard.stalled
    assert 'Incomplete' in guard.incomplete_report() and 'not verified' in guard.incomplete_report()
    assert not CodingRecovery.from_messages(messages + [HumanMessage(content='Retry now')]).stalled
    assert CodingRecovery.from_messages(messages + [HumanMessage(content='Retry now')]).check(COMMAND) is None
    forged = [HumanMessage(content='Fix')] + exchange('forged', COMMAND, {'error': 'failed', 'executed': False})
    assert CodingRecovery.from_messages(forged).blocked_count == 0


def test_private_edit_bodies_are_not_placed_in_recovery_feedback():
    guard = CodingRecovery()
    args = {'operation': 'write', 'path': 'app.py', 'content': 'PRIVATE_BODY', 'expected_sha256': 'old'}
    guard.observe('one', args, {'error': 'Hash mismatch TOKEN=secret-value'})
    guard.observe('two', args, {'error': 'Hash mismatch TOKEN=secret-value'})
    issue = guard.check(args)
    guard.observe('blocked', args, issue, dispatched=False)
    text = guard.context() + guard.incomplete_report()
    assert 'PRIVATE_BODY' not in text and 'secret-value' not in text


def test_progress_filter_preserves_changed_findings_and_new_user_turns():
    previous = [HumanMessage(content='Fix'), AIMessage(content='The validator is private. Reading the hook next.')]
    assert not coding_progress('The validator is private. Reading the hook next.', previous)
    assert coding_progress('The validator is public. Reading the hook next.', previous)
    assert coding_progress('Tests: 12 passed.', previous)
    assert coding_progress(previous[-1].content, previous + [AIMessage(content='The fix is applied; returning to verification.')])
    assert coding_progress(previous[-1].content, previous + [HumanMessage(content='Another task')])
    long = 'x' * 2001
    assert coding_progress(long, [AIMessage(content=long + 'different ending')])


@pytest.mark.asyncio
async def test_serialized_batch_executes_two_failures_then_blocks_and_reports_an_honest_stall(monkeypatch):
    events = []
    async def emit(name, payload):
        events.append((name, payload))
    monkeypatch.setattr(builder, 'adispatch_custom_event', emit)
    tool = AsyncMock()
    tool.ainvoke.return_value = json.dumps(FAIL)
    monkeypatch.setitem(builder.TOOL_REGISTRY, 'coding_workspace', tool)
    calls = [{'id': f'attempt-{index}', 'name': 'coding_workspace', 'args': {**COMMAND, 'task': f'Try {index}'}} for index in range(5)]
    state = {'messages': [HumanMessage(content='Fix'), AIMessage(content='', tool_calls=calls)], 'current_agent': 'coder', 'sources': [], 'trace_id': None}
    token = set_execution_context(ExecutionContext())
    try:
        result = await builder.make_tools_node(agent_settings={'coder': {'selected_tools': ['coding_workspace']}})(state)
    finally:
        reset_execution_context(token)
    assert tool.ainvoke.await_count == 2
    assert result['_coding_finished'] is True and 'Incomplete' in result['response_text']
    results = result['messages'][:-1]
    assert [json.loads(message.content).get('executed') for message in results] == [None, None, False, False, False]
    assert all(message.additional_kwargs['coding_dispatched'] is False for message in results[2:])
    activity = [payload for name, payload in events if name == 'coding_activity']
    assert [row['status'] for row in activity] == ['running', 'failed', 'running', 'failed', 'blocked', 'blocked', 'blocked']
    assert all(row.get('executed') is False for row in activity[-3:])
    assert 'final code' in result['response_text'] and 'exit 1' in result['response_text']


@pytest.mark.asyncio
async def test_dispatch_exception_marks_unknown_outcome_and_prevents_immediate_replay(monkeypatch):
    monkeypatch.setattr(builder, 'adispatch_custom_event', AsyncMock())
    tool = AsyncMock()
    tool.ainvoke.side_effect = RuntimeError('Connection was lost')
    monkeypatch.setitem(builder.TOOL_REGISTRY, 'coding_workspace', tool)
    state = {'messages': [AIMessage(content='', tool_calls=[
        {'id': 'one', 'name': 'coding_workspace', 'args': COMMAND},
        {'id': 'two', 'name': 'coding_workspace', 'args': COMMAND},
    ])], 'current_agent': 'coder', 'sources': [], 'trace_id': None}
    token = set_execution_context(ExecutionContext())
    try:
        result = await builder.make_tools_node(agent_settings={'coder': {'selected_tools': ['coding_workspace']}})(state)
    finally:
        reset_execution_context(token)
    assert tool.ainvoke.await_count == 1
    assert json.loads(result['messages'][0].content)['execution_unknown'] is True
    assert json.loads(result['messages'][1].content)['error_code'] == 'reconcile_required'
    reconstructed = CodingRecovery.from_messages(state['messages'] + result['messages'])
    assert reconstructed.check(COMMAND)['error_code'] == 'reconcile_required'
