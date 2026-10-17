"""Real Docker executor acceptance, with no model or external Git writes."""
import base64
import hashlib
import io
import json
import os
import tarfile
import urllib.error
import urllib.request
import uuid

URL = 'http://127.0.0.1:8200'
TOKEN = os.environ['CODING_TOKEN']


def request(method, path, data=None):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(URL + path, data=body, method=method, headers={'Content-Type': 'application/json', 'X-Coding-Token': TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=150) as result:
            return result.status, json.load(result)
    except urllib.error.HTTPError as exc:
        return exc.code, json.load(exc)


def archive(files):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w:gz') as stream:
        for name, content in files.items():
            data = content.encode()
            item = tarfile.TarInfo('repo/' + name)
            item.size = len(data)
            item.mode = 0o644
            stream.addfile(item, io.BytesIO(data))
    return base64.b64encode(buffer.getvalue()).decode()


checks = []
workspaces = []


def check(name, condition, detail=None):
    if not condition:
        raise AssertionError(f'{name}: {detail}')
    checks.append(name)


try:
    source = {'calc.py': 'def add(a, b):\n    return a - b\n', 'test_calc.py': 'from calc import add\ndef test_add():\n    assert add(2, 3) == 5\n', 'notes.txt': 'Keep this existing user file.\n',
              'frontend/package.json': json.dumps({'scripts': {'test': 'node -e "if(!process.cwd().endsWith(\'/frontend\'))process.exit(1);console.log(\'cwd-ok\')"'}})}
    for _ in range(2):
        id = str(uuid.uuid4())
        workspaces.append(id)
        status, result = request('PUT', f'/workspaces/{id}', {'archive': archive(source), 'branch': 'sovren/' + uuid.UUID(id).hex[:16]})
        check('provision isolated repository', status == 200, result)
    id = workspaces[0]
    def op(**body):
        status, result = request('POST', f'/workspaces/{id}/operations', body)
        check('operation response', status == 200, result)
        return result
    failed = op(operation='command', command='pytest -q')
    check('reproduces actual seeded failing test', failed.get('exit_code') == 1 and '1 failed' in failed['stdout'], failed)
    read = op(operation='read', path='calc.py')
    rejected = op(operation='write', path='calc.py', expected_sha256='bad', content='bad')
    check('rejects stale or missing read hash', 'error' in rejected, rejected)
    edited = op(operation='patch', path='calc.py', expected_sha256=read['sha256'], old_text='a - b', new_text='a + b')
    check('applies actual file edit', not edited.get('error'), edited)
    passed = op(operation='command', command='pytest -q')
    check('independent regression test passes', passed.get('exit_code') == 0 and '1 passed' in passed['stdout'], passed)
    result = op(operation='review')
    check('passing checks identify the reviewed code revision', passed.get('revision_before') == result['revision'] == passed.get('revision_after'), passed)
    check('earlier failure identifies an older code revision', failed.get('revision_after') != result['revision'], failed)
    check('review records actual diff', [file['path'] for file in result['files']] == ['calc.py'] and '+    return a + b' in result['diff'], result)
    notes = op(operation='read', path='notes.txt')
    check('preserves unrelated user file', notes['sha256'] == hashlib.sha256(source['notes.txt'].encode()).hexdigest(), notes)
    nested = op(operation='command_in_directory', cwd='frontend', command='npm test')
    check('subproject test executes in its own directory', nested.get('exit_code') == 0 and nested.get('cwd') == 'frontend' and 'cwd-ok' in nested.get('stdout', ''), nested)
    root = op(operation='command', command='pwd')
    check('command cwd does not persist', root.get('cwd') == '.' and root.get('stdout', '').strip() == '/workspace', root)
    legacy = op(operation='command', path='frontend', command='pwd')
    check('legacy directory path is handled explicitly', legacy.get('exit_code') == 0 and legacy.get('stdout', '').strip() == '/workspace/frontend', legacy)
    check('missing cwd cannot silently run a subdirectory command at root', 'error' in op(operation='command_in_directory', command='touch unsafe-marker'))
    for cwd in ['../outside', '/tmp', '.git', 'missing', 'calc.py']:
        check('rejects unsafe or nonexistent command directory', 'error' in op(operation='command_in_directory', cwd=cwd, command='touch unsafe-marker'))
    check('invalid directory commands did not execute', 'error' in op(operation='read', path='unsafe-marker'))
    tooling = op(operation='tooling', cwd='frontend')
    metadata = {item['path']: item for item in tooling.get('files', [])}
    check('tooling reads actual project metadata in the requested directory', tooling.get('cwd') == 'frontend' and json.loads(metadata.get('frontend/package.json', {}).get('content', '{}')).get('scripts', {}).get('test'), tooling)
    check('tooling does not modify the workspace', op(operation='review')['revision'] == root['revision_after'])
    absent = op(operation='read', path='frontend/src/validator.spec.ts')
    check('missing read is distinct from ignore or hash errors', absent.get('error_code') == 'file_not_found' and absent.get('next_operation') == 'create', absent)
    created = op(operation='create', path='frontend/src/validator.spec.ts', content='export const fixture = true;\n')
    check('new test file needs no prior read hash', created.get('status') == 'create' and bool(created.get('sha256')), created)
    read_created = op(operation='read', path='frontend/src/validator.spec.ts')
    check('created file is readable with the same hash', read_created.get('sha256') == created.get('sha256'), read_created)
    ambiguous = op(operation='patch', path='frontend/src/validator.spec.ts', expected_sha256=created['sha256'], old_text='not present', new_text='fixed')
    check('nonmatching patch is explicit and does not modify the file', ambiguous.get('error_code') == 'patch_not_found' and op(operation='read', path='frontend/src/validator.spec.ts').get('sha256') == created['sha256'], ambiguous)
    refused = op(operation='create', path='frontend/src/validator.spec.ts', content='overwrite')
    check('create never overwrites an existing file', refused.get('error_code') == 'file_exists' and op(operation='read', path='frontend/src/validator.spec.ts').get('sha256') == created.get('sha256'), refused)
    legacy = op(operation='write', path='legacy.txt', expected_sha256='new', content='compatible')
    check('legacy new-file write stays supported', legacy.get('status') == 'write', legacy)
    invalid_edit = op(operation='write', path='missing/deep/file.ts', content='text')
    check('missing hash does not require a nonexistent file to be read', invalid_edit.get('error_code') == 'file_not_found', invalid_edit)
    check('rejected edit did not create parent directories', op(operation='command', command='test ! -e missing').get('exit_code') == 0)
    status, other = request('POST', f'/workspaces/{workspaces[1]}/operations', {'operation': 'read', 'path': 'calc.py'})
    check('independent workspace is unchanged', other.get('sha256') == read['sha256'], other)
    check('rejects path traversal', 'error' in op(operation='read', path='../../etc/passwd'))
    isolation = op(operation='command', command="python3 -c \"import os; assert not os.path.exists('/var/run/docker.sock'); assert 'CODING_TOKEN' not in os.environ\"")
    check('no docker socket or provider credentials in command container', isolation.get('exit_code') == 0, isolation)
    baseline = op(operation='command', command='echo broken > /baseline/calc.py')
    check('protected baseline is read only', baseline.get('exit_code') != 0, baseline)
    network = op(operation='command', command="python3 -c \"import socket; socket.create_connection(('1.1.1.1',443), timeout=1)\"")
    check('network access is denied', network.get('exit_code') != 0, network)
    symlink = op(operation='command', command='ln -s /etc/passwd forbidden')
    check('command can create a symlink only in its own workspace', symlink.get('exit_code') == 0)
    check('read refuses symlink escape', 'error' in op(operation='read', path='forbidden'))
    op(operation='command', command='rm forbidden')
    stopped = op(operation='command', command='sleep 10', timeout_seconds=1)
    check('time limit stops execution explicitly', 'time or workspace disk limit' in stopped.get('error', ''), stopped)
    exported = op(operation='export')
    changes = {file['path']: file for file in exported['files']}
    check('publication export uses actual content', base64.b64decode(changes['calc.py']['content']) == b'def add(a, b):\n    return a + b\n', exported)
    check('created file is included in review and publication', changes['frontend/src/validator.spec.ts']['status'] == 'added' and base64.b64decode(changes['frontend/src/validator.spec.ts']['content']) == b'export const fixture = true;\n', exported)
    print(json.dumps({'passed': len(checks), 'checks': checks}, indent=2))
finally:
    for id in workspaces:
        request('DELETE', f'/workspaces/{id}')
