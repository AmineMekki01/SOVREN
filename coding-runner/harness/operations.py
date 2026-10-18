"""Workspace operations. Executed only inside a resource-bounded container."""
import difflib
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
from repository_context import discover, repository_instructions, scoped_path

ROOT = Path('/workspace')
BASE = Path('/baseline')
LIMIT = 128_000
IGNORED = {'.git', 'node_modules', '.venv', '__pycache__', '.pytest_cache', 'dist', 'build'}


def missing_file(name):
    return {'error': f'File does not exist: {name}. Use operation=create to add a new file; a prior read is not required.',
            'error_code': 'file_not_found', 'path': name, 'next_operation': 'create'}


def existing_file(name):
    return {'error': f'File already exists: {name}. Read it and use write with the returned SHA256 to edit it.',
            'error_code': 'file_exists', 'path': name, 'next_operation': 'read'}


def changed_file(name):
    return {'error': f'File changed while editing: {name}. Read its current content and SHA256 before retrying.',
            'error_code': 'file_changed', 'path': name, 'next_operation': 'read'}


def path_for(name):
    relative = Path(name)
    if relative.is_absolute() or '..' in relative.parts or '.git' in relative.parts:
        raise ValueError('Path must stay inside the workspace, outside .git.')
    path = (ROOT / relative).resolve()
    if not path.is_relative_to(ROOT) or any(p.is_symlink() for p in [ROOT / Path(*relative.parts[:i]) for i in range(1, len(relative.parts) + 1)]):
        raise ValueError('Symlink paths are unavailable.')
    return path


def command_directory(body):
    if body['operation'] == 'command_in_directory' and ('cwd' not in body or body['cwd'] in {'', '.'}):
        raise ValueError('This command requires explicit cwd support. Update the coding runner and retry.')
    value = body.get('cwd', '.')
    alias = body.get('path', '')
    def normalize(value):
        if not isinstance(value, str) or len(value) > 1000 or re.search(r'[\x00-\x1f\x7f]', value):
            raise ValueError('cwd must be a repository-relative directory of up to 1000 characters.')
        value = value.replace('\\', '/')
        parts = value.split('/')
        if value.startswith('/') or re.match(r'^[a-zA-Z]:', value) or any(p in {'..', '.git', '.ssh', '.aws'} for p in parts):
            raise ValueError('cwd must stay inside the repository, outside private directories.')
        return '/'.join(p for p in parts if p not in {'', '.'}) or '.'
    cwd = normalize(value)
    if alias:
        legacy = normalize(alias)
        if cwd != '.' and cwd != legacy:
            raise ValueError('Conflicting command directories; use cwd only.')
        cwd = legacy
    directory = path_for(cwd)
    if not directory.is_dir():
        raise ValueError(f'Command directory does not exist or is not a directory: {cwd}')
    return directory, cwd


def tooling_files(body):
    _, cwd = command_directory(body)
    parts = [] if cwd == '.' else cwd.split('/')
    if len(parts) > 16:
        raise ValueError('Inspect tooling from a project directory within 16 levels of the repository root.')
    contents = ['package.json', 'pyproject.toml', '.nvmrc', '.node-version', '.python-version']
    markers = ['package-lock.json', 'npm-shrinkwrap.json', 'pnpm-lock.yaml', 'yarn.lock', 'bun.lock', 'bun.lockb',
               'uv.lock', 'poetry.lock', 'Pipfile.lock', 'requirements.txt', 'pytest.ini', 'tox.ini', 'pnpm-workspace.yaml']
    result, issues, total = [], [], 0
    for depth in range(len(parts), -1, -1):
        for name in contents + markers:
            relative = '/'.join(parts[:depth] + [name])
            try:
                path = path_for(relative)
                stat = path.stat()
                if not path.is_file():
                    issues.append({'path': relative, 'code': 'not_a_file'})
                    continue
                if name not in contents:
                    result.append({'path': relative})
                    continue
                if stat.st_size > 64_000 or total + stat.st_size > 128_000:
                    issues.append({'path': relative, 'code': 'metadata_limit'})
                    continue
                with path.open('rb') as stream:
                    raw = stream.read(64_001)
                if len(raw) > 64_000 or total + len(raw) > 128_000:
                    issues.append({'path': relative, 'code': 'metadata_limit'})
                    continue
                total += len(raw)
                result.append({'path': relative, 'content': raw.decode('utf-8'), 'sha256': hashlib.sha256(raw).hexdigest()})
            except FileNotFoundError:
                pass
            except (OSError, ValueError, UnicodeError):
                issues.append({'path': relative, 'code': 'metadata_unavailable'})
    return {'cwd': cwd, 'files': result, 'issues': issues,
            'truncated': any(issue['code'] == 'metadata_limit' for issue in issues)}


def files(root):
    result = {}
    for directory, dirs, names in os.walk(root, followlinks=False):
        for child in dirs:
            if child not in IGNORED and (Path(directory) / child).is_symlink():
                raise ValueError('Symlink directories are not supported deliverables.')
        dirs[:] = sorted(d for d in dirs if d not in IGNORED)
        for name in sorted(names):
            file = Path(directory) / name
            relative = file.relative_to(root).as_posix()
            if file.is_symlink():
                raise ValueError(f'Symlink is not a supported deliverable: {relative}')
            if len(result) >= 10_000:
                raise ValueError('Workspace contains too many files.')
            if file.stat().st_size > 5_000_000:
                raise ValueError(f'File exceeds the 5 MB review limit: {relative}')
            result[relative] = file.read_bytes()
    return result


def review(include_diff=True):
    before, after = files(BASE), files(ROOT)
    changes, patch = [], []
    digest = hashlib.sha256()
    for name in sorted(set(before) | set(after)):
        old, new = before.get(name), after.get(name)
        old_mode = '100755' if old is not None and (BASE / name).stat().st_mode & 0o111 else '100644'
        new_mode = '100755' if new is not None and (ROOT / name).stat().st_mode & 0o111 else '100644'
        if old == new and old_mode == new_mode:
            continue
        digest.update(json.dumps([name, old_mode, new_mode, hashlib.sha256(old).hexdigest() if old is not None else None, hashlib.sha256(new).hexdigest() if new is not None else None]).encode())
        kind = 'added' if old is None else 'deleted' if new is None else 'modified'
        binary = b'\0' in (old or b'') or b'\0' in (new or b'')
        changes.append({'path': name, 'status': kind, 'binary': binary, 'mode': new_mode})
        if include_diff and not binary:
            patch.extend(difflib.unified_diff((old or b'').decode('utf-8', errors='replace').splitlines(True), (new or b'').decode('utf-8', errors='replace').splitlines(True), fromfile=f'a/{name}', tofile=f'b/{name}'))
    text = ''.join(patch)
    return {'revision': digest.hexdigest(), 'files': changes, 'diff': text[:LIMIT], 'truncated': len(text) > LIMIT}


def operate(body):
    operation = body['operation']
    if operation == 'repository_v1':
        action = body.get('action')
        if action not in {'list', 'search', 'read', 'instructions', 'tooling', 'create', 'patch', 'write', 'delete', 'command', 'command_in_directory'} or not isinstance(body.get('instruction_digest'), str):
            raise ValueError('Repository instruction protocol unavailable. Update the coding runner/backend and retry.')
        inner = {**body, 'operation': action}
        if action in {'command', 'command_in_directory', 'tooling'}:
            _, scope = command_directory(inner)
        else:
            scope = scoped_path(body.get('path', ''))
            if action in {'read', 'create', 'patch', 'write', 'delete'}:
                scope = str(Path(scope).parent)
        if action in {'list', 'search', 'instructions'} and not path_for(scope).is_dir():
            return {'error': 'Discovery path must be an existing directory without symlinks, not a file. To search one file, use its parent directory as path and its filename as glob.',
                    'error_code': 'invalid_scope', 'executed': False, 'path': scope,
                    'suggested_arguments': {'path': str(Path(scope).parent), 'glob': Path(scope).name}}
        instructions = repository_instructions(ROOT, scope, path_for)
        if action in {'create', 'patch', 'write', 'delete', 'command', 'command_in_directory'} and (
            not instructions['complete'] or (instructions['digest'] != body['instruction_digest'] and (instructions['files'] or body['instruction_digest']))
        ):
            return {'error': 'Applicable repository instructions are new or changed. Read the returned root-to-directory AGENTS.md rules, then retry this action.' if instructions['complete'] else 'Applicable repository instructions are incomplete. Resolve the reported issues before editing or running commands.',
                    'error_code': 'instructions_changed' if instructions['complete'] else 'instructions_incomplete', 'executed': False, 'repository_instructions': instructions}
        if action == 'instructions':
            return {'repository_instructions': instructions}
        try:
            return {**operate(inner), 'repository_instructions': instructions}
        except (OSError, ValueError) as exc:
            return {'error': str(exc)[:1000], 'repository_instructions': instructions,
                    **({'execution_unknown': True} if action in {'command', 'command_in_directory'} else {})}
    if operation == 'initialize':
        branch = body['branch']
        subprocess.run(['git', 'init', '-b', branch], cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
        subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', 'add', '--all'], cwd=ROOT, check=True)
        subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', '-c', 'user.name=Sovren', '-c', 'user.email=agent@sovren.invalid', 'commit', '--allow-empty', '-m', 'Imported repository snapshot'], cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
        return {'status': 'ready'}
    if operation == 'export':
        import base64
        result = review()
        if len(result['files']) > 100:
            raise ValueError('Publish at most 100 files in one review request.')
        payload_size = 0
        for change in result['files']:
            if change['status'] != 'deleted':
                data = path_for(change['path']).read_bytes()
                payload_size += len(data)
                if payload_size > 3_000_000:
                    raise ValueError('Changes exceed the 3 MB publication limit.')
                change['content'] = base64.b64encode(data).decode()
                change['mode'] = '100755' if path_for(change['path']).stat().st_mode & 0o111 else '100644'
        return result
    if operation == 'review':
        return review()
    if operation == 'tooling':
        return tooling_files(body)
    if operation in {'list', 'search'}:
        return discover(ROOT, body, path_for)
    if operation == 'read':
        path = path_for(body.get('path', ''))
        if not path.exists():
            return missing_file(body.get('path', ''))
        if not path.is_file():
            return {'error': 'Path is not a file.', 'error_code': 'not_a_file', 'path': body.get('path', '')}
        if path.stat().st_size > 5_000_000:
            raise ValueError('File exceeds the 5 MB read limit.')
        raw = path.read_bytes()
        content = raw.decode('utf-8')
        start = max(1, int(body.get('start_line', 1)))
        count = min(500, max(1, int(body.get('line_count', 200))))
        lines = content.splitlines()
        selected = '\n'.join(f'{i + 1}: {line}' for i, line in enumerate(lines) if start - 1 <= i < start - 1 + count)
        return {'content': selected[:LIMIT], 'sha256': hashlib.sha256(raw).hexdigest(), 'total_lines': len(lines), 'truncated': len(selected) > LIMIT}
    if operation in {'create', 'patch', 'write', 'delete'}:
        path = path_for(body.get('path', ''))
        if path == ROOT:
            raise ValueError('Select a file.')
        if path.exists() and not path.is_file():
            return {'error': 'Path is not a file.', 'error_code': 'not_a_file', 'path': body.get('path', '')}
        expected = body.get('expected_sha256', '')
        if path.is_file() and path.stat().st_size > 5_000_000:
            raise ValueError('File exceeds the 5 MB edit limit.')
        original = path.read_bytes() if path.is_file() else None
        current = hashlib.sha256(original).hexdigest() if original is not None else 'new'
        if operation == 'create' and current != 'new':
            return existing_file(body['path'])
        if operation != 'create':
            if current == 'new' and (operation != 'write' or expected != 'new'):
                return missing_file(body['path'])
            if current != 'new' and expected == 'new':
                return existing_file(body['path'])
            if expected != current:
                raise ValueError('File changed or its current SHA256 was not supplied. Read the existing file and use its returned SHA256 before editing.')
        if operation == 'delete':
            path.unlink()
        else:
            content = body.get('content', '')
            if operation == 'patch':
                old, new = body.get('old_text', ''), body.get('new_text', '')
                if (not isinstance(old, str) or not isinstance(new, str) or not old
                        or len(old.encode()) > 64_000 or len(new.encode()) > 64_000):
                    return {'error': 'Patch requires nonempty old_text and old_text/new_text of up to 64 KB each.', 'error_code': 'invalid_patch', 'path': body['path']}
                if old == new:
                    return {'error': 'Patch would not change the file.', 'error_code': 'patch_no_change', 'path': body['path']}
                source = original.decode('utf-8')
                if '\0' in source:
                    raise ValueError('Patch supports UTF-8 text files without NUL bytes.')
                first = source.find(old)
                if first < 0 or source.find(old, first + 1) != -1:
                    return {'error': 'Patch text was not found. Read the current file and use exact text.' if first < 0 else 'Patch text matches more than once. Include more surrounding text to identify one occurrence.',
                            'error_code': 'patch_not_found' if first < 0 else 'patch_ambiguous', 'path': body['path'], 'next_operation': 'read'}
                content = source[:first] + new + source[first + len(old):]
            if len(content.encode()) > (5_000_000 if operation == 'patch' else 256_000):
                raise ValueError('Patched file exceeds 5 MB.' if operation == 'patch' else 'Edit exceeds 256 KB.')
            path.parent.mkdir(parents=True, exist_ok=True)
            descriptor, temporary = tempfile.mkstemp(prefix='.sovren-', dir=path.parent)
            try:
                with os.fdopen(descriptor, 'wb') as output:
                    output.write(content.encode())
                    os.fchmod(output.fileno(), path.stat().st_mode & 0o777 if original is not None else 0o644)
                path_for(body['path'])  # recheck symlink ancestors
                if current == 'new':
                    # Publish without replacing an intervening user file.
                    try:
                        os.link(temporary, path)
                    except FileExistsError:
                        return existing_file(body['path'])
                else:
                    try:
                        latest = path.read_bytes()
                    except FileNotFoundError:
                        return changed_file(body['path'])
                    if hashlib.sha256(latest).hexdigest() != current:
                        return changed_file(body['path'])
                    os.replace(temporary, path)
            finally:
                Path(temporary).unlink(missing_ok=True)
        return {'path': body['path'], 'status': operation, 'sha256': hashlib.sha256(content.encode()).hexdigest() if operation != 'delete' else None}
    if operation in {'command', 'command_in_directory'}:
        directory, cwd = command_directory(body)
        command = body.get('command', '')
        if not command or len(command) > 8000:
            raise ValueError('Command must be between 1 and 8000 characters.')
        # The parent enforces timeout/resource/disk/output limits and network=none.
        def revision():
            try:
                return review(include_diff=False)['revision']
            except (OSError, ValueError):
                # Still allow a corrective command (e.g. removing a symlink).
                # A check without both revisions cannot certify the final code.
                return None
        before = revision()
        result = subprocess.run(['/bin/sh', '-c', command], cwd=directory, check=False)
        after = revision()
        return {'exit_code': result.returncode, 'command': command, 'cwd': cwd,
                'revision_before': before, 'revision_after': after,
                **({'revision_error': 'Workspace revision unavailable; do not claim verification on the final code.'}
                   if not before or not after else {})}
    raise ValueError('Unsupported workspace operation.')


if __name__ == '__main__':
    try:
        response = operate(json.loads(sys.argv[1]))
        print('\nSOVREN_RESULT=' + json.dumps(response, ensure_ascii=False))
    except Exception as exc:
        print('\nSOVREN_RESULT=' + json.dumps({'error': str(exc)[:1000]}))
        sys.exit(1)
