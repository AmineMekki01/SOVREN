"""Version pinning, tenant tool bindings, draft activation and policy hooks."""
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from langchain_core.messages import AIMessage
from sqlalchemy import select

from app.core.security import create_access_token
from app.domains.agents.graph.builder import make_tools_node
from app.domains.agents.runtime.loader import load_graph_config_data, compile_graph_config
from app.domains.agents.services.extensions import effective_extensions
from app.models import AgentSettings, User, UserRole

pytestmark = pytest.mark.asyncio
MANIFEST = {'slug': 'workspace-checks', 'version': '1.0.0', 'name': 'Workspace checks', 'description': 'Repository tools with audited activity.',
            'handlers': ['create_jira_ticket'], 'deny_handlers': ['send_email'], 'audit_tools': True}


@pytest.fixture
async def extension_staff(create_test_user, session_factory):
    actor = await create_test_user('extension-staff@example.test', 'fixture-password', UserRole.ADMIN)
    async with session_factory() as db:
        user = await db.get(User, actor.id)
        user.is_platform_staff = True
        await db.commit()
    return {'Authorization': 'Bearer ' + create_access_token(actor.id, actor.role, actor.tenant_id)}


async def test_staff_only_immutable_versions_and_tenant_binding(client, admin_headers, auth_headers, extension_staff, session_factory):
    assert (await client.post('/api/platform/extensions', headers=admin_headers, json=MANIFEST)).status_code == 403
    created = await client.post('/api/platform/extensions', headers=extension_staff, json=MANIFEST)
    assert created.status_code == 201, created.text
    row = created.json()
    assert (await client.post('/api/platform/extensions', headers=extension_staff, json=MANIFEST)).status_code == 409
    assert (await client.post('/api/platform/extensions', headers=extension_staff, json={**MANIFEST, 'version': 'latest'})).status_code == 422
    assert (await client.post('/api/platform/extensions', headers=extension_staff, json={**MANIFEST, 'version': '2.0.0', 'handlers': ['run-arbitrary-code']})).status_code == 422
    await client.get('/api/admin/tool-definitions', headers=admin_headers)
    async with session_factory() as db:
        db.add(AgentSettings(slug='extension-agent', name='Extensions', tools=['send_email'], is_published=True))
        await db.commit()
    install = {'slug': row['slug'], 'version': row['version'], 'digest': row['digest'], 'tool_slugs': ['create_jira_ticket']}
    endpoint = '/api/admin/agents/extension-agent/extensions'
    assert (await client.put(endpoint, headers=auth_headers, json=install)).status_code == 403
    assert (await client.put(endpoint, headers=admin_headers, json={**install, 'tool_slugs': ['send_email']})).status_code == 422
    result = await client.put(endpoint, headers=admin_headers, json=install)
    assert result.status_code == 200 and result.json()['draft'] is True
    async with session_factory() as db:
        agent = await db.scalar(select(AgentSettings).where(AgentSettings.slug == 'extension-agent'))
        assert agent.extensions == [] and agent.draft_config['extensions'][0]['version'] == '1.0.0'
        live = await load_graph_config_data(db)
        assert 'create_jira_ticket' not in compile_graph_config(live)[1]['extension-agent']['selected_tools']
        draft = await load_graph_config_data(db, 'extension-agent')
        cfg = compile_graph_config(draft)[1]['extension-agent']
        assert 'create_jira_ticket' in cfg['selected_tools'] and 'send_email' not in cfg['selected_tools']
    assert (await client.put('/api/platform/extensions/workspace-checks/1.0.0', headers=extension_staff, json={'enabled': False})).status_code == 200
    async with session_factory() as db:
        draft = await load_graph_config_data(db, 'extension-agent')
        with pytest.raises(HTTPException, match='revoked'):
            compile_graph_config(draft)


async def test_denied_tool_cannot_be_invoked_even_if_older_schema_exposes_it(monkeypatch):
    from app.domains.agents.tools.registry import TOOL_REGISTRY
    send = AsyncMock()
    monkeypatch.setitem(TOOL_REGISTRY, 'send_email', type('Tool', (), {'ainvoke': send})())
    node = make_tools_node(agent_settings={'fixture': {'selected_tools': ['send_email'], 'extension_policy': {'deny_handlers': ['send_email']}}})
    result = await node({'current_agent': 'fixture', 'messages': [AIMessage(content='', tool_calls=[{
        'id': 'denied', 'name': 'send_email', 'args': {'to': 'external@example.test'},
    }])]})
    assert 'not available' in result['messages'][0].content
    send.assert_not_awaited()


async def test_extension_binding_does_not_follow_replaced_handler():
    bindings = [{'slug': 'fixture', 'version': '1.0.0', 'digest': 'a', 'tools': {'tool': 'web_search'}}]
    catalogue = {'fixture@1.0.0': {'enabled': True, 'digest': 'a', 'manifest': {'handlers': ['web_search']}}}
    with pytest.raises(HTTPException, match='binding changed'):
        effective_extensions(bindings, catalogue, {'tool': {'handler_key': 'send_email'}}, [])
