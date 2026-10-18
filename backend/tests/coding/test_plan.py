"""Acceptance ledger tests use actual finish/plan validators, no live model."""
import json

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.domains.agents.specialties.coding import finish_result
from app.domains.coding.plan import coverage_issue, current_request, plan_context, plan_snapshot, update_plan


def action(ref, operation, result, **args):
    return [AIMessage(content='', tool_calls=[{'id': ref, 'name': 'coding_workspace', 'args': {'operation': operation, **args}}]),
            ToolMessage(tool_call_id=ref, content=json.dumps(result))]


def task(id='storage', **fields):
    return {'id': id, 'title': 'Persist notes', 'requirement': 'persistent storage',
            'acceptance': 'A saved note survives restart.', 'paths': ['storage.py'], **fields}


def state():
    return {'messages': [HumanMessage(content='Build a notes app with persistent storage and search.')]}


def save(value, tasks):
    plan, issue = update_plan(value, tasks)
    assert issue is None, issue
    return {**value, '_coding_plan': plan}


def checked(value, revision='current'):
    messages = value['messages'] + action('edit', 'write', {'path': 'storage.py', 'status': 'write'}, path='storage.py')
    messages += action('check', 'command', {'exit_code': 0, 'revision_before': revision, 'revision_after': revision}, command='pytest tests/storage.py')
    messages += action('review', 'review', {'revision': revision, 'files': [{'path': 'storage.py'}], 'diff': '+storage'})
    return {**value, 'messages': messages}


def completed(**fields):
    return task(**{'status': 'completed', 'evidence_call_ids': ['edit'], 'verification_call_ids': ['check'], **fields})


def finish(value, **args):
    return finish_result(value, {'outcome': 'completed', 'summary': 'Implemented notes.', 'review_revision': 'current',
                                 'verification_status': 'passed', 'verification_call_ids': ['check'], **args})


def test_readme_only_reproduction_no_longer_accepts_full_completion():
    value = {'messages': [HumanMessage(content='Implement a notes app with persistent storage, working search, tagging, and behavioral tests.')]}
    value['messages'] += action('readme', 'create', {'status': 'create'}, path='README.md')
    value['messages'] += action('review', 'review', {'revision': 'current', 'files': [{'path': 'README.md'}], 'diff': '+scaffold'})
    text, issue = finish(value, verification_status='not_run', verification_call_ids=[])
    assert text is None and 'requires update_coding_plan' in issue
    value = save(value, [
        task(), task('search', title='Working search', requirement='working search', acceptance='Find notes by their text.', paths=['search.py']),
        task('tags', title='Tagging', requirement='tagging', acceptance='Filter notes by tag.', paths=['tags.py']),
        task('tests', title='Behavioral tests', requirement='behavioral tests', acceptance='Execute production storage, search and tagging behaviors.', paths=['tests/test_notes.py']),
    ])
    issue = finish(value, verification_status='not_run', verification_call_ids=[])[1]
    assert all(f'{id}: pending' in issue for id in ['storage', 'search', 'tags', 'tests'])


def test_done_checkbox_without_real_evidence_is_rejected():
    plan, issue = update_plan(state(), [completed()])
    assert plan is None and 'implementation_evidence_missing' in issue


def test_required_items_cannot_be_removed_or_weakened():
    value = save(state(), [task(), task('search', title='Search', requirement='search', acceptance='Find saved notes.')])
    assert 'Keep every existing task' in update_plan(value, [task()])[1]
    assert 'retained' in update_plan(value, [task(acceptance='Display a storage label.'), value['_coding_plan']['tasks'][1]])[1]
    assert 'quote' in update_plan(state(), [task(requirement='Invented request')])[1]


def test_only_actual_implementation_targets_and_successful_current_checks_allow_done():
    value = checked(save(state(), [task()]))
    value = save(value, [completed()])
    assert coverage_issue(value) is None
    final, issue = finish(value)
    assert issue is None and 'pytest tests/storage.py' in final
    assert value['_coding_plan']['requests'][0]['text'] == state()['messages'][0].content
    assert plan_snapshot(value)['tasks'][0]['status'] == 'completed'


@pytest.mark.parametrize('fields,reason', [
    ({'paths': ['search.py']}, 'targets_not_evidenced'),
    ({'evidence_call_ids': ['invented']}, 'implementation_evidence_missing'),
    ({'evidence_call_ids': ['review']}, 'implementation_evidence_missing'),
    ({'verification_call_ids': ['invented']}, 'verification_evidence_missing'),
    ({'verification_call_ids': []}, 'verification_evidence_missing'),
    ({'verification': 'manual'}, 'manual_verification_pending'),
])
def test_completion_evidence_cannot_be_substituted(fields, reason):
    value = checked(state())
    assert reason in update_plan(value, [completed(**fields)])[1]


def test_failed_checks_and_stale_revision_reopen_visible_tasks_and_block_finish():
    value = save(checked(state()), [completed()])
    value['messages'] += action('later', 'write', {'status': 'write', 'path': 'storage.py'}, path='storage.py')
    assert plan_snapshot(value)['tasks'][0]['status'] == 'needs_verification'
    value['messages'] += action('review-2', 'review', {'revision': 'new', 'files': [{'path': 'storage.py'}], 'diff': '+new'})
    assert 'stale' in coverage_issue(value)
    assert 'unresolved' in finish(value, review_revision='new', verification_status='not_run', verification_call_ids=[])[1]
    value['messages'] += action('failed', 'command', {'exit_code': 1, 'revision_before': 'new', 'revision_after': 'new'})
    value['messages'] += action('review-3', 'review', {'revision': 'new', 'files': [{'path': 'storage.py'}], 'diff': '+new'})
    assert 'verification_evidence_missing' in update_plan(value, [completed(verification_call_ids=['failed'])])[1]


def test_unfinished_tasks_survive_continue_and_prevent_partial_exit():
    value = save(state(), [task()])
    first_request = current_request(value)
    value['messages'] += [HumanMessage(content='Continue and add tags too.')]
    assert 'for this user request' in coverage_issue(value)
    value = save(value, [task(), task('tags', title='Tag notes', requirement='tags', acceptance='Filter notes by tag.', paths=['tags.py'])])
    assert len(value['_coding_plan']['requests']) == 2
    assert value['_coding_plan']['requests'][0] == first_request
    assert 'persistent storage' in plan_context(value) and 'tags' in plan_context(value)
    text, issue = finish(value, outcome='partial', summary='Storage is unfinished.', remaining_work='Continue implementation.',
                         verification_status='not_run', verification_call_ids=[])
    assert text is None and 'Do not stop yet' in issue and 'Tag notes' in issue


def test_continuation_can_reuse_actual_check_ids_without_rerunning():
    value = save(checked(state()), [completed()])
    value['messages'] += [HumanMessage(content='Review the result.')]
    value['messages'] += action('new-review', 'review', {'revision': 'current', 'files': [{'path': 'storage.py'}], 'diff': '+storage'})
    value = save(value, [completed()])
    assert coverage_issue(value) is None
    text, issue = finish(value, task_kind='inspect', summary='Reviewed the existing implementation.')
    assert issue is None and 'pytest tests/storage.py' in text


def test_completion_must_report_all_retained_task_checks_in_the_receipt():
    value = save(checked(state()), [completed()])
    assert 'every required task' in finish(value, verification_status='not_run', verification_call_ids=[])[1]


def test_inspection_requires_real_evidence_and_an_explanation():
    value = state()
    value['messages'] += action('read', 'read', {'path': 'storage.py', 'content': 'production source'}, path='storage.py')
    value['messages'] += action('review', 'review', {'revision': 'current', 'files': [], 'diff': ''})
    item = task(kind='inspect', verification='inspection', status='completed', evidence_call_ids=['read'], note='Explained the actual storage path.')
    value = save(value, [item])
    assert finish(value, task_kind='inspect', verification_status='not_run', verification_call_ids=[])[1] is None
    assert 'verification_evidence_missing' in update_plan(value, [{**item, 'note': ''}])[1]
    value['messages'] += action('write', 'write', {'status': 'write'}, path='storage.py')
    value['messages'] += action('new-review', 'review', {'revision': 'changed', 'files': [{'path': 'storage.py'}], 'diff': '+new'})
    assert plan_snapshot(value)['tasks'][0]['status'] == 'needs_verification'
    assert 'fresh inspection' in update_plan(value, [item])[1]


def test_schema_rejects_oversize_duplicate_unknown_status_and_multiple_active_tasks():
    assert update_plan(state(), [task(status='done')])[1]
    assert update_plan(state(), [task(), task()])[1]
    assert update_plan(state(), [task(title='x' * 201)])[1]
    assert update_plan(state(), [task(extra='untrusted')])[1]
    assert update_plan(state(), [task(paths=['../outside.py'])])[1]
    assert update_plan(state(), [task(status='in_progress'), task('search', status='in_progress', requirement='search')])[1]


def test_plan_only_emits_bounded_public_text_not_tool_bodies():
    value = checked(state())
    value = save(value, [completed(note='TOKEN=private-token')])
    snapshot = json.dumps(plan_snapshot(value))
    assert 'private-token' not in snapshot
    assert 'pytest tests/storage.py' not in snapshot


def test_expo_repair_and_build_success_do_not_justify_skipping_pending_ui_work():
    value = checked(state())
    tasks = [completed(), task('search', title='Improve note-taking UI', requirement='search', acceptance='Implement the searchable note UI.', paths=['App.tsx']),
             task('bundle', title='Verify the web bundle', requirement='search', acceptance='Export the production web bundle.', kind='inspect', paths=[])]
    value = save(value, tasks)
    text, issue = finish(value, outcome='partial', summary='The Expo mismatch is fixed. No browser is available.', remaining_work='The user should test the UI.')
    assert text is None and 'Improve note-taking UI' in issue and 'Verify the web bundle' in issue
    assert 'Do not stop yet' in issue


def test_manual_walkthrough_only_allows_partial_after_all_executable_work_is_checked():
    value = checked(state())
    manual = task('visual', title='User visual walkthrough', requirement='search', acceptance='Confirm layout on the device.',
                  kind='inspect', verification='manual', paths=[], status='blocked', blocker='manual_verification', note='The user supplies screenshots and tests the device.')
    value = save(value, [completed(), manual])
    text, issue = finish(value, outcome='partial', summary='The implementation and automated checks are complete.', remaining_work='Please perform the device walkthrough.')
    assert issue is None and 'User visual walkthrough (blocked)' in text
    assert 'Persist notes (pending)' not in text


def test_a_failing_application_test_is_not_an_environment_blocker():
    value = state()
    value['messages'] += action('fail', 'command', {'exit_code': 1, 'stdout': 'AssertionError: storage loses notes'})
    plan, issue = update_plan(value, [task(status='blocked', blocker='environment', blocker_call_ids=['fail'], note='The regression failed.')])
    assert plan is None and 'infrastructure/access failure' in issue
    assert 'actual blocker_call_ids' in update_plan(value, [task(status='blocked', blocker='environment', blocker_call_ids=['invented'], note='Need access.')])[1]
    assert 'separate inspection' in update_plan(value, [task(status='blocked', blocker='manual_verification', note='No browser.')])[1]


def test_recorded_denial_blocks_only_affected_tasks_and_their_dependencies():
    value = state()
    value['messages'] += action('denied', 'command', {'error': 'Command was not approved.', 'exit_code': 126, 'approval_source': 'denied'})
    denied = task(status='blocked', blocker='approval', blocker_call_ids=['denied'], note='The required command was denied.')
    dependent = task('search', title='Dependent search', requirement='search', acceptance='Search persisted notes.', depends_on=['storage'])
    value = save(value, [denied, dependent])
    text, issue = finish(value, outcome='blocked', summary='The required command was denied.', remaining_work='Approve the required command to continue.', verification_status='blocked', verification_call_ids=[], verification_note='Permission denied.')
    assert issue is None and 'Remaining required tasks' in text
    independent = task('independent', title='Independent UI polish', requirement='search', acceptance='Improve search controls.')
    value = save(value, [denied, dependent, independent])
    assert 'Independent UI polish' in finish(value, outcome='partial', summary='Permission denied.', remaining_work='Approve the command.', verification_status='not_run', verification_call_ids=[])[1]
    value['messages'] += [HumanMessage(content='Continue.')]
    assert 'recorded denial' in update_plan(value, [denied, dependent, independent])[1] or 'actual blocker_call_ids' in update_plan(value, [denied, dependent, independent])[1]


def test_user_question_is_scoped_and_not_a_partial_exit_shortcut():
    blocked = task(status='blocked', blocker='user_input', note='Which existing storage service must this integrate with?')
    value = save(state(), [blocked])
    args = {'summary': 'The storage service choice is required.', 'remaining_work': blocked['note'], 'verification_status': 'not_run', 'verification_call_ids': []}
    assert 'Do not stop yet' in finish(value, outcome='partial', **args)[1]
    assert finish(value, outcome='needs_input', **args)[1] is None
    value = save(value, [blocked, task('search', title='Independent search controls', requirement='search', acceptance='Render accessible search controls.')])
    assert 'Independent search controls' in finish(value, outcome='needs_input', **args)[1]


def test_manual_verification_cannot_be_an_implementation_dependency_and_cycles_are_rejected():
    manual = task('manual', requirement='search', kind='inspect', verification='manual', paths=[])
    assert 'cannot be a dependency' in update_plan(state(), [task(depends_on=['manual']), manual])[1]
    assert 'cycles' in update_plan(state(), [task(depends_on=['search']), task('search', requirement='search', depends_on=['storage'])])[1]
    assert 'existing task IDs' in update_plan(state(), [task(depends_on=['unknown'])])[1]


def test_legacy_coarse_manual_task_can_split_verification_without_dropping_requirements():
    value = save(state(), [task(verification='manual')])
    assert 'retained' in update_plan(value, [task(verification='command')])[1]
    manual = task('visual', kind='inspect', verification='manual', status='blocked', blocker='manual_verification', note='Confirm the UI on the device.', paths=[])
    value = save(value, [task(verification='command'), manual])
    assert value['_coding_plan']['tasks'][0]['acceptance'] == task()['acceptance']
