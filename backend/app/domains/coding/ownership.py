"""Explicit ownership transfer, fenced against queued and in-flight operations."""
import logging
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select

from app.domains.coding import service
from app.models import CodingOperation, CodingWorkspace, Conversation

logger = logging.getLogger(__name__)
STALE_OPERATION_AFTER = timedelta(minutes=15)


async def reconcile_stale_operations(db, workspace_id) -> int:
    """Mark operations abandoned by a dead desktop/runner as interrupted.

    Ordinary local/server operations are bounded well below this threshold.
    Managed jobs publish a terminal operation result immediately, so a row that
    remains pending/running for 15 minutes cannot be a live relay operation.
    """
    cutoff = datetime.now(UTC) - STALE_OPERATION_AFTER
    rows = list((await db.scalars(
        select(CodingOperation).where(
            CodingOperation.workspace_id == workspace_id,
            CodingOperation.status.in_(['pending', 'running']),
            CodingOperation.created_at < cutoff,
        ).with_for_update()
    )).all())
    if not rows:
        return 0
    for operation in rows:
        result = dict(operation.result or {})
        result.update({
            'error': result.get('error') or 'Stale operation marked interrupted; outcome may be unknown.',
            'stale_reconciled': True,
        })
        if operation.claim_token_hash is None:
            result['executed'] = False
        elif operation.operation == 'command':
            result['execution_unknown'] = True
        operation.status = 'interrupted'
        operation.result = result
    await db.commit()
    logger.warning("Reconciled %d stale coding operation(s) for workspace=%s", len(rows), workspace_id)
    return len(rows)


async def handoff(db, user, conversation_id, workspace_id, generation):
    workspace, repo = await service.workspace_access(db, user, conversation_id, lock=True)
    if workspace.id != workspace_id or workspace.ownership_generation != generation:
        raise HTTPException(409, 'Workspace ownership changed. Reload before continuing.')
    if await reconcile_stale_operations(db, workspace.id):
        # The helper committed and released the row lock; reacquire and revalidate.
        workspace, repo = await service.workspace_access(db, user, conversation_id, lock=True)
    pending = await db.scalar(select(CodingOperation.id).where(CodingOperation.workspace_id == workspace.id,
                              CodingOperation.status.in_(['pending', 'running'])).limit(1))
    if pending:
        raise HTTPException(409, 'A workspace operation is still pending or running. Finish or stop it before handing off.')
    source = await service.owned_conversation(db, user, conversation_id)
    workspace.status = 'transferring'
    await db.commit()
    try:
        if workspace.execution_kind == 'local':
            from app.domains.coding.local import dispatch
            idle = await dispatch(db, workspace, {'operation': 'handoff_check'})
            if idle.get('status') != 'idle' or idle.get('error'):
                raise HTTPException(409, idle.get('error') or 'The desktop could not confirm an idle workspace.')
        else:
            jobs = await service.executor('GET', f'/workspaces/{workspace.id}/jobs')
            if not isinstance(jobs.get('jobs'), list):
                raise HTTPException(409, 'Workspace job state is unavailable. Reconcile jobs before handoff.')
            if any(job.get('state') in {'running', 'queued'} for job in jobs['jobs']):
                raise HTTPException(409, 'Stop or finish managed jobs before handing off this workspace.')
        current = await db.scalar(select(CodingWorkspace).where(CodingWorkspace.id == workspace.id).with_for_update().execution_options(populate_existing=True))
        if current.status != 'transferring' or current.conversation_id != conversation_id:
            raise HTTPException(409, 'Workspace ownership changed during handoff.')
        # Revalidate the current actor, agent and repository before committing.
        await db.refresh(user)
        if not user.is_active:
            raise HTTPException(403, 'User access was revoked.')
        await service.workspace_access(db, user, conversation_id, statuses=('transferring',))
        target = Conversation(id=uuid.uuid4(), user_id=user.id, tenant_id=user.tenant_id, project_id=source.project_id,
                              folder_id=source.folder_id, entry_agent=workspace.agent_slug,
                              title=((source.title or 'Coding workspace') + ' (continued)')[:255])
        db.add(target)
        await db.flush()
        current.conversation_id = target.id
        current.ownership_generation += 1
        current.status = 'ready'
        db.add(CodingOperation(tenant_id=user.tenant_id, workspace_id=workspace.id, operation='handoff', status='completed',
               detail='Continue in a new conversation; files and workspace baseline retained.', result={
                   'from_conversation_id': str(conversation_id), 'to_conversation_id': str(target.id),
                   'ownership_generation': current.ownership_generation, 'executed': False,
               }))
        await db.commit()
        return {'conversation_id': str(target.id), 'workspace_id': str(current.id), 'ownership_generation': current.ownership_generation}
    except BaseException:
        await db.rollback()
        current = await db.scalar(select(CodingWorkspace).where(CodingWorkspace.id == workspace_id).with_for_update())
        if current and current.conversation_id == conversation_id and current.status == 'transferring':
            current.status = 'ready'
            await db.commit()
        raise
