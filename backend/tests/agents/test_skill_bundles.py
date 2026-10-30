"""Bundle imports, immutable revisions, assignment pins and lazy resources."""
import io
import zipfile

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import select

from app.domains.agents.graph.builder import make_tools_node
from app.domains.agents.runtime.loader import _load_agent_skills
from app.models import AgentSettings, AgentSkill, Skill

pytestmark = pytest.mark.asyncio
BUNDLE = {'files': {'SKILL.md': '---\nname: repo-checks\ndescription: Check repository behavior\n---\nRead references/checks.md and verify the actual code.',
                    'references/checks.md': 'LAZY_RESOURCE_SENTINEL: use the project test runner.'}, 'source': 'reviewed fixture'}


async def test_bundle_preview_does_not_install_and_import_requires_admin(client, admin_headers, auth_headers, session_factory):
    assert (await client.post('/api/admin/skill-bundles', headers=auth_headers, json=BUNDLE)).status_code == 403
    preview = await client.post('/api/admin/skill-bundles/preview', headers=admin_headers, json=BUNDLE)
    assert preview.status_code == 200 and len(preview.json()['digest']) == 64
    async with session_factory() as db:
        assert await db.scalar(select(Skill)) is None
    created = await client.post('/api/admin/skill-bundles', headers=admin_headers, json=BUNDLE)
    assert created.status_code == 201, created.text
    assert created.json()['revision'] == 1
    assert (await client.post('/api/admin/skill-bundles', headers=admin_headers, json=BUNDLE)).status_code == 409


async def test_duplicate_legacy_skill_names_keep_agent_scope_and_do_not_block_runtime(session_factory, caplog):
    async with session_factory() as db:
        db.add(AgentSettings(slug='dup-agent', name='Duplicate skill agent'))
        await db.flush()
        shared = Skill(name='same-name', description='Shared copy', content='shared body', scope='shared')
        scoped = Skill(name='same-name', description='Agent copy', content='agent body', scope='agent',
                       agent_slug='dup-agent')
        db.add_all([shared, scoped])
        await db.flush()
        db.add(AgentSkill(agent_slug='dup-agent', skill_id=shared.id))
        await db.commit()
        skills = (await _load_agent_skills(db, only_slug='dup-agent'))['dup-agent']
    assert [skill['content'] for skill in skills] == ['agent body']
    assert 'duplicate skill name' in caplog.text


@pytest.mark.parametrize('files', [
    {'SKILL.md': BUNDLE['files']['SKILL.md'], '../escape.txt': 'no'},
    {'SKILL.md': BUNDLE['files']['SKILL.md'], '/absolute': 'no'},
    {'SKILL.md': BUNDLE['files']['SKILL.md'], 'a\\b': 'no'},
    {'SKILL.md': BUNDLE['files']['SKILL.md'], 'a/../b': 'no'},
    {'SKILL.md': BUNDLE['files']['SKILL.md'], '.git/config': 'no'},
    {'SKILL.md': '---\nname: "Bad Name"\ndescription: test\n---\nbody'},
    {'SKILL.md': '---\nname: &alias malicious\ndescription: *alias\n---\nbody'},
    {'SKILL.md': BUNDLE['files']['SKILL.md'], 'huge.txt': 'x' * 64001},
])
async def test_bundle_rejects_unsafe_or_oversized_files(client, admin_headers, files):
    result = await client.post('/api/admin/skill-bundles/preview', headers=admin_headers, json={'files': files})
    assert result.status_code == 422


async def test_zip_preview_stays_in_memory_and_rejects_duplicate_paths(client, admin_headers):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for path, content in BUNDLE['files'].items():
            archive.writestr(path, content)
    result = await client.post('/api/admin/skill-bundles/archive-preview', headers=admin_headers,
                              files={'file': ('skill.zip', buffer.getvalue(), 'application/zip')})
    assert result.status_code == 200 and result.json()['resources'] == {'references/checks.md': BUNDLE['files']['references/checks.md']}
    duplicate = io.BytesIO()
    with zipfile.ZipFile(duplicate, 'w') as archive:
        archive.writestr('SKILL.md', BUNDLE['files']['SKILL.md'])
        with pytest.warns(UserWarning, match='Duplicate name'):
            archive.writestr('SKILL.md', BUNDLE['files']['SKILL.md'])
    rejected = await client.post('/api/admin/skill-bundles/archive-preview', headers=admin_headers,
                                files={'file': ('duplicate.zip', duplicate.getvalue(), 'application/zip')})
    assert rejected.status_code == 422


async def test_pinned_bundle_revision_survives_publish_and_rollback_with_lazy_resource_reads(client, admin_headers, session_factory):
    created = (await client.post('/api/admin/skill-bundles', headers=admin_headers, json=BUNDLE)).json()
    skill_id = created['id']
    async with session_factory() as db:
        db.add(AgentSettings(slug='bundle-agent', name='Bundle agent'))
        await db.commit()
    response = await client.post('/api/admin/agents/bundle-agent/skills/assign', headers=admin_headers, json={'skill_id': skill_id, 'revision': 1})
    assert response.status_code == 200, response.text
    updated = {**BUNDLE, 'files': {**BUNDLE['files'], 'references/checks.md': 'NEW_RESOURCE'}, 'expected_revision': 1}
    response = await client.post(f'/api/admin/skills/{skill_id}/bundle', headers=admin_headers, json=updated)
    assert response.status_code == 200 and response.json()['revision'] == 2
    assert (await client.post(f'/api/admin/skills/{skill_id}/bundle', headers=admin_headers, json=updated)).status_code == 409
    async with session_factory() as db:
        skills = (await _load_agent_skills(db))['bundle-agent']
        assert skills[0]['revision'] == 1 and skills[0]['resources']['references/checks.md'].startswith('LAZY_')
    node = make_tools_node(agent_settings={'bundle-agent': {'skills': skills}})
    async def read(resource=''):
        result = await node({'current_agent': 'bundle-agent', 'messages': [AIMessage(content='', tool_calls=[{
            'id': 'read', 'name': 'read_skill', 'args': {'skill_name': 'repo-checks', 'resource_path': resource},
        }])]})
        return result['messages'][0].content
    assert 'references/checks.md' in await read() and 'LAZY_RESOURCE_SENTINEL' not in await read()
    assert 'LAZY_RESOURCE_SENTINEL' in await read('references/checks.md')
    assert 'Resource not found' in await read('../secret')
    response = await client.post(f'/api/admin/skills/{skill_id}/rollback', headers=admin_headers, json={'revision': 1})
    assert response.status_code == 200 and response.json()['revision'] == 3
    history = (await client.get(f'/api/admin/skills/{skill_id}/revisions', headers=admin_headers)).json()
    assert [row['revision'] for row in history] == [1, 2, 3]
    assert history[1]['resources']['references/checks.md'] == 'NEW_RESOURCE'
    assert history[2]['digest'] == history[0]['digest']
    assert (await client.put(f'/api/admin/agents/bundle-agent/skills/{skill_id}/revision', headers=admin_headers, json={'revision': 2})).status_code == 200
    async with session_factory() as db:
        assert (await _load_agent_skills(db))['bundle-agent'][0]['resources']['references/checks.md'] == 'NEW_RESOURCE'
    assert (await client.put(f'/api/admin/skills/{skill_id}', headers=admin_headers, json={'is_enabled': False})).status_code == 200
    async with session_factory() as db:
        assert 'bundle-agent' not in await _load_agent_skills(db)


async def test_published_agent_revision_change_stays_draft(client, admin_headers, session_factory):
    created = (await client.post('/api/admin/skill-bundles', headers=admin_headers, json=BUNDLE)).json()
    import uuid
    async with session_factory() as db:
        db.add(AgentSettings(slug='published-bundle', name='Bundle', is_published=True))
        await db.flush()
        db.add(AgentSkill(agent_slug='published-bundle', skill_id=uuid.UUID(created['id']), revision=1))
        await db.commit()
    updated = {**BUNDLE, 'files': {**BUNDLE['files'], 'references/checks.md': 'NEW'}, 'expected_revision': 1}
    assert (await client.post(f"/api/admin/skills/{created['id']}/bundle", headers=admin_headers, json=updated)).status_code == 200
    assert (await client.put(f"/api/admin/agents/published-bundle/skills/{created['id']}/revision", headers=admin_headers, json={'revision': 2})).status_code == 200
    async with session_factory() as db:
        assert (await _load_agent_skills(db))['published-bundle'][0]['revision'] == 1
        assert (await _load_agent_skills(db, 'published-bundle', [created['id']]))['published-bundle'][0]['revision'] == 2
