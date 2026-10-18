"""Host-owned instruction acknowledgements from model-visible tool results."""
from contextvars import ContextVar
import json
from pathlib import PurePosixPath
import hashlib
import re

from app.domains.coding.paths import command_cwd

# Never expose this as a model argument: a tool request cannot acknowledge
# instructions the model has not received. Parallel batches share only history.
known_instructions = ContextVar('known_repository_instructions', default=None)


def valid_instructions(value, scope):
    if not isinstance(value, dict) or value.get('version') != 1 or value.get('scope') != scope or type(value.get('complete')) is not bool:
        return False
    files, issues = value.get('files'), value.get('issues')
    if not isinstance(files, list) or len(files) > 33 or not isinstance(issues, list) or len(issues) > 33:
        return False
    ancestors = ['AGENTS.md']
    parts = [] if scope == '.' else scope.split('/')
    ancestors += ['/'.join(parts[:index] + ['AGENTS.md']) for index in range(1, len(parts) + 1)]
    seen, total = [], 0
    for file in files:
        if not isinstance(file, dict) or file.get('path') not in ancestors or not isinstance(file.get('content'), str):
            return False
        index = ancestors.index(file['path'])
        if seen and index <= seen[-1]:
            return False
        seen.append(index)
        size = len(file['content'].encode())
        total += size
        if size > 16_000 or total > 32_000 or not re.fullmatch(r'[a-f0-9]{64}', str(file.get('sha256', ''))):
            return False
    if any(not isinstance(issue, dict) or issue.get('path') not in ancestors or issue.get('code') not in {'instruction_limit', 'instruction_unavailable'} for issue in issues):
        return False
    if value['complete'] != (not issues):
        return False
    expected = hashlib.sha256(json.dumps([scope, [[file['path'], file['sha256']] for file in files], issues], ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
    return value.get('digest') == expected


def instruction_model_history(messages):
    """Inject current rules once in the prompt; retain source hashes in history.

    Stored evidence remains intact. Older directory rules are not automatically
    active; revisiting another scope requires its current envelope again.
    """
    result = []
    for message in messages:
        if getattr(message, 'type', None) == 'tool' and (getattr(message, 'additional_kwargs', {}) or {}).get('coding_dispatched'):
            try:
                data = json.loads(message.content)
                instructions = data.get('repository_instructions')
                if isinstance(instructions, dict):
                    data['repository_instructions'] = {**instructions, 'files': [
                        {key: value for key, value in file.items() if key != 'content'} for file in instructions.get('files', [])]}
                    message = message.model_copy(update={'content': json.dumps(data, ensure_ascii=False)})
            except (ValueError, TypeError, AttributeError):
                pass
        result.append(message)
    return result


def instruction_scope(args):
    if args.get('operation') in {'command', 'tooling', 'command_start', 'command_status', 'command_cancel', 'server_start', 'server_status', 'server_stop'} or str(args.get('operation', '')).startswith('browser_'):
        return command_cwd(args.get('cwd', '.'), args.get('path', ''))
    path = command_cwd(args.get('path') or '.')
    if args.get('operation') in {'read', 'create', 'write', 'patch', 'delete'}:
        return str(PurePosixPath(path).parent)
    return path


def instruction_history(messages):
    """Only the current injected envelope can acknowledge instructions."""
    value = latest_instructions(messages)
    if value and value.get('complete') is True:
        return {value['scope']: value['digest']}
    return {}


def latest_instructions(messages):
    result = None
    for message in messages:
        if getattr(message, 'type', None) == 'human':
            result = None
        if getattr(message, 'type', None) != 'tool':
            continue
        # Only host-authorized coding results can acknowledge repository rules.
        if not (getattr(message, 'additional_kwargs', {}) or {}).get('coding_dispatched'):
            continue
        try:
            value = json.loads(message.content).get('repository_instructions', {})
            if value.get('version') == 1 and type(value.get('complete')) is bool:
                scope, digest = value.get('scope'), value.get('digest')
                if isinstance(scope, str) and isinstance(digest, str) and len(digest) == 64:
                    result = value
        except (ValueError, TypeError, AttributeError):
            continue
    return result
