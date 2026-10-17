"""Explicit command directories, transport compatibility and real tool binding."""
import json

import pytest

from app.core.execution_context import ExecutionContext, reset_execution_context, set_execution_context
from app.domains.coding.paths import command_cwd, execution_request


@pytest.mark.parametrize('value,expected', [
    ('.', '.'), ('', '.'), ('./frontend/', 'frontend'), ('frontend//src', 'frontend/src'),
    ('folder with spaces', 'folder with spaces'), ('frontend\\src', 'frontend/src'),
])
def test_portable_relative_command_directory(value, expected):
    assert command_cwd(value) == expected


@pytest.mark.parametrize('value', ['../other', '/tmp', 'foo/../bar', '.git', 'a/.ssh', '.aws',
                                  'C:\\other', '\\outside', 'a\x00b', 'a\nb', 'x' * 1001, None])
def test_invalid_command_directories_are_rejected(value):
    with pytest.raises(ValueError):
        command_cwd(value)


def test_legacy_command_path_is_not_silently_ignored_and_conflicts_are_rejected():
    assert command_cwd('.', 'frontend') == 'frontend'
    assert command_cwd('./frontend', 'frontend/') == 'frontend'
    with pytest.raises(ValueError, match='Conflicting'):
        command_cwd('backend', 'frontend')
    assert execution_request({'operation': 'command', 'path': 'frontend'}) == {
        'operation': 'command_in_directory', 'path': '', 'cwd': 'frontend',
    }
    assert execution_request({'operation': 'command'})['operation'] == 'command'
    assert execution_request({'operation': 'read', 'path': 'file'}) == {'operation': 'read', 'path': 'file'}


@pytest.mark.asyncio
@pytest.mark.parametrize('location', [{'cwd': 'frontend'}, {'path': 'frontend'}])
async def test_actual_coding_tool_routes_directory_and_records_logical_command(client, auth_headers, coding_env, location, repo_result):
    from app.domains.agents.tools.coding import coding_workspace
    user, cid, connector, agent, executor = coding_env
    setup = await client.put(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers,
                             json={'agent_slug': agent.slug, 'connector_id': str(connector.id)})
    assert setup.status_code == 200
    executor.reset_mock()
    executor.return_value = repo_result({'exit_code': 0, 'stdout': 'ok', 'cwd': 'frontend'}, 'frontend')
    token = set_execution_context(ExecutionContext(user_id=str(user.id), tenant_id=str(user.tenant_id),
                                                  conversation_id=str(cid), agent_slug=agent.slug))
    try:
        result = json.loads(await coding_workspace.ainvoke({
            'operation': 'command', 'command': 'npm test', 'task': 'Run frontend tests',
            'reason': 'Verify the frontend change', **location,
        }))
        assert result['exit_code'] == 0 and result['cwd'] == 'frontend'
        body = executor.call_args.args[2]
        assert body['operation'] == 'repository_v1' and body['action'] == 'command_in_directory' and body['cwd'] == 'frontend' and body['path'] == ''
        history = (await client.get(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers)).json()
        assert history['operations'][0]['operation'] == 'command'
    finally:
        reset_execution_context(token)


@pytest.mark.asyncio
async def test_tool_exposes_create_without_a_prior_hash_and_exact_patch(client, auth_headers, coding_env, repo_result):
    from app.domains.agents.tools.coding import coding_workspace
    user, cid, connector, agent, executor = coding_env
    setup = await client.put(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers,
                             json={'agent_slug': agent.slug, 'connector_id': str(connector.id)})
    assert setup.status_code == 200
    executor.reset_mock()
    executor.return_value = repo_result({'path': 'frontend/src/validator.spec.ts', 'status': 'create', 'sha256': 'hash'}, 'frontend/src')
    token = set_execution_context(ExecutionContext(user_id=str(user.id), tenant_id=str(user.tenant_id),
                                                  conversation_id=str(cid), agent_slug=agent.slug))
    try:
        result = json.loads(await coding_workspace.ainvoke({
            'operation': 'create', 'path': 'frontend/src/validator.spec.ts', 'content': 'test content',
        }))
        assert result['status'] == 'create'
        body = executor.call_args.args[2]
        assert body['operation'] == 'repository_v1' and body['action'] == 'create' and body['expected_sha256'] == ''
        executor.return_value = repo_result({'path': result['path'], 'status': 'patch', 'sha256': 'new-hash'}, 'frontend/src')
        patched = json.loads(await coding_workspace.ainvoke({
            'operation': 'patch', 'path': result['path'], 'expected_sha256': result['sha256'],
            'old_text': 'test content', 'new_text': 'updated content',
        }))
        assert patched['status'] == 'patch'
        assert executor.call_args.args[2]['old_text'] == 'test content'
        assert executor.call_args.args[2]['new_text'] == 'updated content'
        assert executor.call_args.args[2]['expected_sha256'] == result['sha256']
    finally:
        reset_execution_context(token)
