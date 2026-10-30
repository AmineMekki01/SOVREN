"""Workspace handoff retains files/baseline and fences old conversations."""
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.domains.coding import service
from app.models import CodingOperation, CodingWorkspace

pytestmark = pytest.mark.asyncio


async def _setup(client, headers, env):
    _, cid, connector, agent, executor = env
    result = await client.put(f'/api/coding/conversations/{cid}/workspace', headers=headers,
                             json={'agent_slug': agent.slug, 'connector_id': str(connector.id)})
    assert result.status_code == 200, result.text
    executor.return_value = {'jobs': []}
    return result.json()


async def test_handoff_preserves_workspace_and_fences_old_conversation(client, auth_headers, other_headers, coding_env, session_factory):
    user, cid, _, agent, executor = coding_env
    workspace = await _setup(client, auth_headers, coding_env)
    endpoint = f'/api/coding/conversations/{cid}/workspace/handoff'
    body = {'expected_workspace_id': workspace['id'], 'expected_generation': 1}
    assert (await client.post(endpoint, headers=other_headers, json=body)).status_code == 404
    response = await client.post(endpoint, headers=auth_headers, json=body)
    assert response.status_code == 200, response.text
    target = uuid.UUID(response.json()['conversation_id'])
    assert response.json()['workspace_id'] == workspace['id'] and response.json()['ownership_generation'] == 2
    async with session_factory() as db:
        row = await db.get(CodingWorkspace, uuid.UUID(workspace['id']))
        assert row.base_commit == workspace['base_commit'] and row.working_branch == workspace['working_branch']
        assert row.conversation_id == target and row.status == 'ready'
        assert (await db.scalar(select(CodingOperation).where(CodingOperation.operation == 'handoff'))).result['executed'] is False
    calls = executor.await_count
    with pytest.raises(HTTPException):
        await service.operate(user.id, user.tenant_id, cid, agent.slug, {'operation': 'write', 'path': 'file', 'content': 'stale'})
    assert executor.await_count == calls
    assert (await client.get(f'/api/coding/conversations/{target}/workspace', headers=auth_headers)).status_code == 200


async def test_pending_operations_and_managed_jobs_prevent_handoff(client, auth_headers, coding_env, session_factory):
    _, cid, _, _, executor = coding_env
    workspace = await _setup(client, auth_headers, coding_env)
    body = {'expected_workspace_id': workspace['id'], 'expected_generation': 1}
    endpoint = f'/api/coding/conversations/{cid}/workspace/handoff'
    async with session_factory() as db:
        pending = CodingOperation(workspace_id=uuid.UUID(workspace['id']), operation='command', status='running', detail='test')
        db.add(pending)
        await db.commit()
    assert (await client.post(endpoint, headers=auth_headers, json=body)).status_code == 409
    async with session_factory() as db:
        row = await db.get(CodingOperation, pending.id)
        row.status = 'completed'
        await db.commit()
    executor.return_value = {'jobs': [{'state': 'running'}]}
    assert (await client.post(endpoint, headers=auth_headers, json=body)).status_code == 409
    async with session_factory() as db:
        row = await db.get(CodingWorkspace, uuid.UUID(workspace['id']))
        assert row.status == 'ready' and row.ownership_generation == 1
    assert (await client.post(endpoint, headers=auth_headers, json={**body, 'expected_generation': 2})).status_code == 409


async def test_handoff_reconciles_a_stale_running_operation(client, auth_headers, coding_env, session_factory):
    from datetime import UTC, datetime, timedelta

    _, cid, _, _, executor = coding_env
    workspace = await _setup(client, auth_headers, coding_env)
    async with session_factory() as db:
        stale = CodingOperation(
            workspace_id=uuid.UUID(workspace['id']), operation='command', status='running',
            detail='abandoned relay command', created_at=datetime.now(UTC) - timedelta(hours=2),
            claim_token_hash='old-claim', result={},
        )
        db.add(stale)
        await db.commit()
    body = {'expected_workspace_id': workspace['id'], 'expected_generation': 1}
    response = await client.post(f'/api/coding/conversations/{cid}/workspace/handoff',
                                 headers=auth_headers, json=body)
    assert response.status_code == 200, response.text
    async with session_factory() as db:
        row = await db.get(CodingOperation, stale.id)
        assert row.status == 'interrupted'
        assert row.result['stale_reconciled'] is True
        assert row.result['execution_unknown'] is True
