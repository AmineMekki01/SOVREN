"""Desktop relay authorization, one-time claims and safe local publication behavior."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from app.domains.coding import local, service
from app.models.coding_workspace import CodingOperation, PersonalCodingRepository

pytestmark = pytest.mark.asyncio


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
