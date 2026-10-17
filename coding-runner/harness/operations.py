"""Workspace operations. Executed only inside a resource-bounded container."""
import difflib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path('/workspace')
BASE = Path('/baseline')
LIMIT = 128_000
IGNORED = {'.git', 'node_modules', '.venv', '__pycache__', '.pytest_cache', 'dist', 'build'}


def path_for(name):
    relative = Path(name)
    if relative.is_absolute() or '..' in relative.parts or '.git' in relative.parts:
        raise ValueError('Path must stay inside the workspace, outside .git.')
    path = (ROOT / relative).resolve()
    if not path.is_relative_to(ROOT) or any(p.is_symlink() for p in [ROOT / Path(*relative.parts[:i]) for i in range(1, len(relative.parts) + 1)]):
        raise ValueError('Symlink paths are unavailable.')
    return path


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
    if operation == 'list':
        all_files = files(ROOT)
        return {'files': list(all_files)[:1000], 'truncated': len(all_files) > 1000}
    if operation == 'read':
        path = path_for(body.get('path', ''))
        if not path.is_file() or path.stat().st_size > 5_000_000:
            raise ValueError('File unavailable or exceeds the read limit.')
        raw = path.read_bytes()
        content = raw.decode('utf-8')
        start = max(1, int(body.get('start_line', 1)))
        count = min(500, max(1, int(body.get('line_count', 200))))
        lines = content.splitlines()
        selected = '\n'.join(f'{i + 1}: {line}' for i, line in enumerate(lines) if start - 1 <= i < start - 1 + count)
        return {'content': selected[:LIMIT], 'sha256': hashlib.sha256(raw).hexdigest(), 'total_lines': len(lines), 'truncated': len(selected) > LIMIT}
    if operation == 'search':
        query = body.get('query', '')
        if not query or len(query) > 300:
            raise ValueError('Supply a literal search query, up to 300 characters.')
        matches = []
        for name, data in files(ROOT).items():
            if b'\0' in data:
                continue
            for number, line in enumerate(data.decode('utf-8', errors='replace').splitlines(), 1):
                if query.casefold() in line.casefold():
                    matches.append({'path': name, 'line': number, 'text': line[:500]})
                    if len(matches) >= 100:
                        return {'matches': matches, 'truncated': True}
        return {'matches': matches, 'truncated': False}
    if operation in {'write', 'delete'}:
        path = path_for(body.get('path', ''))
        if path == ROOT:
            raise ValueError('Select a file.')
        expected = body.get('expected_sha256', '')
        current = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else 'new'
        if expected != current:
            raise ValueError('File changed or was not read first. Read its current hash before editing; use new for a new file.')
        if operation == 'delete':
            path.unlink()
        else:
            content = body.get('content', '')
            if len(content.encode()) > 256_000:
                raise ValueError('Edit exceeds 256 KB.')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        return {'path': body['path'], 'status': operation, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None}
    if operation == 'command':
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
        result = subprocess.run(['/bin/sh', '-c', command], cwd=ROOT, check=False)
        after = revision()
        return {'exit_code': result.returncode, 'command': command,
                'revision_before': before, 'revision_after': after,
                **({'revision_error': 'Workspace revision unavailable; do not claim verification on the final code.'}
                   if not before or not after else {})}
    raise ValueError('Unsupported workspace operation.')


if __name__ == '__main__':
    try:
        response = operate(json.loads(sys.argv[1]))
        print('\nSOVREN_RESULT=' + json.dumps(response))
    except Exception as exc:
        print('\nSOVREN_RESULT=' + json.dumps({'error': str(exc)[:1000]}))
        sys.exit(1)
