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


def coding_activity(call_id: str, args: dict, result: str | None = None, duration_ms: int = 0) -> dict:
    """Allowlist metadata. In particular, never copy write content into events."""
    operation = str(args.get('operation') or 'operation')
    payload = {
        'step': 'coding_activity', 'id': call_id, 'operation': operation,
        'detail': public_text(args.get('task'), 240), 'status': 'running',
    }
    for key, limit in (('reason', 600), ('path', 1000), ('command', 2000), ('query', 300)):
        if args.get(key):
            payload[key] = public_text(args[key], limit)
    if operation in {'command', 'tooling'}:
        payload['cwd'] = public_text(args.get('cwd') or args.get('path') or '.', 1000)
        payload.pop('path', None)
    if result is None:
        return payload
    try:
        data = json.loads(result)
        if not isinstance(data, dict):
            data = {'error': result}
    except (ValueError, TypeError):
        data = {'error': result}
    payload['duration_ms'] = duration_ms
    payload['status'] = 'failed' if 'error' in data or data.get('exit_code', 0) != 0 else 'completed'
    if data.get('error'):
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
    elif operation == 'tooling':
        payload['cwd'] = public_text(data.get('cwd') or payload.get('cwd') or '.', 1000)
        payload['output'] = public_text(json.dumps(data, ensure_ascii=False), 4000)
    if data.get('approval_source') in {'once', 'saved_rule', 'denied'}:
        payload['approval_source'] = data['approval_source']
    if 'exit_code' in data:
        payload['exit_code'] = data['exit_code']
    if operation == 'review':
        payload['files'] = [
            {'path': public_text(f.get('path'), 1000), 'status': public_text(f.get('status'), 30)}
            for f in data.get('files', [])[:100] if isinstance(f, dict)
        ]
    payload['truncated'] = bool(data.get('truncated') or data.get('output_truncated'))
    return payload
