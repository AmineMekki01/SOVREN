"""Bounded public activity, derived from tool evidence, never model reasoning."""
import json
import re

_SECRET = re.compile(
    r"(?i)(\b(?:authorization|password|passwd|token|api[_-]?key|secret)\b[\s\"']*[:=]\s*[\"']?)(?:Bearer\s+)?([^\s\"']+)"
    r"|(\bBearer\s+)[\w.\-/+=]+"
    r"|https?://[^\s/@]+:[^\s/@]+@"
    r"|\b(?:sk-[\w-]{16,}|gh[pousr]_[\w]+|glpat-[\w-]+)"
)


def public_text(value: object, limit: int = 8000) -> str:
    text = _SECRET.sub(lambda m: (m.group(1) or m.group(3) or '') + '[redacted]', str(value or ''))
    return text if len(text) <= limit else text[:limit] + '\n… [truncated]'


def coding_activity(
    call_id: str,
    args: dict,
    result: str | None = None,
    duration_ms: int = 0,
    *,
    executed: bool | None = None,
    is_error: bool | None = None,
    result_truncated: bool = False,
    image_data: str | None = None,
) -> dict:
    """Allowlist metadata. In particular, never copy write content into events."""
    operation = str(args.get('operation') or 'operation')
    payload = {
        'step': 'coding_activity', 'id': call_id, 'operation': operation,
        'detail': public_text(args.get('task'), 240), 'status': 'running',
    }
    for key, limit in (('reason', 600), ('path', 1000), ('command', 2000), ('query', 300)):
        if args.get(key):
            payload[key] = public_text(args[key], limit)
    if operation in {'list', 'search'} and args.get('glob'):
        payload['glob'] = public_text(args['glob'], 200)
    if operation in {'command', 'tooling'}:
        payload['cwd'] = public_text(args.get('cwd') or args.get('path') or '.', 1000)
        payload.pop('path', None)
    if result is None:
        return payload
    try:
        data = json.loads(result)
        if not isinstance(data, dict):
            raise ValueError('activity result must be an object')
        parsed = True
    except (ValueError, TypeError):
        data = {}
        parsed = False
    payload['duration_ms'] = duration_ms
    # The runtime intentionally sends only a bounded result preview. A preview
    # cut in the middle of JSON is not evidence that the tool failed, so the
    # executor's explicit error flag is authoritative when the payload cannot
    # be parsed. Parsed results still honor command exit codes and error fields.
    failed = bool(is_error) if is_error is not None else not parsed
    if parsed:
        failed = failed or 'error' in data or data.get('exit_code', 0) != 0
    payload['status'] = 'blocked' if executed is False else 'failed' if failed else 'completed'
    if executed is not None:
        payload['executed'] = executed
    if not parsed:
        payload['output'] = public_text(result)
        payload['truncated'] = result_truncated or result.lstrip().startswith(('{', '['))
    elif data.get('error'):
        payload['output'] = public_text(data['error'])
    elif operation == 'command':
        payload['output'] = public_text(data.get('stdout') or '')
        if isinstance(data.get('cwd'), str):
            payload['cwd'] = public_text(data['cwd'], 1000)
    elif operation == 'review':
        payload['output'] = public_text(data.get('diff') or '')
    elif operation == 'list':
        payload['output'] = public_text('\n'.join(str(f) for f in data.get('files', [])[:100]))
    elif operation == 'search':
        payload['output'] = public_text(json.dumps(data.get('matches', []), ensure_ascii=False))
    elif operation == 'read':
        payload['output'] = public_text(data.get('content') or '')
        if isinstance(data.get('total_lines'), int):
            payload['total_lines'] = data['total_lines']
    elif operation in {'create', 'patch', 'write', 'delete'}:
        receipt = {key: data[key] for key in ('status', 'path', 'sha256') if isinstance(data.get(key), str)}
        payload['output'] = public_text(json.dumps(receipt, ensure_ascii=False)) if receipt else ''
    elif operation == 'tooling':
        payload['cwd'] = public_text(data.get('cwd') or payload.get('cwd') or '.', 1000)
        payload['output'] = public_text(json.dumps(data, ensure_ascii=False), 4000)
    elif operation == 'instructions':
        issues = data.get('repository_instructions', {}).get('issues', [])
        payload['output'] = public_text(json.dumps(issues), 2000) if issues else ''
    instructions = data.get('repository_instructions')
    if isinstance(instructions, dict):
        payload['instructions'] = [{'path': public_text(file.get('path'), 1000), 'sha256': public_text(file.get('sha256'), 64)}
                                   for file in instructions.get('files', [])[:33] if isinstance(file, dict)]
        payload['instructions_complete'] = instructions.get('complete') is True
    if data.get('approval_source') in {'once', 'saved_rule', 'denied'}:
        payload['approval_source'] = data['approval_source']
    if isinstance(data.get('job_id'), str):
        payload['job_id'] = public_text(data['job_id'], 100)
        payload['job_state'] = public_text(data.get('state'), 40)
        payload['command'] = public_text(data.get('command') or args.get('command'), 2000)
        payload['cwd'] = public_text(data.get('cwd') or args.get('cwd') or '.', 1000)
        if not data.get('error'):
            payload['output'] = public_text(data.get('stdout') or '')
    if operation.startswith('browser_'):
        payload['url'] = public_text(data.get('url') or args.get('url'), 2000)
        if not data.get('error'):
            payload['output'] = public_text(json.dumps({key: data[key] for key in ('title', 'snapshot', 'console', 'network', 'stdout', 'assertion', 'selector', 'expected', 'screenshot_sha256', 'screenshot_local_only', 'image_shared', 'artifact_id', 'artifact_sha256', 'artifact_shared', 'artifact_error', 'artifact_url', 'artifact_record_id', 'artifact_share_error') if key in data}, ensure_ascii=False), 18000)
        if (
            isinstance(image_data, str)
            and image_data.startswith('data:image/jpeg;base64,')
            and len(image_data) <= 1_500_000
        ):
            payload['image_data'] = image_data
        if isinstance(data.get('artifact_url'), str):
            payload['artifact_url'] = public_text(data['artifact_url'], 2000)
        if isinstance(data.get('artifact_record_id'), str):
            payload['artifact_record_id'] = public_text(data['artifact_record_id'], 100)
        if isinstance(data.get('artifact_share_error'), str):
            payload['artifact_share_error'] = public_text(data['artifact_share_error'], 1000)
    if 'exit_code' in data:
        payload['exit_code'] = data['exit_code']
    if operation == 'review':
        payload['files'] = [
            {'path': public_text(f.get('path'), 1000), 'status': public_text(f.get('status'), 30)}
            for f in data.get('files', [])[:100] if isinstance(f, dict)
        ]
    payload['truncated'] = bool(
        result_truncated
        or data.get('truncated')
        or data.get('output_truncated')
        or (operation == 'list' and len(data.get('files', [])) > 100)
    )
    return payload
