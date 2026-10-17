"""Repository authority, edit delivery and review publication boundaries."""
import uuid
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from app.domains.coding import service
from app.domains.coding.git_provider import GitProvider, normalize_git_config
from app.models import AgentSettings, Connector, Secret
from app.models.coding_workspace import CodingOperation

pytestmark = pytest.mark.asyncio




async def start(client, auth_headers, coding_env):
    _, cid, connector, agent, _ = coding_env
    return await client.put(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers, json={'agent_slug': agent.slug, 'connector_id': str(connector.id)})


async def test_workspace_owned_idempotent_and_reopenable(client, auth_headers, other_headers, coding_env):
    _, cid, _, _, execute = coding_env
    first = await start(client, auth_headers, coding_env)
    assert first.status_code == 200, first.text
    assert first.json()['base_commit'] == 'a' * 40
    assert first.json()['working_branch'].startswith('sovren/')
    second = await start(client, auth_headers, coding_env)
    assert second.json()['id'] == first.json()['id']
    assert execute.await_count == 1
    assert (await client.get(f'/api/coding/conversations/{cid}/workspace', headers=other_headers)).status_code == 404
    reopened = await client.get(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers)
    assert reopened.status_code == 200
    assert reopened.json()['operations'] == []


async def test_repository_assignment_revocation_blocks_existing_workspace(client, auth_headers, coding_env, session_factory):
    _, cid, _, agent, execute = coding_env
    assert (await start(client, auth_headers, coding_env)).status_code == 200
    async with session_factory() as db:
        row = await db.get(AgentSettings, agent.id)
        row.connected_connectors = []
        await db.commit()
    response = await client.get(f'/api/coding/conversations/{cid}/review', headers=auth_headers)
    assert response.status_code == 403
    assert execute.await_count == 1


async def test_repository_lists_filter_agents_and_disabled_connections(client, auth_headers, coding_env, session_factory):
    _, _, connector, _, _ = coding_env
    response = await client.get('/api/coding/repositories', headers=auth_headers)
    assert len(response.json()) == 1
    assert 'token' not in str(response.json())
    async with session_factory() as db:
        row = await db.get(Connector, connector.id)
        row.config = {**row.config, 'enabled': False}
        await db.commit()
    assert (await client.get('/api/coding/repositories', headers=auth_headers)).json() == []


async def test_operations_persist_actual_exit_status(client, auth_headers, coding_env, session_factory):
    user, cid, _, agent, execute = coding_env
    await start(client, auth_headers, coding_env)
    execute.return_value = {'stdout': '1 failed', 'exit_code': 1}
    result = await service.operate(user.id, user.tenant_id, cid, agent.slug, {'operation': 'command', 'command': 'pytest -q'})
    assert result['exit_code'] == 1
    async with session_factory() as db:
        op = await db.scalar(select(CodingOperation))
        assert op.status == 'failed'
        assert op.result['exit_code'] == 1
    response = await client.get(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers)
    assert response.json()['operations'][0]['detail'] == 'pytest -q'


async def test_publication_requires_confirmation_and_exact_review_revision(client, auth_headers, coding_env, monkeypatch):
    _, cid, _, _, execute = coding_env
    await start(client, auth_headers, coding_env)
    publish = AsyncMock(return_value='https://gitlab.com/qa/repo/-/merge_requests/1')
    monkeypatch.setattr(GitProvider, 'publish', publish)
    monkeypatch.setattr('app.domains.connectors.services.credentials.get_connector_credentials', lambda _: {})
    endpoint = f'/api/coding/conversations/{cid}/review-requests'
    response = await client.post(endpoint, headers=auth_headers, json={'revision': 'old', 'title': 'Fix'})
    assert response.status_code == 422
    publish.assert_not_awaited()
    execute.return_value = {'revision': 'new', 'files': [{'path': 'main.py', 'status': 'modified'}]}
    response = await client.post(endpoint, headers=auth_headers, json={'revision': 'old', 'title': 'Fix', 'confirm': True})
    assert response.status_code == 409
    publish.assert_not_awaited()
    response = await client.post(endpoint, headers=auth_headers, json={'revision': 'new', 'title': 'Fix', 'confirm': True})
    assert response.status_code == 200, response.text
    publish.assert_awaited_once()


@pytest.mark.parametrize('config', [
    {'provider': 'github', 'base_url': 'http://github.com', 'repository': 'qa/repo'},
    {'provider': 'github', 'base_url': 'https://attacker.example', 'repository': 'qa/repo'},
    {'provider': 'gitlab', 'repository': '../repo'},
    {'provider': 'gitlab', 'repository': 'qa/repo', 'token': 'leak'},
    {'provider': 'gitlab', 'repository': 'qa/repo', 'default_branch': '--upload-pack=evil'},
])
async def test_invalid_git_scopes_are_rejected(config):
    with pytest.raises(ValueError):
        normalize_git_config(config)


async def test_git_provider_reconciles_existing_gitlab_request(monkeypatch):
    from types import SimpleNamespace
    provider = GitProvider({'provider': 'gitlab', 'repository': 'qa/repo'}, {})
    workspace = SimpleNamespace(id=uuid.uuid4(), working_branch='sovren/abc', base_commit='a' * 40, base_branch='main')
    provider.request = AsyncMock(return_value=[{'web_url': 'https://gitlab.com/qa/repo/-/merge_requests/1', 'description': f'Sovren workspace {workspace.id}; revision reviewed'}])
    result = await provider.publish(workspace, {'revision': 'reviewed', 'files': []}, 'Fix', 'Description')
    assert result.endswith('/1')
    assert provider.request.await_count == 1


async def test_project_repository_connections_are_owned_and_do_not_grant_access(client, auth_headers, other_headers, coding_env):
    _, _, connector, agent, _ = coding_env
    project = (await client.post('/api/projects', headers=auth_headers, json={'name': 'Portal', 'instructions': '', 'context': '', 'memory_enabled': True})).json()
    endpoint = f'/api/coding/projects/{project["id"]}/repositories'
    payload = {'agent_slug': agent.slug, 'connector_id': str(connector.id)}
    assert (await client.get(endpoint, headers=auth_headers)).json() == []
    assert (await client.put(endpoint, headers=other_headers, json=payload)).status_code == 404
    assert (await client.put(endpoint, headers=auth_headers, json=payload)).status_code == 200
    assert (await client.put(endpoint, headers=auth_headers, json=payload)).status_code == 200
    rows = (await client.get(endpoint, headers=auth_headers)).json()
    assert len(rows) == 1 and rows[0]['repository'] == 'qa/repo'


async def test_coding_tool_dispatch_uses_routed_agent_identity(client, auth_headers, coding_env, repo_result):
    from app.core.execution_context import ExecutionContext, set_execution_context, reset_execution_context
    from app.domains.agents.graph.builder import make_tools_node
    from langchain_core.messages import AIMessage
    user, cid, _, agent, execute = coding_env
    await start(client, auth_headers, coding_env)
    execute.return_value = repo_result({'files': ['calc.py']})
    # Entry actor is the general router; dispatch must bind the actual
    # permitted coding agent rather than impersonate a model-supplied slug.
    context = ExecutionContext(tenant_id=str(user.tenant_id), user_id=str(user.id), conversation_id=str(cid), agent_slug='chat')
    token = set_execution_context(context)
    try:
        node = make_tools_node({agent.slug: {'tools': ['coding_workspace'], 'selected_tools': ['coding_workspace']}})
        result = await node({'user_id': str(user.id), 'conversation_id': str(cid), 'current_agent': agent.slug, 'messages': [AIMessage(content='', tool_calls=[{'name': 'coding_workspace', 'args': {'operation': 'list'}, 'id': 'coding-call'}])]})
        assert 'calc.py' in result['messages'][0].content
        assert context.agent_slug == 'chat'
    finally:
        reset_execution_context(token)




def personal_payload(agent):
    return {'agent_slug': agent.slug, 'provider': 'github', 'repository': 'my-team/private-app', 'default_branch': 'main', 'token': 'test-owner-private-token'}


async def test_regular_user_connects_personal_repo_without_admin_connector(client, auth_headers, other_headers, coding_env, personal_env, session_factory):
    from app.domains.connectors.services.credentials import decrypt_credentials
    from app.models.coding_workspace import PersonalCodingRepository
    user, _, _, agent, _ = coding_env
    assert user.role == 'user'
    project_id, resolve = personal_env
    payload = personal_payload(agent)
    response = await client.post(f'/api/coding/projects/{project_id}/personal-repositories', headers=auth_headers, json=payload)
    assert response.status_code == 201, response.text
    assert response.json()['connection_type'] == 'personal'
    assert payload['token'] not in response.text
    resolve.assert_awaited_once_with('main')
    repository_id = uuid.UUID(response.json()['id'])
    async with session_factory() as db:
        row = await db.get(PersonalCodingRepository, repository_id)
        assert row.user_id == user.id and row.tenant_id == user.tenant_id
        assert payload['token'] not in row.credentials_encrypted
        assert decrypt_credentials(row.credentials_encrypted) == {'token': payload['token']}
        # The only connector/secret remain the organization fixtures.
        assert len(list(await db.scalars(select(Connector)))) == 1
        assert len(list(await db.scalars(select(Secret)))) == 1
    own = (await client.get('/api/coding/repositories', headers=auth_headers)).json()
    assert any(row['id'] == str(repository_id) for row in own)
    others = (await client.get('/api/coding/repositories', headers=other_headers)).json()
    assert not any(row['id'] == str(repository_id) for row in others)
    linked = (await client.get(f'/api/coding/projects/{project_id}/repositories', headers=auth_headers)).json()
    assert len(linked) == 1 and linked[0]['id'] == str(repository_id)


async def test_personal_connection_cannot_be_reused_or_revoked_by_another_user(client, auth_headers, other_headers, coding_env, personal_env):
    _, _, _, agent, execute = coding_env
    project_id, _ = personal_env
    created = await client.post(f'/api/coding/projects/{project_id}/personal-repositories', headers=auth_headers, json=personal_payload(agent))
    repository_id = created.json()['id']
    other_project = (await client.post('/api/projects', headers=other_headers, json={'name': 'Other project'})).json()['id']
    binding = {'agent_slug': agent.slug, 'personal_repository_id': repository_id}
    assert (await client.put(f'/api/coding/projects/{other_project}/repositories', headers=other_headers, json=binding)).status_code == 404
    other_conversation = (await client.post('/api/conversations', headers=other_headers, json={})).json()['id']
    assert (await client.put(f'/api/coding/conversations/{other_conversation}/workspace', headers=other_headers, json=binding)).status_code == 404
    assert (await client.delete(f'/api/coding/personal-repositories/{repository_id}', headers=other_headers)).status_code == 404
    execute.assert_not_awaited()


async def test_personal_repo_workspace_publication_and_revocation(client, auth_headers, coding_env, personal_env, monkeypatch, session_factory):
    from app.domains.connectors.services.credentials import decrypt_credentials
    from app.models.coding_workspace import PersonalCodingRepository
    _, cid, _, agent, execute = coding_env
    project_id, _ = personal_env
    payload = personal_payload(agent)
    created = await client.post(f'/api/coding/projects/{project_id}/personal-repositories', headers=auth_headers, json=payload)
    repository_id = created.json()['id']
    body = {'agent_slug': agent.slug, 'personal_repository_id': repository_id}
    response = await client.put(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers, json=body)
    assert response.status_code == 200, response.text
    assert response.json()['repository'] == payload['repository']
    assert payload['token'] not in str(execute.call_args_list)
    execute.return_value = {'revision': 'reviewed', 'files': [{'path': 'main.py', 'status': 'modified'}]}
    async def publish(provider, *_):
        assert provider.headers['Authorization'] == 'Bearer ' + payload['token']
        return 'https://github.com/my-team/private-app/pull/1'
    monkeypatch.setattr(GitProvider, 'publish', publish)
    response = await client.post(f'/api/coding/conversations/{cid}/review-requests', headers=auth_headers, json={'revision': 'reviewed', 'title': 'Fix', 'confirm': True})
    assert response.status_code == 200, response.text
    assert (await client.delete(f'/api/coding/personal-repositories/{repository_id}', headers=auth_headers)).status_code == 200
    execute.reset_mock()
    assert (await client.get(f'/api/coding/conversations/{cid}/review', headers=auth_headers)).status_code == 404
    assert (await client.get(f'/api/coding/projects/{project_id}/repositories', headers=auth_headers)).json() == []
    execute.assert_not_awaited()
    async with session_factory() as db:
        row = await db.get(PersonalCodingRepository, uuid.UUID(repository_id))
        assert not row.enabled and decrypt_credentials(row.credentials_encrypted) == {}


async def test_personal_repo_requires_project_ownership_and_enabled_agent(client, auth_headers, other_headers, coding_env, personal_env, session_factory):
    _, _, _, agent, _ = coding_env
    project_id, resolve = personal_env
    endpoint = f'/api/coding/projects/{project_id}/personal-repositories'
    assert (await client.post(endpoint, headers=other_headers, json=personal_payload(agent))).status_code == 404
    async with session_factory() as db:
        row = await db.get(AgentSettings, agent.id)
        row.is_published = False
        await db.commit()
    assert (await client.post(endpoint, headers=auth_headers, json=personal_payload(agent))).status_code == 403
    assert (await client.get('/api/coding/agents', headers=auth_headers)).json() == []
    resolve.assert_not_awaited()


async def test_invalid_personal_repository_is_not_saved_and_tokens_are_not_returned(client, auth_headers, coding_env, personal_env, session_factory):
    from app.models.coding_workspace import PersonalCodingRepository
    _, _, _, agent, _ = coding_env
    project_id, resolve = personal_env
    payload = personal_payload(agent)
    resolve.side_effect = ValueError(payload['token'])
    response = await client.post(f'/api/coding/projects/{project_id}/personal-repositories', headers=auth_headers, json=payload)
    assert response.status_code == 422 and payload['token'] not in response.text
    async with session_factory() as db:
        assert not list(await db.scalars(select(PersonalCodingRepository)))


async def test_workspace_rejects_ambiguous_repository_identifiers(client, auth_headers, coding_env):
    _, cid, connector, agent, execute = coding_env
    response = await client.put(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers, json={
        'agent_slug': agent.slug, 'connector_id': str(connector.id), 'personal_repository_id': str(uuid.uuid4()),
    })
    assert response.status_code == 422
    execute.assert_not_awaited()


async def test_failed_setup_can_be_explicitly_retried_in_same_chat(client, auth_headers, coding_env):
    _, cid, _, _, execute = coding_env
    from fastapi import HTTPException
    execute.side_effect = HTTPException(503, 'temporary executor failure')
    assert (await start(client, auth_headers, coding_env)).status_code == 503
    failed = await client.get(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers)
    assert failed.status_code == 200 and failed.json()['status'] == 'failed'
    execute.side_effect = None
    retry = await start(client, auth_headers, coding_env)
    assert retry.status_code == 200 and retry.json()['status'] == 'ready'
    assert retry.json()['id'] != failed.json()['id']
