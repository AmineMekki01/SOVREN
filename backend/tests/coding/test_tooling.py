"""Tooling facts do not install packages or certify candidate compatibility."""
import json

import pytest

from app.core.execution_context import ExecutionContext, reset_execution_context, set_execution_context
from app.domains.coding.activity import coding_activity
from app.domains.coding.tooling import summarize_tooling


def manifest(path='frontend/package.json', **fields):
    return {'path': path, 'content': json.dumps(fields), 'sha256': 'read-hash'}


def inventory(*files, **fields):
    return summarize_tooling({'cwd': 'frontend', 'files': list(files), **fields})


def test_reuses_declared_test_tools_and_reports_runtime_constraints_without_running_scripts():
    result = inventory(manifest(name='app', engines={'node': '>=20'}, overrides={'example': '1.0.0'}, scripts={'test': 'vitest run', 'postinstall': 'do not run this'},
                                devDependencies={'vite': '^5.0.0', 'vitest': '^1.6.0'}), {'path': 'frontend/package-lock.json'})
    assert result['package_manager'] == {'status': 'lockfile', 'name': 'npm', 'directory': 'frontend'}
    facts = result['manifests'][0]
    assert facts['existing_test_tools'] == ['vitest']
    assert facts['engines'] == {'node': '>=20'} and facts['devDependencies']['vite'] == '^5.0.0'
    assert facts['scripts'] == ['postinstall', 'test'] and 'do not run this' not in json.dumps(result)
    assert facts['additional_constraint_fields'] == ['overrides']
    assert result['compatibility'] == result['installed_dependencies'] == 'not_checked'


@pytest.mark.parametrize('files,status,name', [
    ([], 'unknown', None),
    ([{'path': 'frontend/pnpm-lock.yaml'}], 'lockfile', 'pnpm'),
    ([{'path': 'frontend/package-lock.json'}, {'path': 'frontend/npm-shrinkwrap.json'}], 'lockfile', 'npm'),
    ([{'path': 'frontend/yarn.lock'}, {'path': 'frontend/package-lock.json'}], 'conflict', None),
])
def test_no_silent_package_manager_choice_or_conflict_resolution(files, status, name):
    result = inventory(manifest(), *files)
    assert result['package_manager']['status'] == status
    assert result['package_manager']['name'] == name


def test_declared_manager_pin_and_conflicting_lock_are_explicit():
    result = inventory(manifest(packageManager='pnpm@9.15.0'), {'path': 'frontend/pnpm-lock.yaml'})
    assert result['package_manager']['version'] == '9.15.0'
    conflict = inventory(manifest(packageManager='pnpm@9.15.0'), {'path': 'frontend/package-lock.json'})
    assert conflict['package_manager']['status'] == 'conflict' and conflict['package_manager']['name'] is None
    assert inventory(manifest(packageManager='custom-manager'))['package_manager']['status'] == 'unknown_declaration'


def test_ancestor_manager_is_not_inherited_without_verified_workspace_membership():
    result = inventory(manifest(scripts={'test': 'node --test'}),
                       manifest(path='package.json', packageManager='pnpm@9.15.0', workspaces=['packages/*']),
                       {'path': 'pnpm-lock.yaml'})
    assert result['package_manager']['status'] == 'unknown'
    assert result['manifests'][1]['workspace_patterns'] == ['packages/*']
    assert len(result['metadata_files']) == 1


@pytest.mark.parametrize('files,fields', [
    ([{'path': 'frontend/package.json', 'content': '{broken'}], {}),
    ([manifest(devDependencies=['not a map'])], {}),
    ([manifest()], {'issues': [{'path': 'package.json', 'code': 'metadata_unavailable'}]}),
    ([manifest()], {'truncated': True}),
    ([manifest(devDependencies={f'package-{i}': '1.0.0' for i in range(201)})], {}),
])
def test_incomplete_metadata_does_not_choose_a_manager(files, fields):
    result = inventory(*files, {'path': 'frontend/package-lock.json'}, **fields)
    assert result['incomplete'] and result['package_manager']['status'] == 'incomplete'
    assert result['package_manager']['name'] is None


def test_python_test_tools_and_lock_manager_are_declared_facts():
    result = inventory({'path': 'pyproject.toml', 'sha256': 'python-hash', 'content': '''
[project]
requires-python = ">=3.12"
dependencies = ["httpx>=0.27"]
[dependency-groups]
dev = ["pytest>=8", "pytest-asyncio>=0.23"]
[tool.pytest.ini_options]
testpaths = ["tests"]
'''}, {'path': 'uv.lock'}, {'path': '.python-version', 'content': '3.12\n', 'sha256': 'runtime-hash'})
    facts = result['manifests'][0]
    assert facts['existing_test_tools'] == ['pytest'] and facts['pytest_configured']
    assert facts['requires_python'] == '>=3.12'
    assert result['python_manager_candidates'] == ['uv']
    assert result['runtime_files'][0]['value'] == '3.12'
    assert result['compatibility'] == 'not_checked'


def test_unknown_protocol_and_executor_errors_do_not_appear_as_empty_successful_inventory():
    assert summarize_tooling({})['error_code'] == 'tooling_unavailable'
    assert summarize_tooling(None)['error_code'] == 'tooling_unavailable'
    assert summarize_tooling({'error': 'Access denied'}) == {'error': 'Access denied'}
    assert inventory('invalid entry')['incomplete']
    assert inventory(*({'path': f'marker-{i}'} for i in range(257)))['incomplete']


def test_large_inventory_fails_with_a_bounded_actionable_result_instead_of_flooding_context():
    dependencies = {f'dependency-{i}': '^1.0.0' for i in range(200)}
    result = inventory(*(manifest(path=f'level-{i}/package.json', devDependencies=dependencies) for i in range(16)))
    assert result['error_code'] == 'tooling_limit' and result['compatibility'] == 'not_checked'
    assert len(json.dumps(result)) < 500


def test_python_metadata_errors_and_poetry_runtime_constraints_are_explicit():
    malformed = inventory({'path': 'pyproject.toml', 'content': '[project]\ndependencies = "not a list"'})
    assert malformed['incomplete'] and malformed['package_manager']['name'] is None
    poetry = inventory({'path': 'pyproject.toml', 'content': '[tool.poetry.dependencies]\npython = "^3.12"\n[tool.poetry.group.dev.dependencies]\npytest = "^8.0"'})
    assert poetry['manifests'][0]['requires_python'] == '^3.12'
    assert poetry['manifests'][0]['existing_test_tools'] == ['pytest']


@pytest.mark.asyncio
async def test_real_tool_binding_requests_authorized_cwd_and_returns_facts_only(client, auth_headers, coding_env, repo_result):
    from app.domains.agents.tools.coding import coding_workspace
    user, cid, connector, agent, executor = coding_env
    setup = await client.put(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers,
                             json={'agent_slug': agent.slug, 'connector_id': str(connector.id)})
    assert setup.status_code == 200
    executor.reset_mock()
    executor.return_value = repo_result({'cwd': 'frontend', 'files': [manifest(scripts={'test': 'vitest run'}, devDependencies={'vitest': '^1.6.0'}, arbitrary_secret='not part of inventory')]}, 'frontend')
    token = set_execution_context(ExecutionContext(user_id=str(user.id), tenant_id=str(user.tenant_id),
                                                  conversation_id=str(cid), agent_slug=agent.slug))
    try:
        result = json.loads(await coding_workspace.ainvoke({'operation': 'tooling', 'cwd': 'frontend'}))
        body = executor.call_args.args[2]
        assert body['operation'] == 'repository_v1' and body['action'] == 'tooling' and body['cwd'] == 'frontend' and body['command'] == ''
        assert result['manifests'][0]['existing_test_tools'] == ['vitest']
        assert 'arbitrary_secret' not in json.dumps(result)
        activity = coding_activity('inventory', {'operation': 'tooling', 'cwd': 'frontend'}, json.dumps(result))
        assert activity['cwd'] == 'frontend' and 'not_checked' in activity['output']
    finally:
        reset_execution_context(token)
