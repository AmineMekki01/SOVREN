"""Synthetic models, real graph/SSE/persistence: a plan must lead to actions."""
import json

import pytest
from langchain_core.messages import AIMessage
from langchain_core.language_models.base import BaseLanguageModel
from langgraph.checkpoint.memory import MemorySaver

from app.domains.agents.graph import builder
from app.domains.agents.runtime import llm
from app.domains.agents.runtime.loader import AgentRuntime
from app.domains.agents.runtime.registry import AgentSpec
from app.domains.chat.routers import chat
from app.main import app
from tests.conftest import seed_runtime
from tests.chat.test_streaming_steps import _ScriptedChatModel


def plan_action(ref, requirement, *, completed=False, edit='edit', check='check', kind='change'):
    return AIMessage(content='', tool_calls=[{'id': ref, 'name': 'update_coding_plan', 'args': {'tasks': [{
        'id': 'request', 'title': 'Deliver the requested change' if kind == 'change' else 'Inspect the requested evidence',
        'requirement': requirement, 'acceptance': 'Check the requested repository behavior and review the result.',
        'kind': kind, 'verification': 'command', 'paths': ['app.py'] if kind == 'change' else [],
        'status': 'completed' if completed else 'in_progress',
        'evidence_call_ids': [edit] if completed else [], 'verification_call_ids': [check] if completed else [],
    }]}}])


@pytest.mark.asyncio
async def test_plan_only_reply_continues_to_actions_and_persisted_final_report(client, auth_headers, coding_env, session_factory, monkeypatch):
    _, cid, connector, agent, executor = coding_env
    from unittest.mock import AsyncMock
    monkeypatch.setattr(chat, 'start_title_generation', lambda *a: None)
    monkeypatch.setattr(chat, 'ensure_conversation_title', AsyncMock(return_value='Coding test'))
    setup = await client.put(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers,
                             json={'agent_slug': agent.slug, 'connector_id': str(connector.id)})
    assert setup.status_code == 200
    async def execute(method, path, body):
        if (body.get('action') or body['operation']) == 'read':
            return {'error': 'Executor is unavailable.', 'error_code': 'executor_unavailable'}
        return {'files': [], 'diff': '', 'revision': 'actual-review', 'truncated': False}
    executor.side_effect = execute
    # Deliberately exceed the former quick/deep coding caps, after an initial
    # text-only announcement. This is a scripted harness, not a live model eval.
    responses = [AIMessage(content='I’ll inspect the repository and then fix the message styles.')]
    responses.extend(AIMessage(content=f'Checking repository evidence, action {i + 1}.', tool_calls=[{
        'name': 'coding_workspace', 'id': f'call-{i}', 'args': {'operation': 'review', 'task': f'Inspect actual diff {i + 1}'},
    }]) for i in range(26))
    responses.insert(1, plan_action('initial-plan', 'Fix the message UI'))
    responses.insert(3, AIMessage(content='The message UI is concentrated in MessagesPanel.tsx. I’m reading those files plus the package scripts and current diff.'))
    responses.append(AIMessage(content='', tool_calls=[{
        'name': 'finish_coding_task', 'id': 'finish', 'args': {
            'outcome': 'partial', 'summary': 'The repository was inspected. The diff contains no changes; the requested styling work is incomplete.',
            'remaining_work': 'Implement the requested message styling and run the relevant checks.',
        },
    }]))
    responses.extend([
        AIMessage(content='', tool_calls=[{'name': 'coding_workspace', 'id': 'disconnected', 'args': {'operation': 'read', 'path': 'MessagesPanel.tsx'}}]),
        AIMessage(content='', tool_calls=[{'name': 'update_coding_plan', 'id': 'blocked-plan', 'args': {'tasks': [{
            'id': 'request', 'title': 'Deliver the requested change', 'requirement': 'Fix the message UI',
            'acceptance': 'Check the requested repository behavior and review the result.', 'kind': 'change', 'verification': 'command', 'paths': ['app.py'],
            'status': 'blocked', 'blocker': 'environment', 'blocker_call_ids': ['disconnected'], 'note': 'The executor connection must be restored.',
        }]}}]),
        AIMessage(content='', tool_calls=[{'name': 'finish_coding_task', 'id': 'blocked-finish', 'args': {
            'outcome': 'blocked', 'summary': 'The connection failed; requested styling work is incomplete.',
            'remaining_work': 'Restore the workspace connection before implementing the styles.',
        }}]),
    ])
    model = _ScriptedChatModel(responses=responses)
    choices = []
    original_bind = _ScriptedChatModel.bind_tools
    def bind(self, tools, **kwargs):
        if 'tool_choice' in kwargs:
            choices.append(kwargs['tool_choice'])
            assert kwargs['tool_choice'] == 'required'
        return original_bind(self, tools, **kwargs)
    monkeypatch.setattr(_ScriptedChatModel, 'bind_tools', bind)
    monkeypatch.setattr(builder, 'get_chat_model', lambda *a, **kw: model)
    monkeypatch.setattr(llm, 'get_chat_model', lambda *a, **kw: model)
    monkeypatch.setattr(BaseLanguageModel, 'get_num_tokens', lambda self, text: len(text.split()))
    monkeypatch.setattr(chat, 'tenant_scoped_session', session_factory)
    specs = {agent.slug: AgentSpec(slug=agent.slug, name='Coding', description='test',
                                 default_model='gpt-5.6-luna', tools=['coding_workspace'], agent_type='coding')}
    settings = {agent.slug: {'agent_type': 'coding', 'selected_tools': ['coding_workspace'], 'memory_enabled': False}}
    runtime = AgentRuntime()
    seed_runtime(runtime, specs, builder.build_graph(MemorySaver(), agent_registry=specs, agent_settings=settings))
    monkeypatch.setattr(app.state, 'runtime', runtime, raising=False)
    response = await client.post(f'/api/chat/{cid}/stream', headers=auth_headers,
                                json={'content': 'Fix the message UI', 'agent': agent.slug, 'mode': 'quick'})
    assert response.status_code == 200
    assert 'event: error' not in response.text, response.text[-2000:]
    assert 'event: done' in response.text
    assert 'requested styling work is incomplete' in response.text
    assert choices == ['required'] * 33
    steps = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: {') and '"step"' in line]
    actions = [row for row in steps if row['step'] == 'coding_activity']
    assert len(actions) == 54
    assert [row['status'] for row in actions[:2]] == ['running', 'completed']
    assert actions[0]['id'] == actions[1]['id']
    saved = (await client.get(f'/api/conversations/{cid}', headers=auth_headers)).json()['messages'][-1]
    assert saved['agent_type'] == 'coding'
    activity = [row['activity'] for row in saved['tool_calls_log'] if 'activity' in row]
    assert len([row for row in activity if row['step'] == 'coding_activity']) == 27
    assert sum(row['status'] == 'completed' for row in activity if row['step'] == 'coding_activity') == 26
    assert activity[0]['step'] == 'coding_progress'
    tool_rows = [row for row in saved['tool_calls_log'] if 'tool_call_id' in row]
    assert len([row for row in tool_rows if row['tool'] == 'coding_workspace']) == 27  # no quadratic duplication of past batches


def test_real_gpt_adapter_preserves_valid_required_tool_choice():
    from app.domains.agents.tools.coding import coding_workspace, finish_coding_task, update_coding_plan
    bound = llm.get_chat_model('gpt-5.6-luna').bind_tools([coding_workspace, update_coding_plan, finish_coding_task], tool_choice='required')
    # Inspect the actual RunnableBinding that supplies kwargs to ChatLiteLLM.
    assert bound._model.kwargs['tool_choice'] == 'required'
    tools = bound._model.kwargs['tools']
    assert len(tools) == 3
    plan = next(tool['function'] for tool in tools if tool['function']['name'] == 'update_coding_plan')
    properties = plan['parameters']['properties']['tasks']['items']['properties']
    assert properties['status']['enum'] == ['pending', 'in_progress', 'completed', 'blocked']
    assert 'requirement' in properties and 'verification_call_ids' in properties


@pytest.mark.asyncio
async def test_mixed_setup_and_check_evidence_recovers_without_rebuilding(client, auth_headers, coding_env, session_factory, monkeypatch, repo_result):
    """Actual graph/SSE correction uses the existing check, not another command."""
    from unittest.mock import AsyncMock
    _, cid, connector, agent, executor = coding_env
    monkeypatch.setattr(chat, 'start_title_generation', lambda *a: None)
    monkeypatch.setattr(chat, 'ensure_conversation_title', AsyncMock(return_value='Evidence correction'))
    setup = await client.put(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers,
                             json={'agent_slug': agent.slug, 'connector_id': str(connector.id)})
    assert setup.status_code == 200
    executor.reset_mock()
    async def execute(method, path, body):
        operation = body.get('action') or body['operation']
        if operation == 'command':
            return repo_result({'stdout': 'ok', 'exit_code': 0,
                                'revision_before': 'base' if body['command'] == 'setup-project' else 'final',
                                'revision_after': 'final'})
        return {'revision': 'final', 'files': [{'path': 'app.py'}], 'diff': '+source', 'truncated': False}
    executor.side_effect = execute
    def action(call_id, name='coding_workspace', **args):
        return AIMessage(content='', tool_calls=[{'id': call_id, 'name': name, 'args': args}])
    class CorrectedEvidenceModel(_ScriptedChatModel):
        async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
            result = await super()._agenerate(messages, stop=stop, run_manager=run_manager, **kwargs)
            if result.generations[0].message.tool_calls[0]['id'] == 'corrected-finish':
                issue = next(message.content for message in messages
                             if getattr(message, 'tool_call_id', None) == 'mixed-finish')
                assert 'setup-id' in issue and 'changed the workspace' in issue
                assert 'check-id' in issue and 'Do not rerun' in issue
            return result
    model = CorrectedEvidenceModel(responses=[
        plan_action('plan', 'Implement a small change and verify it'),
        action('setup-id', operation='command', command='setup-project', task='Prepare project', reason='Create the project files'),
        action('check-id', operation='command', command='check-project', task='Check project', reason='Verify the current source'),
        action('review', operation='review'),
        action('mixed-finish', 'finish_coding_task', outcome='completed', summary='Implemented the change.',
               review_revision='final', verification_status='passed', verification_call_ids=['setup-id', 'check-id']),
        plan_action('checked-plan', 'Implement a small change and verify it', completed=True, edit='setup-id', check='check-id'),
        action('corrected-finish', 'finish_coding_task', outcome='completed', summary='Implemented and checked the change.',
               review_revision='final', verification_status='passed', verification_call_ids=['check-id']),
    ])
    monkeypatch.setattr(builder, 'get_chat_model', lambda *a, **kw: model)
    monkeypatch.setattr(llm, 'get_chat_model', lambda *a, **kw: model)
    monkeypatch.setattr(BaseLanguageModel, 'get_num_tokens', lambda self, text: len(text.split()))
    monkeypatch.setattr(chat, 'tenant_scoped_session', session_factory)
    specs = {agent.slug: AgentSpec(slug=agent.slug, name='Coding', description='test',
                                 default_model='gpt-5.6-luna', tools=['coding_workspace'], agent_type='coding')}
    config = {agent.slug: {'agent_type': 'coding', 'selected_tools': ['coding_workspace'], 'memory_enabled': False}}
    runtime = AgentRuntime()
    seed_runtime(runtime, specs, builder.build_graph(MemorySaver(), agent_registry=specs, agent_settings=config))
    monkeypatch.setattr(app.state, 'runtime', runtime, raising=False)
    response = await client.post(f'/api/chat/{cid}/stream', headers=auth_headers,
                                json={'content': 'Implement a small change and verify it', 'agent': agent.slug, 'mode': 'quick'})
    assert response.status_code == 200 and 'event: error' not in response.text
    saved = (await client.get(f'/api/conversations/{cid}', headers=auth_headers)).json()['messages'][-1]
    assert 'Selected checks succeeded' in saved['content']
    assert '`check-project`' in saved['content'] and '`setup-project`' not in saved['content']
    operations = [call.args[2].get('action') or call.args[2]['operation'] for call in executor.await_args_list]
    assert operations == ['command', 'command', 'review', 'review']


@pytest.mark.asyncio
async def test_false_finish_recovers_to_edit_check_and_fresh_verified_delivery(client, auth_headers, coding_env, session_factory, monkeypatch, repo_result):
    """Scripted model, actual graph/auth/ledger/SSE/message persistence."""
    from unittest.mock import AsyncMock
    _, cid, connector, agent, executor = coding_env
    monkeypatch.setattr(chat, 'start_title_generation', lambda *a: None)
    monkeypatch.setattr(chat, 'ensure_conversation_title', AsyncMock(return_value='Verified coding'))
    setup = await client.put(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers,
                             json={'agent_slug': agent.slug, 'connector_id': str(connector.id)})
    assert setup.status_code == 200
    changed = False
    executor.reset_mock()  # Provisioning is not a repository operation.

    async def execute(method, path, body):
        nonlocal changed
        body = {**body, 'operation': body.get('action') or body['operation']}
        if body['operation'] == 'write':
            changed = True
            return repo_result({'path': 'app.py', 'status': 'write', 'sha256': 'hash'})
        if body['operation'] == 'command':
            return repo_result({'stdout': '1 passed', 'exit_code': 0, 'revision_before': 'final', 'revision_after': 'final'})
        return {'revision': 'final' if changed else 'base', 'files': [{'path': 'app.py'}] if changed else [],
                'diff': '-old\n+new' if changed else '', 'truncated': False}

    executor.side_effect = execute
    def action(call_id, name='coding_workspace', **args):
        return AIMessage(content='', tool_calls=[{'id': call_id, 'name': name, 'args': args}])
    class ContentOnlyEvidenceModel(_ScriptedChatModel):
        async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
            result = await super()._agenerate(messages, stop=stop, run_manager=run_manager, **kwargs)
            response = result.generations[0].message
            if response.tool_calls and response.tool_calls[0]['id'] == 'finish':
                # Deliberately read ONLY content, never tool_call_id metadata.
                recorded = []
                for message in messages:
                    if getattr(message, 'type', None) != 'tool':
                        continue
                    try:
                        payload = json.loads(message.content)
                    except (TypeError, ValueError):
                        continue
                    if isinstance(payload, dict) and payload.get('verification_call_id'):
                        recorded.append(payload['verification_call_id'])
                assert recorded == ['check']
                assert 'Recorded command evidence for this user turn' in messages[0].content
                assert 'Do not repeat your initial plan' in messages[0].content
                assert 'short acceptance checklist' in messages[0].content
                assert 'Do not call a scaffold a working MVP' in messages[0].content
                assert 'use permitted research tools and cite actual sources' in messages[0].content
                response.tool_calls[0]['args']['verification_call_ids'] = recorded
            return result

    model = ContentOnlyEvidenceModel(responses=[
        plan_action('plan', 'Fix app.py'),
        action('initial-review', operation='review'),
        action('false-finish', 'finish_coding_task', outcome='completed', summary='All tests passed.', review_revision='base'),
        action('edit', operation='write', path='app.py', expected_sha256='new', content='fixed'),
        action('check', operation='command', command='pytest -q', task='Run regression', reason='Check the fix'),
        action('review', operation='review'),
        plan_action('checked-plan', 'Fix app.py', completed=True),
        action('finish', 'finish_coding_task', outcome='completed', summary='Fixed app.py.', review_revision='final',
               verification_status='passed', verification_call_ids=[]),
    ])
    monkeypatch.setattr(builder, 'get_chat_model', lambda *a, **kw: model)
    monkeypatch.setattr(llm, 'get_chat_model', lambda *a, **kw: model)
    monkeypatch.setattr(BaseLanguageModel, 'get_num_tokens', lambda self, text: len(text.split()))
    monkeypatch.setattr(chat, 'tenant_scoped_session', session_factory)
    specs = {agent.slug: AgentSpec(slug=agent.slug, name='Coding', description='test',
                                 default_model='gpt-5.6-luna', tools=['coding_workspace'], agent_type='coding')}
    settings = {agent.slug: {'agent_type': 'coding', 'selected_tools': ['coding_workspace'], 'memory_enabled': False}}
    runtime = AgentRuntime()
    seed_runtime(runtime, specs, builder.build_graph(MemorySaver(), agent_registry=specs, agent_settings=settings))
    monkeypatch.setattr(app.state, 'runtime', runtime, raising=False)
    response = await client.post(f'/api/chat/{cid}/stream', headers=auth_headers,
                                json={'content': 'Fix app.py', 'agent': agent.slug, 'mode': 'quick'})
    assert response.status_code == 200 and 'event: error' not in response.text
    saved = (await client.get(f'/api/conversations/{cid}', headers=auth_headers)).json()['messages'][-1]
    assert 'Fixed app.py.' in saved['content'] and 'Selected checks succeeded' in saved['content']
    assert '`pytest -q` — exit 0.' in saved['content']
    assert 'All tests passed.' not in saved['content']
    plans = [row['activity'] for row in saved['tool_calls_log'] if row.get('activity', {}).get('step') == 'coding_plan']
    assert len(plans) == 1 and plans[0]['tasks'][0]['status'] == 'completed'
    operations = [call.args[2].get('action') or call.args[2]['operation'] for call in executor.await_args_list]
    assert operations == ['review', 'write', 'command', 'review', 'review']  # final host recheck


@pytest.mark.asyncio
@pytest.mark.parametrize('stall', [False, True])
async def test_failed_retry_recovers_or_reports_stall_without_duplicate_progress(client, auth_headers, coding_env, session_factory, monkeypatch, stall, repo_result):
    """Scripted model, actual graph/guard/auth/SSE/persistence/completion."""
    from unittest.mock import AsyncMock
    _, cid, connector, agent, executor = coding_env
    monkeypatch.setattr(chat, 'start_title_generation', lambda *a: None)
    monkeypatch.setattr(chat, 'ensure_conversation_title', AsyncMock(return_value='Retry recovery'))
    setup = await client.put(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers,
                             json={'agent_slug': agent.slug, 'connector_id': str(connector.id)})
    assert setup.status_code == 200
    changed = False
    executor.reset_mock()
    async def execute(method, path, body):
        nonlocal changed
        body = {**body, 'operation': body.get('action') or body['operation']}
        if body['operation'] == 'command':
            return repo_result({'exit_code': 0 if changed else 1, 'stdout': '1 passed' if changed else '1 failed',
                    'revision_before': 'final' if changed else 'base', 'revision_after': 'final' if changed else 'base'})
        if body['operation'] == 'read':
            return repo_result({'sha256': 'old-hash', 'content': '1: return invalid', 'total_lines': 1})
        if body['operation'] == 'patch':
            changed = True
            return repo_result({'status': 'patch', 'sha256': 'new-hash'})
        return {'revision': 'final', 'files': [{'path': 'app.py', 'status': 'modified'}], 'diff': '-invalid\n+valid'}
    executor.side_effect = execute
    note = 'I’ll reproduce the failure with the existing test command.'
    def action(call_id, progress='', name='coding_workspace', **args):
        return AIMessage(content=progress, tool_calls=[{'id': call_id, 'name': name, 'args': args}])
    commands = [action(f'test-{index}', note, operation='command', command='pytest -q',
                       task=f'Reproduce the failure {index}', reason='Check the existing regression') for index in range(5 if stall else 3)]
    responses = [
        plan_action('plan', 'Fix app.py and verify the actual change'),
        *commands,
        action('read', 'The test failed. I’m inspecting the production validator before editing.', operation='read', path='app.py'),
        action('patch', operation='patch', path='app.py', expected_sha256='old-hash', old_text='invalid', new_text='valid'),
        action('verified-check', operation='command', command='pytest -q', task='Verify the fix', reason='Rerun after the actual patch'),
        action('review', operation='review'),
        plan_action('checked-plan', 'Fix app.py and verify the actual change', completed=True, edit='patch', check='verified-check'),
        action('finish', name='finish_coding_task', outcome='completed', summary='Fixed app.py.', review_revision='final',
               verification_status='passed', verification_call_ids=['verified-check']),
    ]
    model = _ScriptedChatModel(responses=commands if stall else responses)
    monkeypatch.setattr(builder, 'get_chat_model', lambda *a, **kw: model)
    monkeypatch.setattr(llm, 'get_chat_model', lambda *a, **kw: model)
    monkeypatch.setattr(BaseLanguageModel, 'get_num_tokens', lambda self, text: len(text.split()))
    monkeypatch.setattr(chat, 'tenant_scoped_session', session_factory)
    specs = {agent.slug: AgentSpec(slug=agent.slug, name='Coding', description='test', default_model='gpt-5.6-luna', tools=['coding_workspace'], agent_type='coding')}
    settings = {agent.slug: {'agent_type': 'coding', 'selected_tools': ['coding_workspace'], 'memory_enabled': False}}
    runtime = AgentRuntime()
    seed_runtime(runtime, specs, builder.build_graph(MemorySaver(), agent_registry=specs, agent_settings=settings))
    monkeypatch.setattr(app.state, 'runtime', runtime, raising=False)
    response = await client.post(f'/api/chat/{cid}/stream', headers=auth_headers,
                                json={'content': 'Fix app.py and verify the actual change', 'agent': agent.slug, 'mode': 'quick'})
    assert response.status_code == 200 and 'event: error' not in response.text
    saved = (await client.get(f'/api/conversations/{cid}', headers=auth_headers)).json()['messages'][-1]
    operations = [call.args[2].get('action') or call.args[2]['operation'] for call in executor.await_args_list]
    if stall:
        assert 'Incomplete' in saved['content'] and 'not verified' in saved['content']
        assert 'Selected checks succeeded' not in saved['content']
        assert operations == ['command', 'command']
        assert model._call_count == 5  # Host report stops the loop without a paid synthesis pass.
    else:
        assert 'Fixed app.py.' in saved['content'] and 'Selected checks succeeded' in saved['content']
        assert operations == ['command', 'command', 'read', 'patch', 'command', 'review', 'review']
    activity = [row['activity'] for row in saved['tool_calls_log'] if 'activity' in row]
    assert sum(row.get('detail') == note for row in activity if row['step'] == 'coding_progress') == 1
    statuses = [row['status'] for row in activity if row['step'] == 'coding_activity']
    assert statuses.count('failed') == 2 and statuses.count('blocked') == (3 if stall else 1)
    assert next(row for row in activity if row.get('status') == 'blocked')['executed'] is False


@pytest.mark.asyncio
async def test_automatic_instructions_are_received_before_command_and_injected_once(client, auth_headers, coding_env, session_factory, monkeypatch):
    """Scripted provider with real graph/context/transport/SSE persistence."""
    import hashlib
    from unittest.mock import AsyncMock
    _, cid, connector, agent, executor = coding_env
    monkeypatch.setattr(chat, 'start_title_generation', lambda *a: None)
    monkeypatch.setattr(chat, 'ensure_conversation_title', AsyncMock(return_value='Instruction recovery'))
    setup = await client.put(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers,
                             json={'agent_slug': agent.slug, 'connector_id': str(connector.id)})
    assert setup.status_code == 200
    content = 'REPOSITORY_RULE_SENTINEL: use the existing regression command.'
    file = {'path': 'AGENTS.md', 'scope': '.', 'content': content, 'sha256': hashlib.sha256(content.encode()).hexdigest()}
    digest = hashlib.sha256(json.dumps(['.', [[file['path'], file['sha256']]], []], separators=(',', ':')).encode()).hexdigest()
    rules = {'version': 1, 'scope': '.', 'files': [file], 'issues': [], 'complete': True, 'digest': digest}
    executed = []
    async def execute(method, path, body):
        if body['operation'] == 'review':
            return {'revision': 'base', 'files': [], 'diff': ''}
        assert body['operation'] == 'repository_v1' and body['action'] == 'command'
        if body['instruction_digest'] != digest:
            return {'error': 'Read the returned repository rules before retrying.', 'error_code': 'instructions_changed',
                    'executed': False, 'repository_instructions': rules}
        executed.append(body['command'])
        return {'exit_code': 0, 'stdout': '1 passed', 'revision_before': 'base', 'revision_after': 'base', 'repository_instructions': rules}
    executor.side_effect = execute
    def action(call_id, name='coding_workspace', **args):
        return AIMessage(content='', tool_calls=[{'id': call_id, 'name': name, 'args': args}])
    class InstructionModel(_ScriptedChatModel):
        async def _agenerate(self, messages, **kwargs):
            if self._call_count > 1:
                assert sum(str(message.content).count('REPOSITORY_RULE_SENTINEL') for message in messages) == 1
                assert 'Applicable repository instructions' in messages[0].content
            return await super()._agenerate(messages, **kwargs)
    model = InstructionModel(responses=[
        plan_action('plan', 'Run the existing regression test', kind='inspect'),
        action('deferred', operation='command', command='pytest -q', task='Run regression', reason='Check actual behavior'),
        action('check', operation='command', command='pytest -q', task='Run regression', reason='Check actual behavior'),
        action('review', operation='review'),
        plan_action('checked-plan', 'Run the existing regression test', kind='inspect', completed=True, edit='check'),
        action('finish', 'finish_coding_task', outcome='completed', task_kind='inspect', summary='The regression check passed.',
               review_revision='base', verification_status='passed', verification_call_ids=['check']),
    ])
    monkeypatch.setattr(builder, 'get_chat_model', lambda *a, **kw: model)
    monkeypatch.setattr(llm, 'get_chat_model', lambda *a, **kw: model)
    monkeypatch.setattr(BaseLanguageModel, 'get_num_tokens', lambda self, text: len(text.split()))
    monkeypatch.setattr(chat, 'tenant_scoped_session', session_factory)
    specs = {agent.slug: AgentSpec(slug=agent.slug, name='Coding', description='test', default_model='gpt-5.6-luna', tools=['coding_workspace'], agent_type='coding')}
    settings = {agent.slug: {'agent_type': 'coding', 'selected_tools': ['coding_workspace'], 'memory_enabled': False}}
    runtime = AgentRuntime()
    seed_runtime(runtime, specs, builder.build_graph(MemorySaver(), agent_registry=specs, agent_settings=settings))
    monkeypatch.setattr(app.state, 'runtime', runtime, raising=False)
    response = await client.post(f'/api/chat/{cid}/stream', headers=auth_headers,
                                json={'content': 'Run the existing regression test', 'agent': agent.slug, 'mode': 'quick'})
    assert response.status_code == 200 and 'event: error' not in response.text
    saved = (await client.get(f'/api/conversations/{cid}', headers=auth_headers)).json()['messages'][-1]
    assert 'Selected checks succeeded' in saved['content'] and executed == ['pytest -q']
    activity = [row['activity'] for row in saved['tool_calls_log'] if 'activity' in row]
    deferred = next(row for row in activity if row.get('id') == 'deferred')
    assert deferred['status'] == 'blocked' and deferred['executed'] is False
    assert deferred['instructions'][0]['path'] == 'AGENTS.md'
    assert 'REPOSITORY_RULE_SENTINEL' not in json.dumps(activity)


@pytest.mark.asyncio
async def test_required_features_block_shallow_finish_and_resume_from_checkpoint(client, auth_headers, coding_env, session_factory, monkeypatch, repo_result):
    """Two turns, real graph/checkpoints/SSE/DB, scripted model and executor."""
    from unittest.mock import AsyncMock
    _, cid, connector, agent, executor = coding_env
    monkeypatch.setattr(chat, 'start_title_generation', lambda *a: None)
    monkeypatch.setattr(chat, 'ensure_conversation_title', AsyncMock(return_value='Notes task coverage'))
    assert (await client.put(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers,
                            json={'agent_slug': agent.slug, 'connector_id': str(connector.id)})).status_code == 200
    paths = []
    async def execute(method, path, body):
        operation = body.get('action') or body['operation']
        if operation == 'read':
            return {'error': 'Executor is unavailable.', 'error_code': 'executor_unavailable'}
        if operation == 'create':
            paths.append(body['path'])
            return repo_result({'status': 'create', 'path': body['path']})
        if operation == 'command':
            return repo_result({'exit_code': 0, 'stdout': 'storage and search checks passed',
                                'revision_before': 'notes', 'revision_after': 'notes'})
        return {'revision': 'notes', 'files': [{'path': name} for name in paths], 'diff': '+actual files'}
    executor.side_effect = execute
    def action(ref, name='coding_workspace', **args):
        return AIMessage(content='', tool_calls=[{'id': ref, 'name': name, 'args': args}])
    tasks = [
        {'id': 'storage', 'title': 'Persistent notes', 'requirement': 'persistent storage', 'acceptance': 'Saved notes survive restart.', 'paths': ['storage.py']},
        {'id': 'search', 'title': 'Working search', 'requirement': 'working search', 'acceptance': 'Search returns matching saved notes.', 'paths': ['search.py']},
    ]
    done = [{**task, 'status': 'completed', 'evidence_call_ids': [task['id']], 'verification_call_ids': ['check']} for task in tasks]
    class CoverageModel(_ScriptedChatModel):
        async def _agenerate(self, messages, **kwargs):
            if self._call_count == 7:
                rejected = next(message.content for message in messages if getattr(message, 'tool_call_id', None) == 'premature-partial')
                assert 'Do not stop yet' in rejected and 'Persistent notes' in rejected and 'Working search' in rejected
            if self._call_count == 9:
                assert 'Required task coverage' in messages[0].content
                assert 'persistent storage' in messages[0].content and 'working search' in messages[0].content
                assert 'blocked' in messages[0].content
            return await super()._agenerate(messages, **kwargs)
    model = CoverageModel(responses=[
        action('plan', 'update_coding_plan', tasks=tasks),
        action('readme', operation='create', path='README.md', content='Scaffold'),
        action('review', operation='review'),
        action('false-finish', 'finish_coding_task', outcome='completed', summary='Implemented the notes app.', review_revision='notes'),
        action('still-missing', 'update_coding_plan', tasks=done),
        action('premature-partial', 'finish_coding_task', outcome='partial', summary='Only the scaffold is present. No browser is available.', remaining_work='Ask the user to test the UI.'),
        action('outage', operation='read', path='storage.py'),
        action('blocked-plan', 'update_coding_plan', tasks=[{**task, 'status': 'blocked', 'blocker': 'environment',
               'blocker_call_ids': ['outage'], 'note': 'Workspace executor is unavailable.'} for task in tasks]),
        action('partial', 'finish_coding_task', outcome='partial', summary='Only the scaffold is present.', remaining_work='Implement the features.'),
        action('resume-plan', 'update_coding_plan', tasks=tasks),
        action('storage', operation='create', path='storage.py', content='fixture storage implementation'),
        action('search', operation='create', path='search.py', content='fixture search implementation'),
        action('check', operation='command', command='check-notes', task='Check storage and search', reason='Verify both required behaviors'),
        action('final-review', operation='review'),
        action('done-plan', 'update_coding_plan', tasks=done),
        action('finish', 'finish_coding_task', outcome='completed', summary='Implemented and checked storage and search.', review_revision='notes',
               verification_status='passed', verification_call_ids=['check']),
    ])
    monkeypatch.setattr(builder, 'get_chat_model', lambda *a, **kw: model)
    monkeypatch.setattr(llm, 'get_chat_model', lambda *a, **kw: model)
    monkeypatch.setattr(BaseLanguageModel, 'get_num_tokens', lambda self, text: len(text.split()))
    monkeypatch.setattr(chat, 'tenant_scoped_session', session_factory)
    specs = {agent.slug: AgentSpec(slug=agent.slug, name='Coding', description='test', default_model='gpt-5.6-luna', tools=['coding_workspace'], agent_type='coding')}
    config = {agent.slug: {'agent_type': 'coding', 'selected_tools': ['coding_workspace'], 'memory_enabled': False}}
    graph = builder.build_graph(MemorySaver(), agent_registry=specs, agent_settings=config)
    runtime = AgentRuntime()
    seed_runtime(runtime, specs, graph)
    monkeypatch.setattr(app.state, 'runtime', runtime, raising=False)
    for request in ['Build notes with persistent storage and working search.', 'Continue.']:
        response = await client.post(f'/api/chat/{cid}/stream', headers=auth_headers, json={'content': request, 'agent': agent.slug, 'mode': 'quick'})
        assert response.status_code == 200 and 'event: error' not in response.text, response.text[-2000:]
        assert '"step": "coding_plan"' in response.text
        if request != 'Continue.':
            saved = (await client.get(f'/api/conversations/{cid}', headers=auth_headers)).json()['messages'][-1]
            assert 'Implemented the notes app.' not in saved['content']
            assert 'Remaining required tasks' in saved['content']
            assert 'Persistent notes (blocked)' in saved['content'] and 'Working search (blocked)' in saved['content']
    checkpoint = await graph.aget_state({'configurable': {'thread_id': str(cid)}})
    plan = checkpoint.values['_coding_plan']
    assert len(plan['requests']) == 2
    assert plan['requests'][0]['text'] == 'Build notes with persistent storage and working search.'
    saved = (await client.get(f'/api/conversations/{cid}', headers=auth_headers)).json()['messages'][-1]
    plans = [row['activity'] for row in saved['tool_calls_log'] if row.get('activity', {}).get('step') == 'coding_plan']
    assert len(plans) == 1 and [task['status'] for task in plans[0]['tasks']] == ['completed', 'completed']
    assert 'Implemented and checked storage and search.' in saved['content']
