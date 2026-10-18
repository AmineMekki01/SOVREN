"""Internal repository executor. Agent commands run in disposable containers.

Persistent repository content and a protected original snapshot live in a named
workspace; no provider credentials, host filesystem or Docker socket is mounted
into a command container. The API is only reachable on the internal network.
"""
import asyncio
import base64
import fcntl
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import tarfile
import threading
import time
import uuid
from contextlib import contextmanager

import docker
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from jobs import ManagedJobs

app = FastAPI(title='Sovren coding executor')
ROOT = Path(os.environ.get('WORKSPACE_ROOT', '/workspaces'))
HOST_ROOT = Path(os.environ.get('HOST_WORKSPACE_ROOT', '/workspaces'))
TOKEN = os.environ['CODING_TOKEN']
IMAGE = os.environ.get('CODING_IMAGE', 'sovren-coding-harness:latest')
MAX_BYTES = 256 * 1024 * 1024
OUTPUT_LIMIT = 128_000
slots = asyncio.Semaphore(4)


async def authenticate(x_coding_token: str = Header(default='')):
    if not secrets.compare_digest(x_coding_token, TOKEN):
        raise HTTPException(401, 'Invalid executor credentials')


class Provision(BaseModel):
    archive: str = Field(max_length=40_000_000)
    branch: str = Field(pattern=r'^sovren/[a-f0-9]{16}$')


class Operation(BaseModel):
    operation: str
    action: str = ''
    instruction_digest: str | None = Field(default=None, max_length=64)
    glob: str = Field(default='', max_length=200)
    cursor: str = Field(default='', max_length=2000)
    page_size: int = Field(default=100, ge=1, le=200)
    path: str = Field(default='', max_length=1000)
    content: str = Field(default='', max_length=256_000)
    expected_sha256: str = Field(default='', max_length=64)
    old_text: str = Field(default='', max_length=64_000)
    new_text: str = Field(default='', max_length=64_000)
    query: str = Field(default='', max_length=300)
    command: str = Field(default='', max_length=8000)
    cwd: str = Field(default='.', max_length=1000)
    start_line: int = Field(default=1, ge=1)
    line_count: int = Field(default=200, ge=1, le=500)
    timeout_seconds: int = Field(default=60, ge=1, le=86400)
    job_id: str = Field(default='', max_length=100)
    wait_seconds: int = Field(default=0, ge=0, le=20)


def location(workspace_id):
    return ROOT / str(uuid.UUID(workspace_id))


@contextmanager
def locked(workspace_id):
    ROOT.mkdir(parents=True, exist_ok=True)
    lock_dir = ROOT / '.locks'
    lock_dir.mkdir(exist_ok=True)
    with (lock_dir / str(uuid.UUID(workspace_id))).open('a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise HTTPException(409, 'Workspace is busy; retry after the current operation finishes.')
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def extract_archive(data, destination):
    total, count = 0, 0
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as archive:
        for member in archive:
            parts = Path(member.name).parts
            if len(parts) < 2:
                continue  # Provider tarballs have one enclosing directory.
            relative = Path(*parts[1:])
            if relative.is_absolute() or '..' in parts or '.git' in parts or member.issym() or member.islnk() or not (member.isfile() or member.isdir()):
                raise ValueError('Archive contains unsupported paths, links or special files.')
            target = destination / relative
            if not target.resolve().is_relative_to(destination.resolve()):
                raise ValueError('Archive path escapes the workspace.')
            count += 1
            total += member.size
            if count > 10_000 or total > MAX_BYTES or member.size > 5_000_000:
                raise ValueError('Repository exceeds the file-count, file-size or total-size limit.')
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                source = archive.extractfile(member)
                with target.open('wb') as output:
                    shutil.copyfileobj(source, output)
                target.chmod(0o755 if member.mode & 0o111 else 0o644)


def size(directory):
    return sum(p.lstat().st_size for p in directory.rglob('*') if not p.is_symlink())


def execute(workspace_id, body, job=None):
    directory = location(workspace_id)
    if not (directory / 'tree').is_dir():
        raise HTTPException(410, 'Workspace expired or unavailable.')
    with locked(workspace_id):
        client = docker.from_env(timeout=10)
        if client.containers.list(filters={'label': 'sovren.coding.workspace=' + workspace_id}):
            client.close()
            raise HTTPException(409, 'A command container is still active, possibly from an earlier runner process. Do not restart the command; close the workspace to stop it.')
        container = client.containers.run(
            IMAGE, entrypoint=['timeout', '--signal=TERM', '--kill-after=2', str(body.get('timeout_seconds', 60)) + 's', 'python3', '/opt/sovren/operations.py'],
            command=[json.dumps(body)], detach=True, network_mode='none',
            labels={'sovren.coding.workspace': workspace_id},
            user='1000:1000', read_only=True, mem_limit='1g', nano_cpus=1_000_000_000,
            pids_limit=128, cap_drop=['ALL'], security_opt=['no-new-privileges:true'],
            tmpfs={'/tmp': 'rw,nosuid,size=128m'},
            volumes={str(HOST_ROOT / workspace_id / 'tree'): {'bind': '/workspace', 'mode': 'rw'}, str(HOST_ROOT / workspace_id / 'baseline'): {'bind': '/baseline', 'mode': 'ro'}},
            log_config=docker.types.LogConfig(type='json-file', config={'max-size': '256k', 'max-file': '1'}),
        )
        stop = threading.Event()
        exceeded = []
        def monitor():
            deadline = time.monotonic() + body.get('timeout_seconds', 60)
            last_output = 0
            while not stop.wait(.2):
                try:
                    if job is not None and time.monotonic() - last_output >= 1:
                        output = container.logs(tail=2000).decode('utf-8', errors='replace')
                        job.update(stdout=output[-24000:], output_truncated=len(output) > 24000)
                        last_output = time.monotonic()
                    terminate = (job is not None and job['cancel'].is_set()) or time.monotonic() > deadline or size(directory / 'tree') > MAX_BYTES
                except Exception:
                    terminate = True  # Never lose resource enforcement silently.
                if terminate:
                    exceeded.append(True)
                    try:
                        container.kill()
                    except docker.errors.APIError:
                        pass
                    return
        thread = threading.Thread(target=monitor, daemon=True)
        thread.start()
        try:
            code = container.wait(timeout=body.get('timeout_seconds', 60) + 15)['StatusCode']
            raw = container.logs(tail=2000).decode('utf-8', errors='replace')
            marker = raw.rfind('\nSOVREN_RESULT=')
            # Command text can print this marker. Its payload is never an
            # authorization decision; review is always computed afresh.
            result = json.loads(raw[marker + len('\nSOVREN_RESULT='):]) if marker >= 0 else {}
            stdout = raw[:marker] if marker >= 0 else raw
            result.update(stdout=stdout[-OUTPUT_LIMIT:], output_truncated=len(stdout) > OUTPUT_LIMIT)
            if job is not None:
                result.update(stdout=stdout[-24000:], output_truncated=len(stdout) > 24000)
            if exceeded:
                result['error'] = 'Command stopped at its time or workspace disk limit. Changes may be partial.'
            elif code and not result.get('error'):
                result['error'] = 'Operation failed; inspect the output.'
            return result
        finally:
            stop.set()
            thread.join(timeout=1)
            container.remove(force=True)
            client.close()


jobs = ManagedJobs(execute, slots, max_seconds=min(86400, max(120, int(os.environ.get('SOVREN_JOB_MAX_SECONDS', '14400')))))


@app.on_event('shutdown')
async def stop_jobs():
    await jobs.close()


@app.put('/workspaces/{workspace_id}', dependencies=[Depends(authenticate)])
async def provision(workspace_id: str, body: Provision):
    directory = location(workspace_id)
    with locked(workspace_id):
        if directory.exists():
            raise HTTPException(409, 'Workspace already exists.')
        try:
            tree = directory / 'tree'
            tree.mkdir(parents=True)
            await asyncio.to_thread(extract_archive, base64.b64decode(body.archive, validate=True), tree)
            shutil.copytree(tree, directory / 'baseline')
            for file in [tree, *tree.rglob('*')]:
                os.chown(file, 1000, 1000)
        except Exception as exc:
            shutil.rmtree(directory, ignore_errors=True)
            raise HTTPException(422, 'Repository archive could not be imported.') from exc
    result = await asyncio.to_thread(execute, str(uuid.UUID(workspace_id)), {'operation': 'initialize', 'branch': body.branch, 'timeout_seconds': 60})
    if result.get('error'):
        raise HTTPException(422, 'Repository initialization failed.')
    return {'status': 'ready'}


@app.post('/workspaces/{workspace_id}/operations', dependencies=[Depends(authenticate)])
async def operation(workspace_id: str, body: Operation):
    workspace_id = str(uuid.UUID(workspace_id))
    action = body.action if body.operation == 'repository_v1' else body.operation
    if action in {'command_status', 'command_cancel'}:
        result = await jobs.status(workspace_id, body.job_id, body.wait_seconds, cancel=action == 'command_cancel')
        if 'repository_instructions' not in result:
            async with slots:
                rules = await asyncio.to_thread(execute, workspace_id, {'operation': 'repository_v1', 'action': 'instructions', 'path': body.cwd, 'instruction_digest': '', 'timeout_seconds': 60})
            result.update(repository_instructions=rules.get('repository_instructions'))
        return result
    if jobs.active(workspace_id):
        return {'error': 'A managed command is still running. Poll or cancel its job before another workspace operation.', 'executed': False}
    if action == 'command_start':
        if not body.command.strip():
            return {'error': 'A command is required.', 'executed': False}
        async with slots:
            rules = await asyncio.to_thread(execute, workspace_id, {'operation': 'repository_v1', 'action': 'instructions', 'path': body.cwd, 'instruction_digest': '', 'timeout_seconds': 60})
        envelope = rules.get('repository_instructions') or {}
        if not envelope.get('complete') or (envelope.get('digest') != body.instruction_digest and (envelope.get('files') or body.instruction_digest)):
            return {'error': 'Read current repository instructions before starting this command.', 'error_code': 'instructions_changed', 'executed': False, 'repository_instructions': envelope}
        request = {**body.model_dump(), 'operation': 'repository_v1', 'action': 'command_in_directory'}
        return await jobs.start(workspace_id, request, envelope)
    if body.timeout_seconds > 120:
        raise HTTPException(422, 'Use command_start for commands longer than 120 seconds.')
    async with slots:
        return await asyncio.to_thread(execute, workspace_id, body.model_dump())


@app.delete('/workspaces/{workspace_id}', dependencies=[Depends(authenticate)])
async def remove(workspace_id: str):
    await jobs.close(str(uuid.UUID(workspace_id)))
    with locked(workspace_id):
        def cleanup():
            client = docker.from_env(timeout=10)
            try:
                for container in client.containers.list(all=True, filters={'label': 'sovren.coding.workspace=' + str(uuid.UUID(workspace_id))}):
                    container.remove(force=True)
            finally:
                client.close()
        await asyncio.to_thread(cleanup)
        shutil.rmtree(location(workspace_id), ignore_errors=True)
    return {'status': 'removed'}


@app.get('/workspaces/{workspace_id}/jobs', dependencies=[Depends(authenticate)])
async def list_jobs(workspace_id: str):
    workspace_id = str(uuid.UUID(workspace_id))
    return {'jobs': [jobs.view(job) for job in jobs.jobs.values() if job['workspace'] == workspace_id]}


@app.get('/health')
async def health():
    return {'status': 'ok'}
