"""Portable repository-relative command locations and executor compatibility."""
import re


def command_cwd(cwd='.', legacy_path='') -> str:
    def normalize(value):
        if not isinstance(value, str) or len(value) > 1000 or re.search(r'[\x00-\x1f\x7f]', value):
            raise ValueError('cwd must be a repository-relative directory of up to 1000 characters.')
        value = value.replace('\\', '/')
        parts = value.split('/')
        if value.startswith('/') or re.match(r'^[a-zA-Z]:', value) or any(
            part in {'..', '.git', '.ssh', '.aws'} for part in parts
        ):
            raise ValueError('cwd must stay inside the repository, outside private directories; use . for its root.')
        return '/'.join(part for part in parts if part not in {'', '.'}) or '.'

    result = normalize(cwd)
    if legacy_path:
        alias = normalize(legacy_path)
        if result != '.' and result != alias:
            raise ValueError('Conflicting command directories: use cwd only, and leave path empty.')
        result = alias
    return result


def execution_request(body: dict) -> dict:
    if 'instruction_digest' in body:
        # Versioned operation fails closed on an old executor or relay that
        # drops the guarded action/acknowledgement fields.
        inner = execution_request({key: value for key, value in body.items() if key != 'instruction_digest'})
        return {**inner, 'operation': 'repository_v1', 'action': inner['operation'],
                'instruction_digest': body['instruction_digest']}
    if body.get('operation') != 'command':
        return body
    cwd = command_cwd(body.get('cwd', '.'), body.get('path', ''))
    # Old desktops/harnesses reject this operation instead of silently ignoring
    # cwd. An old runner dropping cwd also fails the new harness's required-cwd
    # check. Keep the public tool and persisted operation named "command".
    return {**body, 'path': '', 'cwd': cwd,
            'operation': 'command_in_directory' if cwd != '.' else 'command'}
