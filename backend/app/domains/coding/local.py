"""Outbound desktop relay. Mutating operations are claimed once, never replayed."""
import asyncio
import hashlib
import json
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import select, update

from app.api.deps import CurrentUser, DbSession
from app.core.errors import CodedHTTPException, ErrorCode
from app.domains.coding import service
from app.domains.coding.paths import execution_request
from app.models.coding_workspace import CodingOperation, CodingWorkspace, PersonalCodingRepository

router = APIRouter(prefix='/coding/local', tags=['coding'])


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


async def dispatch(db, workspace, body):
    """Wait for a single desktop result, preserving uncertain outcomes on interruption."""
    operation = CodingOperation(
        tenant_id=workspace.tenant_id, workspace_id=workspace.id,
        operation=body['operation'], detail=(body.get('command') or body.get('path') or body.get('query') or '')[:8000],
        request=execution_request(body), status='pending',
    )
    db.add(operation)
    await db.commit()
    began = time.monotonic()
    try:
        # Three minutes to review approval, up to two minutes to execute, plus relay overhead.
        while time.monotonic() - began < 330:
            await db.refresh(operation)
            await db.commit()  # release the pool connection while the desktop works
            if operation.status in {'completed', 'failed'}:
                return {**operation.result, 'operation_record_id': str(operation.id)}
            if operation.status != 'pending' and operation.status != 'running':
                raise HTTPException(409, 'Local operation was interrupted. Inspect local files before retrying.')
            if operation.status == 'pending' and time.monotonic() - began > 10:
                raise CodedHTTPException(ErrorCode.CODING_DESKTOP_UNAVAILABLE, 'The desktop is busy, offline or disconnected. Finish the current local operation and keep Sovren desktop open on the computer where you selected the folder.')
            await asyncio.sleep(0.5)
        raise CodedHTTPException(ErrorCode.CODING_DESKTOP_TIMED_OUT, 'The desktop did not report a result before the relay deadline; the execution outcome is unknown. This is not a command runtime timeout. Check desktop approvals and inspect local files before retrying; the operation will not be replayed automatically.')
    except BaseException as exc:
        # A stopped chat or crashed desktop must not replay an edit/command.
        # Serialize with claims before declaring that no execution started.
        operation = await db.scalar(select(CodingOperation).where(CodingOperation.id == operation.id)
                                    .with_for_update().execution_options(populate_existing=True))
        if operation is None:
            raise
        not_started = (isinstance(exc, HTTPException) and exc.status_code == 503
                       and operation.status == 'pending' and not operation.claim_token_hash)
        operation.status = 'interrupted'
        operation.result = {
            'error': exc.detail if isinstance(exc, HTTPException) else
            'Local operation interrupted; outcome may be unknown. Inspect local changes before retrying.',
            'execution_unknown': body.get('operation') == 'command' and not not_started,
        }
        if not_started:
            operation.result = {**operation.result, 'executed': False}
        await db.commit()
        try:
            setattr(exc, 'operation_id', str(operation.id))
        except Exception:
            pass
        raise


class DeviceProof(BaseModel):
    device_id: uuid.UUID
    device_key: SecretStr


class SessionCheck(DeviceProof):
    workspace_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)


@router.post('/sessions/reconcile')
async def reconcile(body: SessionCheck, user: CurrentUser, db: DbSession):
    """Deletion/revocation releases desktop leases, including after offline time.

    The desktop supplies only its known session IDs. An absent/closed session
    cannot authorize filesystem work and local files are never deleted here.
    """
    from app.models import Conversation
    rows = (await db.execute(select(CodingWorkspace, PersonalCodingRepository).join(
        Conversation, Conversation.id == CodingWorkspace.conversation_id,
    ).join(PersonalCodingRepository, PersonalCodingRepository.id == CodingWorkspace.personal_repository_id).where(
        CodingWorkspace.id.in_(body.workspace_ids), CodingWorkspace.user_id == user.id,
        CodingWorkspace.tenant_id == user.tenant_id,
        CodingWorkspace.status.in_(['provisioning', 'ready', 'publishing', 'transferring']),
        PersonalCodingRepository.user_id == user.id, PersonalCodingRepository.enabled.is_(True),
    ))).all()
    active = []
    for workspace, repo in rows:
        config = repo.config
        if (config.get('provider') != 'local' or config.get('device_id') != str(body.device_id)
                or not secrets.compare_digest(config.get('device_key_hash', ''), digest(body.device_key.get_secret_value()))):
            raise HTTPException(403, 'This local folder belongs to a different desktop connection.')
        active.append(str(workspace.id))
    return {'active_workspace_ids': active}


async def access(db, user, operation_id, proof):
    operation = await db.scalar(select(CodingOperation).where(
        CodingOperation.id == operation_id, CodingOperation.tenant_id == user.tenant_id,
    ).execution_options(populate_existing=True))
    if operation is None:
        raise HTTPException(404, 'Local operation not found.')
    workspace = await db.get(CodingWorkspace, operation.workspace_id)
    if workspace is None or workspace.user_id != user.id:
        raise HTTPException(404, 'Local operation not found.')
    workspace, repo = await service.workspace_access(
        db, user, workspace.conversation_id,
        statuses=('ready', 'provisioning', 'closing', 'transferring'),
    )
    config = repo.config
    if (config.get('provider') != 'local' or config.get('device_id') != str(proof.device_id)
            or not secrets.compare_digest(config.get('device_key_hash', ''), digest(proof.device_key.get_secret_value()))):
        raise HTTPException(403, 'This local folder belongs to a different desktop connection.')
    return operation, workspace, config


@router.get('/pending')
async def pending(device_id: uuid.UUID, user: CurrentUser, db: DbSession):
    rows = await db.scalars(select(CodingOperation).join(CodingWorkspace).join(
        PersonalCodingRepository, CodingWorkspace.personal_repository_id == PersonalCodingRepository.id,
    ).where(
        CodingOperation.tenant_id == user.tenant_id, CodingOperation.status == 'pending',
        CodingWorkspace.user_id == user.id, CodingWorkspace.tenant_id == user.tenant_id,
        PersonalCodingRepository.user_id == user.id, PersonalCodingRepository.enabled.is_(True),
        PersonalCodingRepository.config['provider'].as_string() == 'local',
        PersonalCodingRepository.config['device_id'].as_string() == str(device_id),
        CodingOperation.created_at >= datetime.now(timezone.utc) - timedelta(seconds=12),
    ).order_by(CodingOperation.created_at).limit(10))
    return [{'id': str(row.id)} for row in rows]


@router.post('/operations/{operation_id}/claim')
async def claim(operation_id: uuid.UUID, proof: DeviceProof, user: CurrentUser, db: DbSession):
    operation, workspace, config = await access(db, user, operation_id, proof)
    created = operation.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) - created > timedelta(seconds=12):
        if operation.status == 'pending':
            operation.status = 'interrupted'
            operation.result = {'error': 'Desktop request expired without execution. Start a new request.'}
            await db.commit()
        raise HTTPException(409, 'This desktop request has expired and will not be replayed.')
    token = secrets.token_urlsafe(32)
    claimed = await db.execute(update(CodingOperation).where(
        CodingOperation.id == operation.id, CodingOperation.status == 'pending',
    ).values(status='running', claim_token_hash=digest(token)))
    if claimed.rowcount != 1:
        raise HTTPException(409, 'This local operation has already been claimed or interrupted.')
    await db.commit()
    return {
        'id': str(operation.id), 'workspace_id': str(workspace.id), 'conversation_id': str(workspace.conversation_id),
        'grant_id': config['grant_id'], 'claim_token': token, 'request': operation.request,
    }


@router.post('/operations/{operation_id}/status')
async def status(operation_id: uuid.UUID, proof: DeviceProof, user: CurrentUser, db: DbSession):
    operation, _, _ = await access(db, user, operation_id, proof)
    return {'status': operation.status}


class CompleteOperation(DeviceProof):
    claim_token: SecretStr
    result: dict


@router.post('/operations/{operation_id}/complete')
async def complete(operation_id: uuid.UUID, body: CompleteOperation, user: CurrentUser, db: DbSession):
    operation, _, _ = await access(db, user, operation_id, body)
    if not operation.claim_token_hash or not secrets.compare_digest(operation.claim_token_hash, digest(body.claim_token.get_secret_value())):
        raise HTTPException(403, 'Invalid local operation claim.')
    if len(json.dumps(body.result).encode()) > 600_000:
        raise HTTPException(422, 'Local result exceeds the output limit.')
    if operation.status in {'completed', 'failed'}:
        return {'status': operation.status}  # lost completion responses can be retried
    state = 'failed' if body.result.get('error') or body.result.get('exit_code', 0) != 0 else 'completed'
    updated = await db.execute(update(CodingOperation).where(
        CodingOperation.id == operation.id, CodingOperation.status == 'running',
    ).values(status=state, result=body.result))
    if updated.rowcount != 1:
        raise HTTPException(409, 'Local operation was interrupted. Its result is not accepted as a completed run.')
    await db.commit()
    return {'status': state}
