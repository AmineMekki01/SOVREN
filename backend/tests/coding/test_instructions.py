"""Host instruction acknowledgements, bounded context and guarded transport."""
import hashlib
import json
import uuid
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.core.execution_context import ExecutionContext, reset_execution_context, set_execution_context
from app.domains.coding.instructions import (instruction_history, instruction_model_history,
                                             instruction_scope, known_instructions, valid_instructions)
from app.domains.coding.paths import execution_request
from app.domains.coding.activity import coding_activity


def bundle(scope='frontend', content='Use the existing test runner.'):
    files = [{'path': 'AGENTS.md', 'scope': '.', 'content': content, 'sha256': hashlib.sha256(content.encode()).hexdigest()}]
    digest = hashlib.sha256(json.dumps([scope, [[file['path'], file['sha256']] for file in files], []], separators=(',', ':')).encode()).hexdigest()
    return {'version': 1, 'scope': scope, 'files': files, 'digest': digest, 'complete': True, 'issues': []}


def message(value, dispatched=True):
    return ToolMessage(content=json.dumps({'repository_instructions': value}), tool_call_id='source',
                       additional_kwargs={'coding_dispatched': dispatched})


@pytest.mark.parametrize('args,expected', [
    ({'operation': 'create', 'path': 'frontend/src/new/deep/test.ts'}, 'frontend/src/new/deep'),
    ({'operation': 'read', 'path': 'AGENTS.md'}, '.'),
    ({'operation': 'list', 'path': './frontend/src/'}, 'frontend/src'),
    ({'operation': 'command', 'path': 'frontend'}, 'frontend'),
    ({'operation': 'tooling', 'cwd': 'frontend'}, 'frontend'),
])
def test_scope_is_derived_by_host_not_model_acknowledgement(args, expected):
    assert instruction_scope(args) == expected


def test_only_latest_host_dispatched_current_turn_instructions_are_acknowledged():
    first, second = bundle(), bundle('backend')
    history = [HumanMessage(content='Fix'), message(first), message(second)]
    assert instruction_history(history) == {'backend': second['digest']}
    assert instruction_history(history + [HumanMessage(content='New request')]) == {}
    assert instruction_history([AIMessage(content=json.dumps(first)), message(first, dispatched=False)]) == {}
    incomplete = {**second, 'complete': False}
    assert instruction_history(history + [message(incomplete)]) == {}


def test_instruction_context_is_not_duplicated_or_removed_from_persisted_evidence():
    original = message(bundle(content='PRIVATE_REPOSITORY_RULE_BODY'))
    rendered = instruction_model_history([original])
    assert 'PRIVATE_REPOSITORY_RULE_BODY' not in rendered[0].content
    assert 'AGENTS.md' in rendered[0].content
    assert 'PRIVATE_REPOSITORY_RULE_BODY' in original.content
    from app.domains.coding.instructions import latest_instructions
    assert latest_instructions([original])['files'][0]['content'] == 'PRIVATE_REPOSITORY_RULE_BODY'


def test_source_order_scope_protocol_and_instruction_bounds_are_validated():
    value = bundle()
    assert valid_instructions(value, 'frontend')
    assert not valid_instructions(value, 'backend')
    assert not valid_instructions({**value, 'version': 0}, 'frontend')
    assert not valid_instructions({**value, 'digest': 'forged'}, 'frontend')
    assert not valid_instructions(bundle(content='x' * 16001), 'frontend')
    assert not valid_instructions({**value, 'files': [{**value['files'][0], 'path': 'backend/AGENTS.md'}]}, 'frontend')
    transport = execution_request({'operation': 'command', 'cwd': 'frontend', 'command': 'npm test', 'instruction_digest': value['digest']})
    assert transport['operation'] == 'repository_v1' and transport['action'] == 'command_in_directory'
    assert transport['instruction_digest'] == value['digest'] and transport['cwd'] == 'frontend'


@pytest.mark.asyncio
async def test_real_tool_preserves_scoped_discovery_and_host_only_acknowledgement(monkeypatch):
    from app.domains.agents.tools import coding
    value = bundle()
    operation = AsyncMock(return_value={'files': ['frontend/a.ts'], 'next_cursor': 'next-page', 'repository_instructions': value})
    monkeypatch.setattr(coding, 'operate', operation)
    token = set_execution_context(ExecutionContext(user_id=str(uuid.uuid4()), tenant_id=str(uuid.uuid4()), conversation_id=str(uuid.uuid4()), agent_slug='coder'))
    known = known_instructions.set({'frontend': value['digest']})
    try:
        result = json.loads(await coding.coding_workspace.ainvoke({'operation': 'list', 'path': 'frontend', 'glob': '**/*.ts', 'page_size': 12, 'cursor': 'prior-page'}))
        body = operation.call_args.args[-1]
        assert body['glob'] == '**/*.ts' and body['page_size'] == 12 and body['cursor'] == 'prior-page'
        assert body['instruction_digest'] == value['digest'] and result['next_cursor'] == 'next-page'
        assert 'instruction_digest' not in coding.coding_workspace.tool_call_schema.model_fields
        operation.return_value = {'files': ['legacy result without instruction evidence']}
        assert json.loads(await coding.coding_workspace.ainvoke({'operation': 'list'}))['error_code'] == 'instructions_unavailable'
    finally:
        known_instructions.reset(known)
        reset_execution_context(token)


def test_activity_exposes_sources_and_glob_without_instruction_body():
    payload = coding_activity('call', {'operation': 'list', 'path': 'frontend', 'glob': '*.ts'},
                              json.dumps({'files': ['frontend/a.ts'], 'repository_instructions': bundle(content='PRIVATE_RULE')}))
    assert payload['glob'] == '*.ts' and payload['instructions'][0]['path'] == 'AGENTS.md'
    assert payload['instructions_complete'] is True and 'PRIVATE_RULE' not in json.dumps(payload)


@pytest.mark.asyncio
async def test_invalid_discovery_scope_survives_tool_dispatch_without_false_instruction_warnings(monkeypatch):
    from app.domains.agents.graph import builder
    from app.domains.agents.tools import coding
    error = {'error': 'Use a directory path and filename glob.', 'error_code': 'invalid_scope',
             'executed': False, 'suggested_arguments': {'path': '.', 'glob': 'app.py'}}
    monkeypatch.setattr(coding, 'operate', AsyncMock(return_value=error))
    monkeypatch.setitem(builder.TOOL_REGISTRY, 'coding_workspace', coding.coding_workspace)
    events = []
    async def emit(name, payload):
        events.append((name, payload))
    monkeypatch.setattr(builder, 'adispatch_custom_event', emit)
    token = set_execution_context(ExecutionContext(user_id=str(uuid.uuid4()), tenant_id=str(uuid.uuid4()),
                                                   conversation_id=str(uuid.uuid4()), agent_slug='coder'))
    try:
        node = builder.make_tools_node(agent_settings={'coder': {'selected_tools': ['coding_workspace']}})
        result = await node({'current_agent': 'coder', 'messages': [AIMessage(content='', tool_calls=[{
            'id': 'search', 'name': 'coding_workspace', 'args': {'operation': 'search', 'path': 'app.py', 'query': 'function'},
        }])]})
        value = json.loads(result['messages'][0].content)
        assert value == {**error, 'evidence_call_id': 'search'}
        assert result['messages'][0].additional_kwargs['coding_dispatched'] is False
        activity = [payload for name, payload in events if name == 'coding_activity'][-1]
        assert activity['status'] == 'blocked' and activity['executed'] is False
        assert 'instructions_complete' not in activity
    finally:
        reset_execution_context(token)


@pytest.mark.asyncio
async def test_parallel_batch_cannot_acknowledge_instructions_before_next_model_round(monkeypatch):
    from app.domains.agents.graph import builder
    value, observed = bundle(), []
    async def invoke(args):
        observed.append(dict(known_instructions.get() or {}))
        if args['operation'] == 'read':
            return json.dumps({'content': 'source', 'repository_instructions': value})
        return json.dumps({'error': 'Read the rules first', 'error_code': 'instructions_changed', 'executed': False, 'repository_instructions': value})
    tool = AsyncMock()
    tool.ainvoke.side_effect = invoke
    monkeypatch.setitem(builder.TOOL_REGISTRY, 'coding_workspace', tool)
    monkeypatch.setattr(builder, 'adispatch_custom_event', AsyncMock())
    calls = [{'name': 'coding_workspace', 'id': name, 'args': args} for name, args in [
        ('read', {'operation': 'read', 'path': 'frontend/a.ts'}),
        ('edit', {'operation': 'create', 'path': 'frontend/b.ts'}),
    ]]
    state = {'current_agent': 'coder', 'messages': [HumanMessage(content='Fix'), AIMessage(content='', tool_calls=calls)]}
    token = set_execution_context(ExecutionContext())
    try:
        node = builder.make_tools_node(agent_settings={'coder': {'selected_tools': ['coding_workspace']}})
        result = await node(state)
        assert observed == [{}, {}]
        assert instruction_history(state['messages'] + result['messages']) == {'frontend': value['digest']}
    finally:
        reset_execution_context(token)
