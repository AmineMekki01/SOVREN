"""Coding fixtures shared by provider and local relay tests."""
import uuid
import hashlib
import json
from unittest.mock import AsyncMock

import pytest

from app.domains.coding import service
from app.domains.coding.git_provider import GitProvider
from app.models import AgentSettings, Connector, Conversation, Secret, User


@pytest.fixture
def repo_result():
    """Mock executor response using the current instruction protocol."""
    def result(data, scope='.'):
        digest = hashlib.sha256(json.dumps([scope, [], []], separators=(',', ':')).encode()).hexdigest()
        return {**data, 'repository_instructions': {'version': 1, 'scope': scope, 'digest': digest,
                                                  'files': [], 'issues': [], 'complete': True}}
    return result


@pytest.fixture
async def coding_env(session_factory, auth_headers, client, monkeypatch):
    response = await client.post('/api/conversations', headers=auth_headers, json={})
    conversation_id = uuid.UUID(response.json()['id'])
    async with session_factory() as db:
        conversation = await db.get(Conversation, conversation_id)
        user = await db.get(User, conversation.user_id)
        secret = Secret(slug='git-secret', name='Git', secret_type='git', credentials_encrypted='encrypted')
        db.add(secret)
        await db.flush()
        connector = Connector(slug='git-repo', name='Repository', connector_type='git', secret_id=secret.id, config={'provider': 'gitlab', 'base_url': 'https://gitlab.com', 'repository': 'qa/repo', 'default_branch': 'main'})
        agent = AgentSettings(slug='coding-qa', name='Coding', agent_type='coding', is_published=True, visibility='all', tools=['coding_workspace'], connected_connectors=['git-repo'])
        db.add_all([connector, agent])
        await db.commit()
    monkeypatch.setattr(service, 'get_connector_credentials', lambda _: {})
    monkeypatch.setattr(GitProvider, 'snapshot', AsyncMock(return_value=('a' * 40, b'archive')))
    execute = AsyncMock(return_value={'status': 'ready'})
    monkeypatch.setattr(service, 'executor', execute)
    return user, conversation_id, connector, agent, execute



@pytest.fixture
async def personal_env(client, auth_headers, coding_env, monkeypatch):
    from cryptography.fernet import Fernet
    from app.core.config import settings
    monkeypatch.setattr(settings, 'fernet_key', Fernet.generate_key().decode())
    resolve = AsyncMock(return_value='b' * 40)
    monkeypatch.setattr(GitProvider, 'resolve_commit', resolve)
    response = await client.post('/api/projects', headers=auth_headers, json={'name': 'Personal coding'})
    assert response.status_code == 201, response.text
    return response.json()['id'], resolve
