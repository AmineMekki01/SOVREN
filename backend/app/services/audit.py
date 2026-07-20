"""Audit log: an immutable record of sensitive admin actions, for security review."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog


async def record_audit(
    session: AsyncSession,
    *,
    actor_email: str,
    actor_user_id: uuid.UUID | None,
    action: str,
    target_type: str,
    target_id: str | None = None,
    **extra: Any,
) -> AuditLog:
    """Record a sensitive admin action for later security review.

    tenant_id is left unset -- the session's before_flush auto-stamp
    (app/db/session.py) fills it in from the request's tenant context, same
    as every other tenant-owned row. Caller is responsible for committing;
    this only adds and flushes, so it can be called from inside a larger
    request transaction without ending it early.
    """
    entry = AuditLog(
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action=action,
        target_type=target_type,
        target_id=target_id,
        extra=extra or None,
    )
    session.add(entry)
    await session.flush()
    return entry
