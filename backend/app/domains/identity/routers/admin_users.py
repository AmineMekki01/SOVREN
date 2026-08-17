"""Admin users API."""

import secrets
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminUser, DbSession, PlatformDb
from app.core.config import settings
from app.core.rate_limit import limiter
from app.core.security import create_invite_token, hash_password
from app.models import User
from app.domains.identity.schemas import UserInviteCreate, UserOut, UserRoleUpdate
from app.domains.usage.services.audit import record_audit
from app.integrations.email import send_user_invite

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/users", response_model=list[UserOut])
async def list_users(user: AdminUser, db: DbSession) -> list[UserOut]:
    """
    List all registered users.

    Args:
        user: Admin user
        db: Database session

    Returns:
        List of users
    """
    result = await db.scalars(select(User).order_by(User.email))
    rows = result.all()
    return [UserOut.model_validate(r) for r in rows]


@router.post("/users/invite", response_model=UserOut, status_code=201)
@limiter.limit(lambda: settings.rate_limit_actions)
async def invite_user(request: Request, user: AdminUser, db: DbSession, pdb: PlatformDb, body: UserInviteCreate) -> UserOut:
    """Invite a teammate into this tenant. Creates an inactive user with an
    unusable random password, and emails an invite link that lets them set
    their own password and activate the account (see /auth/accept-invite)."""
    email = str(body.email).lower()
    existing = await pdb.scalar(select(User).where(User.email == email))
    if existing:
        raise HTTPException(status_code=409, detail="A user with this email already exists")

    new_user = User(
        email=email,
        password_hash=hash_password(secrets.token_urlsafe(32)),
        role=body.role,
        is_active=False,
        invited_at=datetime.now(UTC),
    )
    db.add(new_user)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="A user with this email already exists")

    invite_token = create_invite_token(new_user.id)
    invite_url = f"{settings.frontend_base_url.rstrip('/')}/accept-invite?token={invite_token}"
    await send_user_invite(to_email=email, invite_url=invite_url, inviter_email=user.email)

    await record_audit(
        db, actor_email=user.email, actor_user_id=user.id,
        action="user.invite", target_type="user", target_id=email,
        role=body.role,
    )
    await db.commit()
    await db.refresh(new_user)
    return UserOut.model_validate(new_user)


def _get_pending_invitee(db_row: User | None) -> User:
    """Shared guard for resend/cancel: only valid for a user who was
    invited and has never accepted -- an accepted or legacy (never-invited)
    user isn't "an invite" to resend or cancel."""
    if db_row is None:
        raise HTTPException(status_code=404, detail="User not found")
    if db_row.invited_at is None or db_row.invite_accepted_at is not None:
        raise HTTPException(status_code=400, detail="This user has no pending invite")
    return db_row


@router.post("/users/{user_id}/resend-invite", response_model=UserOut)
async def resend_invite(user_id: str, user: AdminUser, db: DbSession) -> UserOut:
    """Re-issue a fresh invite link and reset the 7-day expiry window. The
    previous link keeps working until its own expiry -- invite tokens are
    stateless JWTs, so there's nothing server-side to revoke early."""
    try:
        row = await db.get(User, uuid.UUID(user_id))
    except ValueError:
        row = None
    row = _get_pending_invitee(row)

    row.invited_at = datetime.now(UTC)
    invite_token = create_invite_token(row.id)
    invite_url = f"{settings.frontend_base_url.rstrip('/')}/accept-invite?token={invite_token}"
    await send_user_invite(to_email=row.email, invite_url=invite_url, inviter_email=user.email)

    await record_audit(
        db, actor_email=user.email, actor_user_id=user.id,
        action="user.invite_resend", target_type="user", target_id=str(row.id),
    )
    await db.commit()
    await db.refresh(row)
    return UserOut.model_validate(row)


@router.delete("/users/{user_id}", status_code=204)
async def cancel_invite(user_id: str, user: AdminUser, db: DbSession) -> None:
    """Cancel a pending invite by deleting the row outright. Only allowed
    before acceptance -- the invitee has no conversations, memories, or other
    activity yet, so nothing is lost. An accepted user must be deactivated
    instead (see PATCH /admin/users/{user_id}), never hard-deleted, since
    that would cascade-delete their real conversation/memory history."""
    try:
        row = await db.get(User, uuid.UUID(user_id))
    except ValueError:
        row = None
    row = _get_pending_invitee(row)

    await record_audit(
        db, actor_email=user.email, actor_user_id=user.id,
        action="user.invite_cancel", target_type="user", target_id=row.email,
    )
    await db.delete(row)
    await db.commit()


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(user_id: str, user: AdminUser, db: DbSession, body: UserRoleUpdate) -> UserOut:
    """Change a teammate's role and/or activate/deactivate their account.
    An admin may not deactivate or demote their own account -- that's a
    lockout footgun, not a legitimate use of this endpoint."""
    try:
        row = await db.get(User, uuid.UUID(user_id))
    except ValueError:
        row = None
    if row is None:
        raise HTTPException(status_code=404, detail="User not found")

    if str(row.id) == str(user.id) and (
        (body.is_active is False) or (body.role is not None and body.role != user.role)
    ):
        raise HTTPException(status_code=400, detail="You cannot change your own role or deactivate yourself")

    if body.role is not None and body.role != row.role:
        row.role = body.role
        await record_audit(
            db, actor_email=user.email, actor_user_id=user.id,
            action="user.role_change", target_type="user", target_id=str(row.id),
            new_role=body.role,
        )

    if body.is_active is not None and body.is_active != row.is_active:
        row.is_active = body.is_active
        await record_audit(
            db, actor_email=user.email, actor_user_id=user.id,
            action="user.activate" if body.is_active else "user.deactivate",
            target_type="user", target_id=str(row.id),
        )

    await db.commit()
    await db.refresh(row)
    return UserOut.model_validate(row)
