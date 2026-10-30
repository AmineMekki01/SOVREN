"""Desktop relay authorization, one-time claims and safe local publication behavior."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.domains.coding import local, service
from app.models.coding_workspace import CodingOperation, PersonalCodingRepository

pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize('git_status,branch', [('none', ''), ('unborn', 'main')])
async def test_plain_or_unborn_folder_connects_and_initializes_without_a_fabricated_commit(client, auth_headers, other_headers, coding_env, personal_env, monkeypatch, git_status, branch):
    from app.core.execution_context import ExecutionContext, reset_execution_context, set_execution_context
    from app.domains.agents.specialties.coding import coding_context
    user, cid, _, agent, executor = coding_env
    project_id, _ = personal_env
    payload = {'agent_slug': agent.slug, 'name': 'plain-project', 'git_status': git_status, 'branch': branch, 'commit': '',
               'grant_id': str(uuid.uuid4()), 'device_id': str(uuid.uuid4()), 'device_key': 'plain-folder-proof-' * 3}
    endpoint = f'/api/coding/projects/{project_id}/local-repositories'
    assert (await client.post(endpoint, headers=other_headers, json=payload)).status_code == 404
    created = await client.post(endpoint, headers=auth_headers, json=payload)
    assert created.status_code == 201, created.text
    assert created.json()['git_status'] == git_status
    native = AsyncMock(return_value={'status': 'ready', 'git_status': git_status, 'branch': branch, 'commit': ''})
    monkeypatch.setattr(local, 'dispatch', native)
    setup = await client.put(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers,
                             json={'agent_slug': agent.slug, 'personal_repository_id': created.json()['id']})
    assert setup.status_code == 200, setup.text
    assert setup.json()['status'] == 'ready' and setup.json()['base_commit'] == ''
    assert setup.json()['git_status'] == git_status
    assert native.call_args.args[-1] == {'operation': 'initialize'}
    token = set_execution_context(ExecutionContext(user_id=str(user.id), tenant_id=str(user.tenant_id), conversation_id=str(cid), agent_slug=agent.slug))
    try:
        context = await coding_context({'user_id': str(user.id), 'conversation_id': str(cid), 'messages': []}, agent.slug)
        assert f'"git_status": "{git_status}"' in context
        assert 'Do not initialize Git merely because a folder was connected' in context
        assert 'No initial commit, Git identity, remote or push is implied' in context
    finally:
        reset_execution_context(token)
    executor.assert_not_awaited()


@pytest.mark.parametrize('metadata', [
    {'git_status': 'none', 'branch': 'main', 'commit': ''},
    {'git_status': 'unborn', 'branch': '', 'commit': ''},
    {'git_status': 'ready', 'branch': 'main', 'commit': ''},
    {'git_status': 'none', 'branch': '', 'commit': 'a' * 40},
])
async def test_local_folder_git_metadata_cannot_invent_a_commit_or_branch(client, auth_headers, coding_env, personal_env, metadata):
    _, _, _, agent, _ = coding_env
    project_id, _ = personal_env
    payload = {'agent_slug': agent.slug, 'name': 'project', 'grant_id': str(uuid.uuid4()),
               'device_id': str(uuid.uuid4()), 'device_key': 'plain-folder-proof-' * 3, **metadata}
    assert (await client.post(f'/api/coding/projects/{project_id}/local-repositories', headers=auth_headers, json=payload)).status_code == 422


async def test_current_git_status_refreshes_from_native_results_without_rewriting_the_starting_revision(client, auth_headers, local_env, coding_env, session_factory):
    from app.models.coding_workspace import CodingWorkspace
    _, cid, _, _, _ = coding_env
    async with session_factory() as db:
        workspace = await db.scalar(select(CodingWorkspace).where(CodingWorkspace.conversation_id == cid))
        db.add(CodingOperation(tenant_id=workspace.tenant_id, workspace_id=workspace.id, operation='command', status='completed',
                               result={'git_status': 'unborn', 'branch': 'new-branch', 'commit': '', 'exit_code': 0}))
        await db.commit()
    response = await client.get(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers)
    assert response.status_code == 200, response.text
    value = response.json()
    assert value['git_status'] == 'unborn' and value['git_branch'] == 'new-branch' and value['git_commit'] == ''
    assert value['base_commit'] == 'c' * 40


@pytest.mark.parametrize('result', [
    {'git_metadata_error': 'Git status could not be refreshed.'},
    {'git_status': 'ready', 'branch': 'main', 'commit': ''},
])
async def test_latest_unreadable_or_invalid_git_state_does_not_reuse_old_metadata(client, auth_headers, local_env, coding_env, session_factory, result):
    from app.models.coding_workspace import CodingWorkspace
    _, cid, _, _, _ = coding_env
    async with session_factory() as db:
        workspace = await db.scalar(select(CodingWorkspace).where(CodingWorkspace.conversation_id == cid))
        for offset, value in enumerate([
            {'git_status': 'ready', 'branch': 'old-branch', 'commit': 'd' * 40},
            result, {'stdout': 'An unrelated legacy result without Git metadata.'},
        ]):
            db.add(CodingOperation(tenant_id=workspace.tenant_id, workspace_id=workspace.id,
                                   operation='review', status='completed', result=value,
                                   created_at=datetime.now(timezone.utc) + timedelta(seconds=offset)))
        await db.commit()
    response = await client.get(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers)
    assert response.status_code == 200, response.text
    value = response.json()
    assert value['git_status'] == 'unknown'
    assert value['git_branch'] == value['git_commit'] == ''
    assert value['git_metadata_error']
    assert value['base_commit'] == 'c' * 40


async def test_relay_deadline_reports_unknown_execution_not_a_command_runtime_timeout(local_env, coding_env, session_factory, monkeypatch):
    from app.models.coding_workspace import CodingWorkspace
    _, cid, _, _, _ = coding_env
    ticks = iter([0, 331])
    monkeypatch.setattr(local, 'time', SimpleNamespace(monotonic=lambda: next(ticks)))
    async with session_factory() as db:
        workspace = await db.scalar(select(CodingWorkspace).where(CodingWorkspace.conversation_id == cid))
        with pytest.raises(HTTPException) as failure:
            await local.dispatch(db, workspace, {'operation': 'command', 'command': 'npm install'})
        assert failure.value.status_code == 504
        assert 'execution outcome is unknown' in failure.value.detail
        assert 'not a command runtime timeout' in failure.value.detail
        operation = await db.scalar(select(CodingOperation).where(CodingOperation.workspace_id == workspace.id))
        assert operation.status == 'interrupted'
        assert operation.result['execution_unknown'] is True
        assert operation.result.get('exit_code') is None
        assert operation.claim_token_hash is None


@pytest.mark.parametrize('kind', ['initialize', 'command'])
async def test_unclaimed_request_preserves_desktop_unavailable_reason(local_env, coding_env, session_factory, monkeypatch, kind):
    from app.models.coding_workspace import CodingWorkspace
    _, cid, _, _, _ = coding_env
    ticks = iter([0, 1, 11])
    monkeypatch.setattr(local, 'time', SimpleNamespace(monotonic=lambda: next(ticks)))
    async with session_factory() as db:
        workspace = await db.scalar(select(CodingWorkspace).where(CodingWorkspace.conversation_id == cid))
        with pytest.raises(HTTPException) as failure:
            await local.dispatch(db, workspace, {'operation': kind, 'command': 'unused fixture'})
        assert failure.value.status_code == 503
        operation = await db.scalar(select(CodingOperation).where(CodingOperation.workspace_id == workspace.id))
        assert operation.result['error'] == failure.value.detail
        assert 'busy, offline or disconnected' in operation.result['error']
        assert operation.result['execution_unknown'] is False
        assert operation.result['executed'] is False
        assert operation.status == 'interrupted'
        assert operation.claim_token_hash is None


@pytest.fixture
async def local_env(client, auth_headers, coding_env, personal_env, monkeypatch):
    _, cid, _, agent, _ = coding_env
    project_id, resolve = personal_env
    proof = {'device_id': str(uuid.uuid4()), 'device_key': 'test-device-secret-' * 3}
    body = {
        'agent_slug': agent.slug, 'name': 'local-app', 'branch': 'main', 'commit': 'c' * 40,
        'grant_id': str(uuid.uuid4()), **proof,
    }
    created = await client.post(f'/api/coding/projects/{project_id}/local-repositories', headers=auth_headers, json=body)
    assert created.status_code == 201, created.text
    resolve.assert_not_awaited()
    row = created.json()
    assert row['connection_type'] == 'local'
    assert proof['device_key'] not in created.text and body['grant_id'] not in created.text
    # Workspace setup handshake is exercised separately from live relay dispatch.
    original = local.dispatch
    monkeypatch.setattr(local, 'dispatch', AsyncMock(return_value={'status': 'ready', 'commit': 'c' * 40, 'branch': 'main'}))
    response = await client.put(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers,
                                json={'agent_slug': agent.slug, 'personal_repository_id': row['id']})
    assert response.status_code == 200, response.text
    assert response.json()['execution_kind'] == 'local'
    monkeypatch.setattr(local, 'dispatch', original)
    return row, proof, body


async def queued(session_factory, coding_env, operation='read'):
    from app.models.coding_workspace import CodingWorkspace
    user, cid, _, _, _ = coding_env
    async with session_factory() as db:
        workspace = await db.scalar(select(CodingWorkspace).where(CodingWorkspace.conversation_id == cid))
        row = CodingOperation(tenant_id=user.tenant_id, workspace_id=workspace.id,
                              operation=operation, request={'operation': operation, 'path': 'main.py'}, status='pending')
        db.add(row)
        await db.commit()
        return row.id


async def test_local_claim_is_owner_device_bound_and_not_replayable(client, auth_headers, other_headers, local_env, coding_env, session_factory):
    _, proof, body = local_env
    operation_id = await queued(session_factory, coding_env)
    pending = '/api/coding/local/pending?device_id=' + proof['device_id']
    assert (await client.get(pending, headers=other_headers)).json() == []
    assert (await client.get(pending, headers=auth_headers)).json() == [{'id': str(operation_id)}]
    endpoint = f'/api/coding/local/operations/{operation_id}/claim'
    assert (await client.post(endpoint, headers=other_headers, json=proof)).status_code == 404
    assert (await client.post(endpoint, headers=auth_headers, json={**proof, 'device_key': 'wrong'})).status_code == 403
    claim = await client.post(endpoint, headers=auth_headers, json=proof)
    assert claim.status_code == 200, claim.text
    assert claim.json()['grant_id'] == body['grant_id']
    assert claim.json()['request'] == {'operation': 'read', 'path': 'main.py'}
    assert (await client.post(endpoint, headers=auth_headers, json=proof)).status_code == 409
    finish = f'/api/coding/local/operations/{operation_id}/complete'
    payload = {**proof, 'claim_token': claim.json()['claim_token'], 'result': {'content': 'actual file', 'sha256': 'hash'}}
    assert (await client.post(finish, headers=other_headers, json=payload)).status_code == 404
    assert (await client.post(finish, headers=auth_headers, json={**payload, 'claim_token': 'wrong'})).status_code == 403
    assert (await client.post(finish, headers=auth_headers, json=payload)).status_code == 200
    assert (await client.post(finish, headers=auth_headers, json=payload)).status_code == 200


@pytest.mark.parametrize('body', [{'operation': 'read', 'path': 'main.py'},
                                 {'operation': 'command', 'command': 'npm test', 'cwd': 'frontend'}])
async def test_live_relay_delivers_tool_result_without_cloud_executor(client, auth_headers, local_env, coding_env, body):
    user, cid, _, agent, executor = coding_env
    _, proof, _ = local_env
    task = asyncio.create_task(service.operate(user.id, user.tenant_id, cid, agent.slug, body))
    try:
        for _ in range(40):
            pending = (await client.get('/api/coding/local/pending?device_id=' + proof['device_id'], headers=auth_headers)).json()
            if pending:
                break
            await asyncio.sleep(0.025)
        assert pending
        operation_id = pending[0]['id']
        claim = (await client.post(f'/api/coding/local/operations/{operation_id}/claim', headers=auth_headers, json=proof)).json()
        if body['operation'] == 'command':
            assert claim['request']['operation'] == 'command_in_directory' and claim['request']['cwd'] == 'frontend'
        result = {'content': '1: print(42)', 'sha256': 'read-hash'}
        response = await client.post(f'/api/coding/local/operations/{operation_id}/complete', headers=auth_headers,
                                     json={**proof, 'claim_token': claim['claim_token'], 'result': result})
        assert response.status_code == 200, response.text
        assert await asyncio.wait_for(task, timeout=3) == result
        executor.assert_not_awaited()
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


async def test_stopped_operations_reject_late_completion(client, auth_headers, local_env, coding_env, session_factory):
    _, proof, _ = local_env
    operation_id = await queued(session_factory, coding_env)
    claim = (await client.post(f'/api/coding/local/operations/{operation_id}/claim', headers=auth_headers, json=proof)).json()
    async with session_factory() as db:
        operation = await db.get(CodingOperation, operation_id)
        operation.status = 'interrupted'
        await db.commit()
    response = await client.post(f'/api/coding/local/operations/{operation_id}/complete', headers=auth_headers,
                                json={**proof, 'claim_token': claim['claim_token'], 'result': {'exit_code': 0}})
    assert response.status_code == 409


async def test_revocation_blocks_claim_and_local_sessions_cannot_publish_remotely(client, auth_headers, local_env, coding_env, session_factory):
    repository, proof, _ = local_env
    _, cid, _, _, executor = coding_env
    response = await client.post(f'/api/coding/conversations/{cid}/review-requests', headers=auth_headers,
                                json={'revision': 'r', 'title': 'Publish', 'confirm': True})
    assert response.status_code == 409
    operation_id = await queued(session_factory, coding_env)
    async with session_factory() as db:
        row = await db.get(PersonalCodingRepository, uuid.UUID(repository['id']))
        row.enabled = False
        await db.commit()
    assert (await client.post(f'/api/coding/local/operations/{operation_id}/claim', headers=auth_headers, json=proof)).status_code == 404
    executor.assert_not_awaited()


async def test_stale_desktop_requests_are_not_executed_after_reconnection(client, auth_headers, local_env, coding_env, session_factory):
    _, proof, _ = local_env
    operation_id = await queued(session_factory, coding_env)
    async with session_factory() as db:
        operation = await db.get(CodingOperation, operation_id)
        operation.created_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        await db.commit()
    assert (await client.get('/api/coding/local/pending?device_id=' + proof['device_id'], headers=auth_headers)).json() == []
    assert (await client.post(f'/api/coding/local/operations/{operation_id}/claim', headers=auth_headers, json=proof)).status_code == 409


async def test_local_setup_is_inspectable_while_desktop_initializes(client, auth_headers, coding_env, personal_env):
    _, cid, _, agent, executor = coding_env
    project_id, _ = personal_env
    proof = {'device_id': str(uuid.uuid4()), 'device_key': 'initialize-device-key-' * 3}
    created = await client.post(f'/api/coding/projects/{project_id}/local-repositories', headers=auth_headers, json={
        'agent_slug': agent.slug, 'name': 'local-init', 'branch': 'main', 'commit': 'c' * 40,
        'grant_id': str(uuid.uuid4()), **proof,
    })
    assert created.status_code == 201
    endpoint = f'/api/coding/conversations/{cid}/workspace'
    setup = asyncio.create_task(client.put(endpoint, headers=auth_headers, json={
        'agent_slug': agent.slug, 'personal_repository_id': created.json()['id'],
    }))
    try:
        for _ in range(40):
            pending = (await client.get('/api/coding/local/pending?device_id=' + proof['device_id'], headers=auth_headers)).json()
            if pending:
                break
            await asyncio.sleep(0.025)
        assert pending
        preparing = await client.get(endpoint, headers=auth_headers)
        assert preparing.status_code == 200, preparing.text
        assert preparing.json()['status'] == 'provisioning'
        # Read-only metadata must not accidentally authorize tool operations.
        assert (await client.get(f'/api/coding/conversations/{cid}/review', headers=auth_headers)).status_code == 409
        op = pending[0]['id']
        claim = (await client.post(f'/api/coding/local/operations/{op}/claim', headers=auth_headers, json=proof)).json()
        finish = await client.post(f'/api/coding/local/operations/{op}/complete', headers=auth_headers, json={
            **proof, 'claim_token': claim['claim_token'], 'result': {'status': 'ready', 'commit': 'c' * 40, 'branch': 'main'},
        })
        assert finish.status_code == 200, finish.text
        response = await asyncio.wait_for(setup, timeout=3)
        assert response.status_code == 200, response.text
        assert (await client.get(endpoint, headers=auth_headers)).json()['status'] == 'ready'
        executor.assert_not_awaited()
    finally:
        if not setup.done():
            setup.cancel()
            await asyncio.gather(setup, return_exceptions=True)


async def test_deleted_or_closed_sessions_release_only_the_owner_device_leases(client, auth_headers, other_headers, local_env, coding_env):
    _, cid, _, _, _ = coding_env
    _, proof, _ = local_env
    workspace = (await client.get(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers)).json()
    body = {**proof, 'workspace_ids': [workspace['id']]}
    endpoint = '/api/coding/local/sessions/reconcile'
    assert (await client.post(endpoint, headers=auth_headers, json=body)).json()['active_workspace_ids'] == [workspace['id']]
    assert (await client.post(endpoint, headers=other_headers, json=body)).json()['active_workspace_ids'] == []
    assert (await client.post(endpoint, headers=auth_headers, json={**body, 'device_key': 'wrong'})).status_code == 403
    assert (await client.delete(f'/api/conversations/{cid}', headers=auth_headers)).status_code == 204
    assert (await client.post(endpoint, headers=auth_headers, json=body)).json()['active_workspace_ids'] == []
