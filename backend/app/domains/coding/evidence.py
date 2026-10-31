"""Read retained evidence for one recorded tool call; never execute a tool."""
import difflib
import json

from fastapi import HTTPException
from sqlalchemy import select

from app.core.log_safety import scrub_log_text
from app.domains.coding.activity import public_text
from app.domains.coding.service import owned_conversation
from app.models import Message
from app.models.coding_workspace import CodingRuntimeSession

_INPUT_FIELDS = {
    'path', 'command', 'cwd', 'timeout_seconds', 'task', 'reason', 'start_line',
    'line_count', 'query', 'glob', 'cursor', 'selector', 'width', 'height',
    'expected_sha256', 'old_text', 'new_text', 'content', 'text', 'expected',
    'job_id', 'start_char', 'max_chars', 'url',
}
_BROWSER_FIELDS = {
    'url', 'title', 'snapshot', 'console', 'network', 'stdout', 'assertion', 'selector', 'expected',
    'screenshot_local_only', 'screenshot_sha256', 'image_shared', 'artifact_id', 'artifact_shared', 'artifact_sha256',
    'artifact_record_id', 'artifact_share_error', 'artifact_error',
}
_MAX_OUTPUT = 2_000_000


def retained_evidence(call: dict, result: str | None, operation: str,
                      start_char: int = 0, max_chars: int = 24000) -> dict:
    redacted = False

    def clean(value: str) -> str:
        nonlocal redacted
        text = public_text(scrub_log_text(value), max(1, len(value) * 2 + 100))
        redacted = redacted or text != value
        return text

    raw_input = call.get('arguments') or {}
    recorded_input = {}
    input_truncated = False
    for key, value in raw_input.items():
        if key not in _INPUT_FIELDS or not isinstance(value, (str, int, float, bool)):
            continue
        if isinstance(value, str):
            if key == 'text' and any(word in str(raw_input.get('selector', '')).lower()
                                     for word in ('password', 'secret', 'token')):
                value = '[redacted]'
                redacted = True
            value = clean(value)
            input_truncated = input_truncated or len(value) > 24000
            value = value[:24000]
        recorded_input[key] = value

    edit_diff = None
    if isinstance(raw_input.get('old_text'), str) and isinstance(raw_input.get('new_text'), str):
        # This is the exact recorded replacement snippet, not a reconstructed file.
        before = str(recorded_input.get('old_text', '')).splitlines(keepends=True)
        after = str(recorded_input.get('new_text', '')).splitlines(keepends=True)
        edit_diff = ''.join(line if line.endswith('\n') else line + '\n\\ No newline at end of recorded text\n' for line in difflib.unified_diff(before, after, fromfile='recorded-before', tofile='recorded-after'))

    output = result
    files = None
    limited = False
    if result is not None:
        limited = len(result) > _MAX_OUTPUT
        result = result[:_MAX_OUTPUT]
        try:
            data = json.loads(result)
        except (ValueError, TypeError):
            data = None
        if isinstance(data, dict):
            limited = limited or data.get('truncated') is True or data.get('output_truncated') is True
            if data.get('error'):
                output = str(data['error'])
            elif operation == 'read':
                output = str(data.get('content', ''))
            elif operation == 'review':
                output = str(data.get('diff', ''))
                files = [{'path': clean(file['path'])[:1000], 'status': clean(str(file.get('status', '')))[:30], 'binary': file.get('binary') is True}
                         for file in data.get('files', [])[:500] if isinstance(file, dict) and isinstance(file.get('path'), str)]
            elif operation == 'command':
                output = str(data.get('stdout', ''))
            elif operation == 'instructions':
                instructions = data.get('repository_instructions') or {}
                output = json.dumps({'complete': instructions.get('complete'), 'files': [{key: file.get(key) for key in ('path', 'sha256')} for file in instructions.get('files', []) if isinstance(file, dict)], 'issues': instructions.get('issues', [])}, ensure_ascii=False, indent=2)
            elif operation.startswith('browser_'):
                output = json.dumps({key: value for key, value in data.items() if key in _BROWSER_FIELDS}, ensure_ascii=False, indent=2)
            else:
                # Keep receipts and discovery output; do not expose instruction bodies.
                output = json.dumps({key: value for key, value in data.items()
                                     if key in {'status', 'path', 'sha256', 'files', 'matches', 'next_cursor'}}, ensure_ascii=False, indent=2)
        elif operation.startswith('browser_') or operation == 'instructions':
            # Never fall back to private pixel bytes or instruction bodies.
            output = 'Recorded result metadata is unavailable.'
            limited = True
        else:
            output = result
        output = clean(output)
    total = len(output) if output is not None else 0
    end = min(start_char + max_chars, total)
    return {
        'call_id': str(call.get('id') or ''), 'operation': operation,
        'input': recorded_input, 'input_truncated': input_truncated,
        'output': output[start_char:end] if output is not None else None,
        'total_chars': total, 'next_offset': end if end < total else None,
        'output_limited': limited, 'redacted': redacted,
        'edit_diff': edit_diff, 'files': files,
    }


async def read_action_evidence(db, user, conversation_id, message_id, call_id,
                               start_char=0, max_chars=24000):
    await owned_conversation(db, user, conversation_id)
    message = await db.scalar(select(Message).where(
        Message.id == message_id, Message.conversation_id == conversation_id,
        Message.tenant_id == user.tenant_id, Message.role == 'assistant',
    ))
    # A guessed runtime call ID never grants access to another message or run.
    activity = next((item.get('activity', item) for item in reversed(message.tool_calls_log or [])
                     if item.get('activity', item).get('id') == call_id
                     and item.get('activity', item).get('step') == 'coding_activity'), None) if message else None
    if not activity:
        raise HTTPException(404, 'Recorded coding action not found.')
    runtime = await db.scalar(select(CodingRuntimeSession).where(
        CodingRuntimeSession.conversation_id == conversation_id,
        CodingRuntimeSession.tenant_id == user.tenant_id,
        CodingRuntimeSession.user_id == user.id,
    ))
    messages = (runtime.state or {}).get('messages', []) if runtime else []
    call = next((call for item in reversed(messages) for call in item.get('tool_calls', [])
                 if call.get('id') == call_id), None)
    if not call:
        raise HTTPException(404, 'Detailed evidence is no longer retained for this action.')
    result = next((item.get('content') for item in reversed(messages)
                   if item.get('role') == 'tool' and item.get('tool_call_id') == call_id), None)
    return retained_evidence(call, result if isinstance(result, str) else None,
                             str(activity.get('operation') or call.get('name') or ''), start_char, max_chars)
