"""Model excerpts retain retrievable output without manufacturing new evidence."""
import uuid

import pytest
from fastapi import HTTPException
from app.domains.coding import service
pytestmark = pytest.mark.asyncio


async def test_large_command_output_is_bounded_but_retrievable_without_execution(client, auth_headers, other_headers, coding_env):
    user, cid, connector, agent, executor = coding_env
    setup = await client.put(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers,
                             json={'agent_slug': agent.slug, 'connector_id': str(connector.id)})
    assert setup.status_code == 200
    output = '\n'.join(f'line {i}: actual recorded output' for i in range(1000))
    executor.return_value = {'stdout': output, 'exit_code': 0, 'revision_before': 'base', 'revision_after': 'base'}
    result = await service.operate(user.id, user.tenant_id, cid, agent.slug, {'operation': 'command', 'command': 'fixture check'})
    count = executor.await_count
    saved = await service.read_output(user.id, user.tenant_id, cid, agent.slug, uuid.UUID(result['operation_record_id']), 501, 2)
    assert saved['content'].splitlines() == output.splitlines()[500:502]
    assert saved['historical_output'] is True and 'exit_code' not in saved and 'revision_after' not in saved
    assert executor.await_count == count
    other = (await client.get('/api/auth/me', headers=other_headers)).json()
    with pytest.raises(HTTPException):
        await service.read_output(uuid.UUID(other['id']), user.tenant_id, cid, agent.slug, uuid.UUID(result['operation_record_id']), 1, 2)
    assert executor.await_count == count
