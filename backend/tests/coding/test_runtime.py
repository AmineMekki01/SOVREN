"""Runtime permissions, job receipts and screenshot input without a live provider."""
import base64
import json
import uuid
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import HumanMessage

from app.core.execution_context import ExecutionContext, reset_execution_context, set_execution_context
from app.domains.coding.browser import browser_image_message, screenshot, with_browser_image
from app.domains.coding.evidence import command_evidence_context, command_verification_issue, turn_evidence, verification_receipt
from app.domains.coding.plan import coverage_issue, stop_issue
from tests.coding.test_completion import exchange, planned_state, review


def test_jobs_require_actual_terminal_status_and_current_revision():
    messages = [HumanMessage(content='Check the app')]
    started = {'job_id': 'owned', 'job_kind': 'command', 'state': 'running', 'command': 'npm test'}
    messages += exchange('start', 'command_start', started, command='npm test') + review()
    evidence = turn_evidence(messages)
    assert evidence.commands == {} and evidence.jobs['owned']['state'] == 'running'
    assert 'owned' in command_evidence_context(evidence)
    state = planned_state(messages)
    assert 'still running' in coverage_issue(state)
    assert 'still running' in stop_issue(state, 'partial')
    final = {**started, 'state': 'completed', 'exit_code': 0, 'revision_before': 'current', 'revision_after': 'current'}
    messages += exchange('finished', 'command_status', final, job_id='owned') + review()
    evidence = turn_evidence(messages)
    assert evidence.commands['finished'][0]['command'] == 'npm test'
    receipt, issue = verification_receipt(evidence, {'verification_status': 'passed', 'verification_call_ids': ['finished']})
    assert issue is None and 'npm test' in receipt
    assert command_verification_issue(final, 'later') == 'stale_revision'
    assert command_verification_issue({**final, 'job_kind': 'server'}, 'current') == 'execution_failed'
    assert command_verification_issue({**final, 'state': 'running'}, 'current') == 'execution_failed'
    assert command_verification_issue({**final, 'state': 'cancelled', 'error': 'Cancelled.'}, 'current') == 'execution_failed'


def test_browser_assertions_are_checks_but_navigation_and_screenshots_are_not():
    messages = [HumanMessage(content='Test the form')]
    messages += exchange('open', 'browser_open', {'snapshot': 'Save', 'revision_before': 'current', 'revision_after': 'current'})
    messages += exchange('shot', 'browser_screenshot', {'screenshot_sha256': 'hash'})
    assert turn_evidence(messages).commands == {}
    messages += exchange('assert', 'browser_assert', {'exit_code': 0, 'stdout': 'Passed', 'revision_before': 'current', 'revision_after': 'current'}, assertion='text', selector='text=Saved') + review()
    evidence = turn_evidence(messages)
    assert command_verification_issue(evidence.commands['assert'][1], 'current') is None


def test_only_valid_bounded_images_are_injected_into_current_model_context():
    image = 'data:image/jpeg;base64,' + base64.b64encode(b'\xff\xd8\xff\xe0fixture').decode()
    captured = screenshot(image)
    assert captured and len(captured['sha256']) == 64
    for invalid in ['data:image/png;base64,aGVsbG8=', image + '!', 'data:image/jpeg;base64,' + 'a' * 320001]:
        assert screenshot(invalid) is None
    history = exchange('shot', 'browser_screenshot', {'image_shared': True})
    state = {'_coding_browser_image': {**captured, 'call_id': 'shot', 'revision': 'current', 'url': 'http://localhost:8081'}}
    observation = browser_image_message(state, 'gpt-5.6-luna', history)
    assert observation.type == 'human' and observation.content[1]['image_url']['url'] == image
    assert 'untrusted' in observation.content[0]['text']
    assert 'data:image' not in history[-1].content
    assert browser_image_message(state, 'unsupported-model', history) is None
    assert browser_image_message(state, 'gpt-5.6', history) is None
    assert browser_image_message(state, 'gpt-3.5-turbo', history) is None
    assert browser_image_message(state, 'gpt-5.6-luna', []) is None
    assert browser_image_message({}, 'gpt-5.6-luna', history) is None


def test_optional_screenshot_cannot_displace_the_request_or_fail_its_context_budget():
    from app.domains.agents.graph.context import HistoryBudgetError
    messages = [HumanMessage(content='Retain this original request')]
    observation = HumanMessage(content=[{'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,fixture'}}])
    def no_room(candidate):
        raise HistoryBudgetError('Optional image exceeds remaining capacity')
    assert with_browser_image(messages, observation, no_room) is messages
    assert with_browser_image(messages, None, no_room) is messages
    accepted = with_browser_image(messages, observation, lambda candidate: 100)
    assert accepted == [*messages, observation] and len(messages) == 1


@pytest.mark.asyncio
async def test_real_tool_node_keeps_images_out_of_tool_text_and_retains_latest_consented_observation(monkeypatch, repo_result):
    from app.domains.agents.tools import coding
    from app.domains.agents.graph.builder import make_tools_node
    from langchain_core.messages import AIMessage
    image = 'data:image/jpeg;base64,' + base64.b64encode(b'\xff\xd8\xff\xe0fixture').decode()
    operation = AsyncMock(return_value=repo_result({'image_data': image, 'url': 'http://localhost:8081', 'observed_revision': 'source'}))
    monkeypatch.setattr(coding, 'operate', operation)
    token = set_execution_context(ExecutionContext(user_id=str(uuid.uuid4()), tenant_id=str(uuid.uuid4()), conversation_id=str(uuid.uuid4()), agent_slug='coder'))
    try:
        node = make_tools_node({'coder': {'tools': ['coding_workspace'], 'selected_tools': ['coding_workspace']}})
        state = {'current_agent': 'coder', 'messages': [AIMessage(content='', tool_calls=[{'name':'coding_workspace','id':'shot','args':{'operation':'browser_screenshot'}}])]}
        result = await node(state)
        assert result['_coding_browser_image']['data'] == image
        assert result['_coding_browser_image']['revision'] == 'source'
        text = json.loads(result['messages'][0].content)
        assert text['image_shared'] is True and text['evidence_call_id'] == 'shot'
        assert 'image_data' not in text and image not in result['messages'][0].content
    finally:
        reset_execution_context(token)


@pytest.mark.asyncio
async def test_actual_tool_promotes_long_commands_and_preserves_job_arguments(monkeypatch, repo_result):
    from app.domains.agents.tools import coding
    operation = AsyncMock(return_value=repo_result({'job_id': 'job', 'state': 'running'}, 'ui'))
    monkeypatch.setattr(coding, 'operate', operation)
    token = set_execution_context(ExecutionContext(user_id=str(uuid.uuid4()), tenant_id=str(uuid.uuid4()), conversation_id=str(uuid.uuid4()), agent_slug='coder'))
    try:
        await coding.coding_workspace.ainvoke({'operation': 'command', 'cwd': 'ui', 'command': 'npm test', 'timeout_seconds': 900, 'task': 'Run tests', 'reason': 'Check the change'})
        body = operation.call_args.args[-1]
        assert body['operation'] == 'command_start' and body['timeout_seconds'] == 900 and body['cwd'] == 'ui'
        operation.return_value = repo_result({'job_id': 'job', 'state': 'running'})
        await coding.coding_workspace.ainvoke({'operation': 'command_start', 'command': 'npm test', 'task': 'Run tests', 'reason': 'Check the change'})
        assert operation.call_args.args[-1]['timeout_seconds'] == 1800
        await coding.coding_workspace.ainvoke({'operation': 'command_status', 'job_id': 'job', 'wait_seconds': 100})
        assert operation.call_args.args[-1]['wait_seconds'] == 20
        before = operation.await_count
        result = json.loads(await coding.coding_workspace.ainvoke({'operation': 'command_start', 'command': 'echo no explanation'}))
        assert result['executed'] is False and operation.await_count == before
        operation.side_effect = RuntimeError('Desktop offline')
        unknown = json.loads(await coding.coding_workspace.ainvoke({'operation': 'command_status', 'job_id': 'job'}))
        assert unknown['state'] == 'unknown' and unknown['job_id'] == 'job' and unknown['execution_unknown'] is True
    finally:
        reset_execution_context(token)


def test_job_tools_cannot_bypass_denial_and_new_browser_observations_allow_real_recovery():
    from app.domains.coding.recovery import CodingRecovery
    recovery = CodingRecovery()
    command = {'operation': 'command_start', 'command': 'npm test'}
    recovery.observe('denied', command, {'error': 'Not approved', 'exit_code': 126, 'approval_source': 'denied'})
    assert recovery.check({**command, 'operation': 'command'})['error_code'] == 'approval_not_granted'
    assertion = {'operation': 'browser_assert', 'selector': 'text=Saved', 'assertion': 'visible'}
    recovery.observe('first', assertion, {'error': 'Not visible', 'exit_code': 1})
    recovery.observe('second', assertion, {'error': 'Not visible', 'exit_code': 1})
    assert recovery.check(assertion)['error_code'] == 'repeated_failure'
    recovery.observe('filled', {'operation': 'browser_fill', 'selector': 'textarea', 'value': 'note'}, {'snapshot': 'Draft note'})
    assert recovery.check(assertion) is None


@pytest.mark.asyncio
async def test_server_job_controls_require_workspace_owner_and_live_agent_access(client, auth_headers, other_headers, coding_env, session_factory):
    from app.models import AgentSettings
    from tests.coding.test_coding import start
    _, conversation, _, agent, execute = coding_env
    await start(client, auth_headers, coding_env)
    job_id = str(uuid.uuid4())
    execute.return_value = {'jobs': [{'job_id': job_id, 'state': 'running', 'stdout': 'actual output'}]}
    endpoint = f'/api/coding/conversations/{conversation}/jobs'
    assert (await client.get(endpoint, headers=auth_headers)).json()['jobs'][0]['stdout'] == 'actual output'
    count = execute.await_count
    assert (await client.get(endpoint, headers=other_headers)).status_code == 404
    assert (await client.post(endpoint + f'/{job_id}/cancel', headers=other_headers)).status_code == 404
    assert execute.await_count == count
    execute.return_value = {'job_id': job_id, 'state': 'cancelled', 'exit_code': 130}
    stopped = await client.post(endpoint + f'/{job_id}/cancel', headers=auth_headers)
    assert stopped.status_code == 200 and stopped.json()['exit_code'] == 130
    assert execute.call_args.args[-1]['operation'] == 'command_cancel'
    async with session_factory() as db:
        row = await db.get(AgentSettings, agent.id)
        row.is_published = False
        await db.commit()
    count = execute.await_count
    assert (await client.get(endpoint, headers=auth_headers)).status_code == 403
    assert execute.await_count == count
