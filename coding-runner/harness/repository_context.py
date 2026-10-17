"""Read-only scoped discovery and bounded repository instruction evidence."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

PRIVATE = {'.git', 'node_modules', '.venv', '__pycache__', '.pytest_cache', 'dist', 'build', '.ssh', '.aws'}


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def scoped_path(value=''):
    value = value or ''
    parts = value.replace('\\', '/').split('/')
    if len(value) > 1000 or re.search(r'[\x00-\x1f\x7f]', value) or value.startswith(('/', '\\')) or re.match(r'^[a-zA-Z]:', value) or any(p in {'..', '.git', '.ssh', '.aws'} for p in parts):
        raise ValueError('Scope must stay inside the repository, outside private directories.')
    return '/'.join(p for p in parts if p and p != '.') or '.'


def allowed(name):
    return not any(p in PRIVATE or p == '.env' or (p.startswith('.env.') and p not in {'.env.example', '.env.sample', '.env.template'})
                   or re.match(r'^id_(rsa|ed25519)(\.pub)?$', p) or re.search(r'\.(pem|key)$', p, re.I) for p in name.split('/'))


def names(root, scope='.'):
    if (root / '.git').is_dir():
        completed = subprocess.run(['git', '--no-optional-locks', '-c', 'core.fsmonitor=false', '-c', 'core.hooksPath=/dev/null',
                                    'ls-files', '--cached', '--others', '--exclude-standard', '-z', '--', ':(literal)' + scope],
                                   cwd=root, check=True, capture_output=True, timeout=10)
        result = completed.stdout.decode('utf-8').split('\0')
    else:
        result = []
        for directory, dirs, files in os.walk(root / scope, followlinks=False):
            dirs[:] = sorted(d for d in dirs if d not in PRIVATE and not (Path(directory) / d).is_symlink())
            result.extend((Path(directory) / name).relative_to(root).as_posix() for name in files)
    result = sorted(set(name for name in result if name and allowed(name) and (scope == '.' or name.startswith(scope + '/'))))
    if len(result) > 10_000:
        raise ValueError('Discovery exceeds the 10,000-file workspace limit. Narrow the directory scope.')
    return result


def glob_filter(pattern):
    if len(pattern) > 200 or re.search(r'[\x00-\x1f\x7f\[\]{}\\]', pattern) or pattern.startswith('/') or '..' in pattern.split('/'):
        raise ValueError('Use a relative glob of up to 200 characters with *, ** and ? only.')
    if not pattern:
        return lambda name: True
    tokens, i = [], 0
    while i < len(pattern):
        if pattern[i:i + 3] == '**/':
            tokens.append(('dirs', None))
            i += 3
        elif pattern[i:i + 2] == '**':
            tokens.append(('all', None))
            i += 2
        else:
            tokens.append(('star', None) if pattern[i] == '*' else ('one', None) if pattern[i] == '?' else ('literal', pattern[i]))
            i += 1
    def matches(name):
        text = name if '/' in pattern else name.rsplit('/', 1)[-1]
        following = [False] * len(text) + [True]
        for kind, value in reversed(tokens):
            current = [False] * (len(text) + 1)
            directory_suffix = False
            for index in range(len(text), -1, -1):
                if kind == 'dirs':
                    directory_suffix |= index < len(text) and text[index] == '/' and following[index + 1]
                    current[index] = following[index] or directory_suffix
                elif kind in {'star', 'all'}:
                    current[index] = following[index] or (index < len(text) and (kind == 'all' or text[index] != '/') and current[index + 1])
                else:
                    current[index] = index < len(text) and following[index + 1] and (text[index] != '/' if kind == 'one' else text[index] == value)
            following = current
        return following[0]
    return matches


def discover(root, body, path_for):
    scope = scoped_path(body.get('path', ''))
    if not path_for(scope).is_dir():
        raise ValueError('Discovery scope must be an existing directory.')
    pattern = body.get('glob', '')
    matches_pattern = glob_filter(pattern)
    selected = [name for name in names(root, scope) if matches_pattern(name if scope == '.' else name[len(scope) + 1:])]
    metadata = []
    for name in selected:
        file = path_for(name)
        stat = file.stat()
        if not file.is_file() or stat.st_nlink > 1 or stat.st_size > 5_000_000:
            raise ValueError('Discovery encountered an unavailable or oversized file: ' + name)
        metadata.append([name, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns])
    page_size = min(200, max(1, body.get('page_size', 100)))
    fingerprint = digest([body['operation'], scope, pattern, body.get('query', ''), page_size, metadata])
    offset = 0
    if body.get('cursor'):
        try:
            raw = body['cursor']
            if len(raw) > 2000 or not re.fullmatch(r'[A-Za-z0-9_-]+', raw):
                raise ValueError()
            token = json.loads(base64.urlsafe_b64decode(raw + '=' * (-len(raw) % 4)))
            offset = token['offset']
            if type(offset) is not int or offset < 0 or not isinstance(token['fingerprint'], str):
                raise ValueError()
            if token['fingerprint'] != fingerprint:
                return {'error': 'Discovery changed or cursor arguments differ. Restart without a cursor.', 'error_code': 'cursor_stale'}
        except (ValueError, TypeError, KeyError):
            return {'error': 'Invalid discovery cursor. Restart without a cursor.', 'error_code': 'invalid_cursor'}
    def items():
        if body['operation'] == 'list':
            yield from selected
        else:
            query = body.get('query', '')
            if not query or len(query) > 300:
                raise ValueError('Supply a literal search query up to 300 characters.')
            for name in selected:
                data = path_for(name).read_bytes()
                if b'\0' in data:
                    continue
                for line, text in enumerate(data.decode('utf-8', errors='replace').split('\n'), 1):
                    if query.lower() in text.lower():
                        yield {'path': name, 'line': line, 'text': text[:500]}
    result, total_bytes, more = [], 0, False
    for index, item in enumerate(items()):
        if index < offset:
            continue
        size = len(json.dumps(item, ensure_ascii=False).encode())
        if len(result) >= page_size or total_bytes + size > 64_000:
            more = True
            break
        result.append(item)
        total_bytes += size
    cursor = base64.urlsafe_b64encode(json.dumps({'fingerprint': fingerprint, 'offset': offset + len(result)}).encode()).decode().rstrip('=') if more else None
    return {'files' if body['operation'] == 'list' else 'matches': result, 'scope': scope, 'glob': pattern,
            'page_size': page_size, 'next_cursor': cursor, 'truncated': more}


def repository_instructions(root, scope, path_for):
    scope = scoped_path(scope)
    parts = [] if scope == '.' else scope.split('/')
    if len(parts) > 32:
        raise ValueError('Instruction scope exceeds 32 directory levels.')
    visible = set(names(root))
    files, issues, total = [], [], 0
    for depth in range(len(parts) + 1):
        directory = '/'.join(parts[:depth])
        name = (directory + '/' if directory else '') + 'AGENTS.md'
        try:
            file = path_for(name)
            stat = file.stat()
            if not file.is_file() or stat.st_nlink > 1 or name not in visible:
                raise ValueError('Instructions are unavailable or excluded by visibility rules.')
            if stat.st_size > 16_000 or total + stat.st_size > 32_000:
                issues.append({'path': name, 'code': 'instruction_limit'})
                continue
            with file.open('rb') as stream:
                raw = stream.read(16_001)
            if len(raw) > 16_000 or total + len(raw) > 32_000:
                issues.append({'path': name, 'code': 'instruction_limit'})
                continue
            content = raw.decode('utf-8-sig')
            if '\0' in content:
                raise ValueError('Binary instructions')
            total += len(raw)
            files.append({'path': name, 'scope': directory or '.', 'sha256': hashlib.sha256(raw).hexdigest(), 'content': content})
        except FileNotFoundError:
            pass
        except (OSError, ValueError, UnicodeError):
            issues.append({'path': name, 'code': 'instruction_unavailable'})
    return {'version': 1, 'scope': scope, 'files': files, 'issues': issues, 'complete': not issues,
            'digest': digest([scope, [[file['path'], file['sha256']] for file in files], issues])}
