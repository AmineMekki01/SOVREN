"""Real review-route/relay failures must describe coding availability, not AI."""
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import httpx
from sqlalchemy import select

from app.core.config import settings
from app.domains.coding import local, service
from app.domains.coding.service import executor as real_executor
from app.models.coding_workspace import CodingOperation


def fake_runner(monkeypatch, handler):
    """Fake only the executor's network; the test client keeps real httpx."""
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(service, 'httpx', SimpleNamespace(
        AsyncClient=lambda **kwargs: httpx.AsyncClient(**{**kwargs, 'transport': transport}),
        HTTPError=httpx.HTTPError))
    monkeypatch.setattr(settings, 'coding_token', 'fixture-token')


@pytest.mark.asyncio
@pytest.mark.parametrize('kind,status,code', [
    ('local', 503, 'coding_desktop_unavailable'),
    ('local', 504, 'coding_desktop_timed_out'),
    ('unreachable', 503, 'coding_executor_unavailable'),
    ('crashed', 503, 'coding_executor_unavailable'),
])
async def test_review_reports_executor_cause_without_claiming_ai_outage(client, auth_headers, coding_env, personal_env, monkeypatch, session_factory, kind, status, code):
    user, cid, connector, agent, executor = coding_env
    if kind == 'local':
        project_id, _ = personal_env
        created = await client.post(f'/api/coding/projects/{project_id}/local-repositories', headers=auth_headers, json={
            'agent_slug':agent.slug, 'name':'local-review', 'branch':'main', 'commit':'c'*40,
            'grant_id':str(uuid.uuid4()),'device_id':str(uuid.uuid4()),'device_key':'fixture-device-proof-'*3,
        })
        assert created.status_code == 201, created.text
        original = local.dispatch
        monkeypatch.setattr(local,'dispatch',AsyncMock(return_value={'status':'ready','commit':'c'*40,'branch':'main'}))
        repository = {'personal_repository_id':created.json()['id']}
    else:
        repository = {'connector_id':str(connector.id)}
    setup = await client.put(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers, json={'agent_slug':agent.slug, **repository})
    assert setup.status_code == 200, setup.text
    if kind == 'local':
        monkeypatch.setattr(local,'dispatch',original)
        # Real relay queue and timeout path, with only the elapsed clock advanced.
        ticks = iter([0, 0, 11] if status == 503 else [0, 331])
        monkeypatch.setattr(local,'time',SimpleNamespace(monotonic=lambda:next(ticks)))
    else:
        # Real executor client; only the network is faked.
        def handler(_request):
            if kind == 'unreachable':
                raise httpx.ConnectError('private-upstream-detail')
            return httpx.Response(500, json={'detail':'private-upstream-detail'})
        monkeypatch.setattr(service,'executor',real_executor)
        fake_runner(monkeypatch, handler)
    response = await client.get(f'/api/coding/conversations/{cid}/review', headers=auth_headers)
    assert response.status_code == status
    assert response.json()['code'] == code
    assert response.json()['retryable'] is True
    assert 'AI service' not in response.json()['detail']
    assert 'private-upstream-detail' not in response.text
    if kind == 'local':
        assert 'desktop' in response.json()['detail'].lower()
        async with session_factory() as db:
            operation = await db.scalar(select(CodingOperation).where(CodingOperation.workspace_id==uuid.UUID(setup.json()['id']),CodingOperation.operation=='review'))
            assert operation.status=='interrupted' and not operation.claim_token_hash
            if status == 503:
                assert operation.result['executed'] is False
        executor.assert_not_awaited()


@pytest.mark.asyncio
async def test_agent_tools_keep_specific_executor_detail(monkeypatch):
    """Coded errors keep the exact internal detail that agent tools forward to the model."""
    fake_runner(monkeypatch, lambda _request: httpx.Response(500, json={'detail':'runner traceback summary'}))
    with pytest.raises(Exception) as failure:
        await real_executor('POST','/workspaces/x/operations',{})
    assert failure.value.status_code == 503 and failure.value.detail == 'runner traceback summary'


@pytest.mark.asyncio
async def test_unconfigured_executor_is_not_retryable(client, auth_headers, coding_env, monkeypatch):
    user, cid, connector, agent, executor = coding_env
    setup = await client.put(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers, json={'agent_slug':agent.slug,'connector_id':str(connector.id)})
    assert setup.status_code == 200, setup.text
    monkeypatch.setattr(service,'executor',real_executor)
    monkeypatch.setattr(settings,'coding_token','')
    response = await client.get(f'/api/coding/conversations/{cid}/review', headers=auth_headers)
    assert response.status_code == 503
    assert response.json()['code'] == 'coding_executor_unavailable'
    assert response.json()['retryable'] is False
    assert 'administrator' in response.json()['detail']
