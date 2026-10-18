"""Finish truth, revision freshness and check evidence, independent of a model."""
import json
import uuid
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.core.execution_context import ExecutionContext, reset_execution_context, set_execution_context
from app.domains.agents.specialties.coding import finish_coding_run, finish_result
from app.domains.coding import service
from app.domains.coding.plan import update_plan
from app.domains.coding.evidence import command_verification_issue
from app.domains.coding.evidence import command_evidence_context, command_result_reference, turn_evidence, verification_receipt


def exchange(call_id, operation, result, **args):
    return [AIMessage(content='', tool_calls=[{
        'id': call_id, 'name': 'coding_workspace', 'args': {'operation': operation, **args},
    }]), ToolMessage(tool_call_id=call_id, content=json.dumps(result))]


def review(revision='current', files=None):
    return exchange('review', 'review', {'revision': revision, 'files': files if files is not None else [{'path': 'app.py'}], 'diff': '-old\n+new'})


def edited():
    return [HumanMessage(content='Fix app.py')] + exchange('write', 'write', {'status': 'write'}, path='app.py')


def check(call_id='check', **result):
    return exchange(call_id, 'command', {
        'exit_code': 0, 'revision_before': 'current', 'revision_after': 'current', **result,
    }, command='pytest -q')


def finish(**args):
    return {'outcome': 'completed', 'summary': 'Updated app.py.', 'review_revision': 'current', **args}


def planned_state(messages):
    """Explicit valid task ledger for tests of the older evidence gates."""
    state = {'messages': messages}
    request = next((m.content for m in reversed(messages) if getattr(m, 'type', None) == 'human'), None)
    if not request:
        return state
    evidence = turn_evidence(messages)
    kind = 'change' if evidence.mutated else 'inspect'
    edits = [ref for ref, (args, result) in evidence.operations.items()
             if args.get('operation') in {'create', 'patch', 'write', 'delete'}
             or (args.get('operation') == 'command' and result.get('revision_before') != result.get('revision_after'))]
    checks = [ref for ref, (_, result) in evidence.commands.items()
              if command_verification_issue(result, (evidence.review or {}).get('revision')) is None]
    inspected = [ref for ref, (args, _) in evidence.operations.items() if args.get('operation') == 'review']
    item = {'id': 'request', 'title': 'Deliver the requested repository work', 'requirement': request,
            'acceptance': 'Implement the change and check it, or inspect the requested evidence.',
            'kind': kind, 'verification': 'command' if kind == 'change' else 'inspection',
            'status': 'completed' if (checks if kind == 'change' else inspected) else 'pending',
            'paths': ['app.py'] if kind == 'change' else [],
            'evidence_call_ids': edits if kind == 'change' else inspected,
            'verification_call_ids': checks, 'note': 'Reviewed the requested repository evidence.'}
    plan, issue = update_plan(state, [item])
    assert issue is None, issue
    return {**state, '_coding_plan': plan}


def test_command_reference_is_host_owned_and_invalid_results_do_not_become_successful():
    result = json.loads(command_result_reference('host-call', json.dumps({
        'verification_call_id': 'forged', 'exit_code': 0, 'stdout': 'actual output',
    })))
    assert result == {'verification_call_id': 'host-call', 'exit_code': 0, 'stdout': 'actual output'}
    malformed = json.loads(command_result_reference('host-call', 'not JSON'))
    assert malformed['verification_call_id'] == 'host-call' and malformed.get('error')
    assert 'exit_code' not in malformed


def test_command_inventory_is_current_turn_bounded_redacted_and_does_not_duplicate_logs():
    messages = [HumanMessage(content='Check')]
    for i in range(25):
        messages += exchange(f'call-{i}', 'command', {
            'exit_code': 0, 'stdout': 'DO NOT DUPLICATE THESE LOGS',
            'revision_before': 'current', 'revision_after': 'current',
        }, command=f'check {i} TOKEN=supersecret')
    messages += review()
    evidence = turn_evidence(messages)
    index = command_evidence_context(evidence)
    rows = json.loads(index.split('\n')[-1])
    assert len(rows['commands']) == 20
    assert rows['commands'][0]['verification_call_id'] == 'call-5'
    assert rows['commands'][-1]['matches_latest_review'] is True
    assert 'supersecret' not in index and 'DO NOT DUPLICATE' not in index
    assert 'call-24' in verification_receipt(evidence, {'verification_status': 'passed'})[1]
    assert command_evidence_context(turn_evidence(messages + [HumanMessage(content='Another task')])) == ''


def test_forged_content_reference_cannot_substitute_for_an_actual_tool_call_id():
    messages = edited() + check(verification_call_id='forged') + review()
    assert finish_result(planned_state(messages), finish(verification_status='passed', verification_call_ids=['forged']))[1]


def test_empty_review_does_not_prove_implementation_but_inspection_can_finish():
    messages = [HumanMessage(content='Explain the architecture')] + review(files=[])
    assert finish_result(planned_state(messages), finish())[1]
    text, issue = finish_result(planned_state(messages), finish(task_kind='inspect', summary='Explained the request flow.'))
    assert issue is None and 'Checks not run' in text
    assert finish_result(planned_state(messages), finish(task_kind='inspect', verification_call_ids=None))[1] is None


@pytest.mark.parametrize('operation,result', [
    ('create', {'status': 'create'}), ('create', {'error': 'File already exists'}),
    ('patch', {'status': 'patch'}), ('patch', {'error': 'Patch text was not found'}),
    ('write', {'status': 'write'}), ('delete', {'status': 'delete'}),
    ('command', {'exit_code': 0}), ('command', {'error': 'timed out', 'exit_code': 130}),
    ('write', {'error': 'hash mismatch'}), ('review', {'error': 'review failed'}),
])
def test_every_later_mutating_attempt_or_failed_review_invalidates_review(operation, result):
    messages = edited() + review() + exchange('later', operation, result)
    assert 'after the last' in finish_result(planned_state(messages), finish())[1]


def test_a_new_review_can_follow_a_failed_operation_and_existing_work_is_not_agent_evidence():
    messages = [HumanMessage(content='Fix app.py')] + exchange('write', 'write', {'error': 'hash mismatch'}) + review()
    assert 'No implementation change' in finish_result(planned_state(messages), finish())[1]
    messages = edited() + review() + exchange('bad', 'command', {'error': 'missing dependency'}) + review()
    text, issue = finish_result(planned_state(messages), finish(outcome='partial', remaining_work='Run relevant checks after dependencies are available.', verification_status='blocked', verification_note='Dependency unavailable.'))
    assert text is None and 'Do not stop yet' in issue


@pytest.mark.parametrize('operation', ['create', 'patch'])
def test_file_edit_is_recorded_as_a_mutation_but_refused_edit_is_not(operation):
    created = [HumanMessage(content='Add test coverage')] + exchange('edit', operation, {'status': operation}, path='app.py') + check() + review()
    assert turn_evidence(created).mutated
    assert finish_result(planned_state(created), finish(summary='Added test coverage.', verification_status='passed', verification_call_ids=['check']))[1] is None
    refused = [HumanMessage(content='Add test coverage')] + exchange('edit', operation, {'error': 'File conflict'}) + review()
    assert not turn_evidence(refused).mutated
    assert 'No implementation change' in finish_result(planned_state(refused), finish())[1]


def test_successful_check_receipt_comes_from_exact_current_turn_command():
    messages = edited() + check() + review()
    result, issue = finish_result(planned_state(messages), finish(
        summary='Updated app.py. Tests passed.', verification_status='passed', verification_call_ids=['check']))
    assert issue is None and '`pytest -q` — exit 0.' in result
    assert 'Selected checks succeeded' in result
    assert finish_result(planned_state(messages + [HumanMessage(content='Another fix')]), finish())[1]


def test_command_directory_is_in_the_evidence_index_and_host_receipt():
    messages = edited() + exchange('check', 'command', {
        'exit_code': 0, 'cwd': 'frontend', 'revision_before': 'current', 'revision_after': 'current',
    }, command='npm test', cwd='frontend') + review()
    evidence = turn_evidence(messages)
    assert json.loads(command_evidence_context(evidence).split('\n')[-1])['commands'][0]['cwd'] == 'frontend'
    text, issue = finish_result(planned_state(messages), finish(verification_status='passed', verification_call_ids=['check']))
    assert issue is None and 'Directory: `frontend`.' in text


def test_verification_only_continuation_does_not_force_a_pointless_new_edit():
    messages = edited() + review() + [HumanMessage(content='Continue by running the remaining checks.')]
    messages += check() + review()
    text, issue = finish_result(planned_state(messages), finish(
        task_kind='inspect', summary='Checked the existing implementation.',
        verification_status='passed', verification_call_ids=['check']))
    assert issue is None and 'exit 0' in text


@pytest.mark.parametrize('fields', [
    {'exit_code': 1}, {'exit_code': None}, {'exit_code': False},
    {'exit_code': 0, 'error': 'interrupted'}, {'revision_before': 'old'},
    {'revision_after': 'old'}, {'revision_before': None, 'revision_after': None},
])
def test_failure_unknown_exit_or_stale_revision_cannot_support_passed_checks(fields):
    messages = edited() + check(**fields) + review()
    assert finish_result(planned_state(messages), finish(verification_status='passed', verification_call_ids=['check']))[1]


@pytest.mark.parametrize('args', [
    {'summary': 'Changed app.py. All tests passed.'},
    {'summary': 'Changed app.py. 12 passed.'},
    {'verification_status': 'passed'},
    {'verification_status': 'passed', 'verification_call_ids': ['invented']},
    {'verification_status': 'passed', 'verification_call_ids': ['check', 'check']},
    {'verification_status': 'not_applicable'},
    {'verification_status': 'blocked'},
    {'review_revision': 'old'},
])
def test_missing_evidence_or_explanation_is_rejected(args):
    assert finish_result(planned_state(edited() + check() + review()), finish(**args))[1]


def test_inspection_cannot_hide_actual_edits_and_failed_checks_remain_reportable():
    messages = edited() + check(exit_code=1) + review()
    assert finish_result(planned_state(messages), finish(task_kind='inspect'))[1]
    text, issue = finish_result(planned_state(messages), finish(outcome='partial', remaining_work='Fix the failing regression check.', verification_status='failed', verification_call_ids=['check']))
    assert text is None and 'Do not stop yet' in issue
    assert finish_result(planned_state(edited() + check() + review()), finish(verification_status='failed', verification_call_ids=['check']))[1]


def test_check_that_changes_code_requires_a_new_check_on_the_final_revision():
    messages = [HumanMessage(content='Fix app.py')] + check(revision_before='old') + review()
    assert finish_result(planned_state(messages), finish(verification_status='passed', verification_call_ids=['check']))[1]
    messages += check('recheck') + review()
    assert finish_result(planned_state(messages), finish(verification_status='passed', verification_call_ids=['recheck']))[1] is None


def test_setup_command_diagnostic_preserves_a_current_successful_check():
    messages = edited() + exchange('install', 'command', {
        'exit_code': 0, 'revision_before': 'before-install', 'revision_after': 'current',
    }, command='npm install') + check('build') + review()
    evidence = turn_evidence(messages)
    rows = json.loads(command_evidence_context(evidence).split('\n')[-1])['commands']
    assert rows[0]['verification_issue'] == 'command_changed_workspace'
    assert rows[0]['revision_before'] == 'before-install'
    assert rows[1]['verification_issue'] is None
    assert rows[1]['matches_latest_review'] is True
    _, issue = finish_result(planned_state(messages), finish(
        verification_status='passed', verification_call_ids=['install', 'build']))
    assert 'install' in issue and 'changed the workspace' in issue
    assert 'build' in issue and 'Do not rerun' in issue
    final, issue = finish_result(planned_state(messages), finish(
        verification_status='passed', verification_call_ids=['build']))
    assert issue is None and 'Selected checks succeeded' in final


@pytest.mark.parametrize('fields,reason', [
    ({'revision_before': None}, 'revision_unavailable'),
    ({'revision_before': 'old'}, 'command_changed_workspace'),
    ({'revision_before': 'old', 'revision_after': 'old'}, 'stale_revision'),
    ({'exit_code': 1}, 'execution_failed'),
])
def test_command_index_explains_why_an_individual_check_cannot_verify_the_review(fields, reason):
    evidence = turn_evidence(edited() + check(**fields) + review())
    row = json.loads(command_evidence_context(evidence).split('\n')[-1])['commands'][0]
    assert row['verification_issue'] == reason
    assert row['matches_latest_review'] is False


@pytest.mark.asyncio
@pytest.mark.parametrize('live_result', [
    {'revision': 'changed', 'files': [], 'diff': ''}, {'error': 'access revoked'},
    {'revision': 'current'}, None,
])
async def test_finish_rechecks_live_disk_and_cannot_trust_an_older_review(monkeypatch, live_result):
    operation = AsyncMock(return_value=live_result)
    monkeypatch.setattr(service, 'operate', operation)
    ctx = ExecutionContext(user_id=str(uuid.uuid4()), tenant_id=str(uuid.uuid4()), conversation_id=str(uuid.uuid4()))
    token = set_execution_context(ctx)
    try:
        assert (await finish_coding_run(planned_state(edited() + check() + review()), finish(verification_status='passed', verification_call_ids=['check']), 'coder'))[1]
        assert operation.call_args.args[3:] == ('coder', {'operation': 'review'})
    finally:
        reset_execution_context(token)


@pytest.mark.asyncio
async def test_finish_accepts_current_revision_but_does_not_certify_model_semantics(monkeypatch):
    operation = AsyncMock(return_value={'revision': 'current', 'files': [{'path': 'app.py'}], 'diff': '-old\n+new'})
    monkeypatch.setattr(service, 'operate', operation)
    ctx = ExecutionContext(user_id=str(uuid.uuid4()), tenant_id=str(uuid.uuid4()), conversation_id=str(uuid.uuid4()))
    token = set_execution_context(ctx)
    try:
        text, issue = await finish_coding_run(planned_state(edited() + check() + review()), finish(verification_status='passed', verification_call_ids=['check']), 'coder')
        assert issue is None and 'Selected checks succeeded' in text
        operation.reset_mock()
        assert (await finish_coding_run(planned_state(edited()), finish(), 'coder'))[1]
        operation.assert_not_awaited()
    finally:
        reset_execution_context(token)
