"""Recorded call evidence is owned, bounded, redacted and read without execution."""
import json
import uuid

import pytest
from sqlalchemy import select

from app.domains.coding.evidence import retained_evidence
from app.models import Message
from app.models.coding_workspace import CodingRuntimeSession


def test_retained_read_pages_decoded_text_and_redacts_before_paging():
    content = 'first\n' + 'hello ' * 7000 + '\npassword=privatevalue\nlast'
    call = {'id': 'read', 'arguments': {'path': 'App.js', 'start_line': 1, 'line_count': 900, 'injected_url': 'private'}}
    first = retained_evidence(call, json.dumps({'content': content}), 'read', max_chars=1000)
    second = retained_evidence(call, json.dumps({'content': content}), 'read', start_char=1000, max_chars=100000)
    assert first['output'] + second['output'] == content.replace('privatevalue', '[redacted]')
    assert first['next_offset'] == 1000 and second['next_offset'] is None
    assert first['redacted'] is True and first['input'] == {'path': 'App.js', 'start_line': 1, 'line_count': 900}


def test_original_executor_truncation_remains_visible_after_all_retained_pages_load():
    result = retained_evidence({}, json.dumps({'diff': 'recorded patch prefix', 'truncated': True, 'files':[{'path':'App.js','status':'M','binary':False,'private':'omit'}]}), 'review')
    assert result['next_offset'] is None and result['output_limited'] is True
    assert result['output'] == 'recorded patch prefix'
    assert result['files'] == [{'path':'App.js','status':'M','binary':False}]


def test_patch_is_the_recorded_replacement_not_an_invented_complete_file():
    data = retained_evidence({'id': 'edit', 'arguments': {'path': 'App.js', 'old_text': 'old', 'new_text': 'new'}}, json.dumps({'status': 'ok', 'path': 'App.js'}), 'patch')
    assert data['input']['old_text'] == 'old'
    assert '-old\n' in data['edit_diff'] and '+new\n' in data['edit_diff']
    assert '\\ No newline at end of recorded text' in data['edit_diff']
    assert 'recorded-before' in data['edit_diff'] and 'final_file' not in data


def test_private_screenshot_and_instruction_bodies_are_never_returned():
    shot = retained_evidence({'id': 'image', 'arguments': {}}, json.dumps({'screenshot_local_only': True, 'artifact_shared': False, 'image_data': 'private-pixels', 'artifact_url': 'private-url'}), 'browser_screenshot')
    assert shot['input'] == {} and 'private-' not in shot['output']
    assert json.loads(shot['output'])['screenshot_local_only'] is True
    malformed = retained_evidence({}, '{"image_data":"private-pixels', 'browser_screenshot')
    assert 'private-pixels' not in malformed['output'] and malformed['output_limited']
    instructions = retained_evidence({}, json.dumps({'repository_instructions': {'complete': True, 'files': [{'path': 'AGENTS.md', 'sha256': 'hash', 'content': 'private-body'}]}}), 'instructions')
    assert 'AGENTS.md' in instructions['output'] and 'private-body' not in instructions['output']


def test_input_limits_and_sensitive_field_entry_are_explicit():
    data = retained_evidence({'arguments': {'selector': '#password', 'text': 'secret-entry', 'content': 'x' * 24001}}, None, 'browser_fill')
    assert data['input']['text'] == '[redacted]' and data['redacted']
    assert data['input_truncated'] and len(data['input']['content']) == 24000
    assert data['output'] is None


@pytest.mark.asyncio
async def test_action_route_is_message_owner_and_tenant_scoped_and_never_executes(client, auth_headers, other_headers, coding_env, session_factory):
    user, cid, connector, agent, executor = coding_env
    setup = await client.put(f'/api/coding/conversations/{cid}/workspace', headers=auth_headers, json={'agent_slug': agent.slug, 'connector_id': str(connector.id)})
    assert setup.status_code == 200, setup.text
    mid = uuid.uuid4()
    call = {'id': 'recorded-call', 'name': 'coding_workspace', 'arguments': {'operation': 'browser_viewport', 'width': 320, 'height': 740}}
    activity = {'step': 'coding_activity', 'id': call['id'], 'operation': 'browser_viewport', 'status': 'completed'}
    async with session_factory() as db:
        db.add(Message(id=mid, conversation_id=cid, role='assistant', content='Answer', tool_calls_log=[{'activity': activity}]))
        db.add(CodingRuntimeSession(user_id=user.id, conversation_id=cid, workspace_id=uuid.UUID(setup.json()['id']), agent_slug=agent.slug, model_id='fixture', state={'messages': [
            {'role': 'system', 'content': 'private-prompt'}, {'role': 'assistant', 'tool_calls': [call, {'id': 'foreign-call', 'arguments': {'content': 'private-other-action'}}]},
            {'role': 'tool', 'tool_call_id': call['id'], 'content': json.dumps({'snapshot': 'viewport ' + 'x' * 3000})},
        ]}))
        await db.commit()
    count = executor.await_count
    endpoint = f'/api/coding/conversations/{cid}/messages/{mid}/actions/{call["id"]}'
    response = await client.get(endpoint + '?max_chars=1000', headers=auth_headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data['input'] == {'width': 320, 'height': 740}
    assert data['next_offset'] == 1000 and len(data['output']) == 1000
    assert 'private-prompt' not in response.text and 'private-other-action' not in response.text
    assert (await client.get(endpoint + '?start_char=1000', headers=auth_headers)).json()['next_offset'] is None
    assert (await client.get(endpoint, headers=other_headers)).status_code == 404
    assert (await client.get(endpoint.replace(str(mid), str(uuid.uuid4())), headers=auth_headers)).status_code == 404
    assert (await client.get(endpoint.replace('recorded-call', 'foreign-call'), headers=auth_headers)).status_code == 404
    assert (await client.get(endpoint + '?start_char=-1', headers=auth_headers)).status_code == 422
    async with session_factory() as db:
        runtime = await db.scalar(select(CodingRuntimeSession).where(CodingRuntimeSession.conversation_id == cid))
        runtime.tenant_id = uuid.uuid4()
        await db.commit()
    assert (await client.get(endpoint, headers=auth_headers)).status_code == 404
    assert executor.await_count == count
