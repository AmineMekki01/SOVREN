import uuid
from datetime import UTC, datetime

import jwt
from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.core.config import settings as app_settings
from app.core.rate_limit import limiter
from app.core.security import (
    create_access_token,
    decode_invite_token,
    hash_password,
    verify_password,
)
from app.models.tenant import Tenant
from app.models.user import User
from app.schemas.auth import (
    AcceptInviteRequest,
    LoginRequest,
    TokenResponse,
    UserOut,
    UserPreferencesUpdate,
)

router = APIRouter(prefix="/auth", tags=["auth"])


async def _user_out(db, user: User) -> UserOut:
    """Serialise a user together with the name of the workspace they belong to.

    Resolved here rather than via an eager relationship on User: get_current_user
    loads a user on *every* authenticated request, and only these two endpoints
    actually need the tenant, so we keep the extra query off the hot path.
    """
    out = UserOut.model_validate(user)
    if user.tenant_id is not None:
        tenant = await db.get(Tenant, user.tenant_id)
        if tenant is not None:
            out.tenant_name = tenant.name
            out.tenant_slug = tenant.slug
    return out


@router.post("/login", response_model=TokenResponse)
@limiter.limit(lambda: app_settings.rate_limit_login)
async def login(request: Request, body: LoginRequest, db: DbSession) -> TokenResponse:
    """
    Authenticate a user and return an access token.

    Rate-limited by client IP (no user/token exists yet at this point) to
    slow down credential-stuffing/brute-force attempts against a known email.

    Args:
        request: FastAPI request, required by the rate limiter
        body: Login request data
        db: Database session

    Returns:
        TokenResponse with access token and user data

    Raises:
        HTTPException: If email or password is invalid
    """
    user = await db.scalar(select(User).where(User.email == body.email.lower()))
    if (
        user is None
        or not user.is_active
        or not verify_password(body.password, user.password_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    token = create_access_token(user.id, user.role, user.tenant_id)
    return TokenResponse(access_token=token, user=await _user_out(db, user))


@router.post("/accept-invite", response_model=TokenResponse)
async def accept_invite(body: AcceptInviteRequest, db: DbSession) -> TokenResponse:
    """Complete a user invite: verify the invite token, set the real
    password, activate the account, and log the user straight in."""
    try:
        payload = decode_invite_token(body.token)
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid or expired invite link")

    user = await db.get(User, uuid.UUID(payload["sub"]))
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid or expired invite link")
    if user.is_active:
        raise HTTPException(status_code=400, detail="This account is already activated")

    user.password_hash = hash_password(body.password)
    user.is_active = True
    user.invite_accepted_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(user.id, user.role, user.tenant_id)
    return TokenResponse(access_token=token, user=await _user_out(db, user))


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser, db: DbSession) -> UserOut:
    """
    Return the current authenticated user.

    Args:
        user: Current authenticated user

    Returns:
        UserOut with user data
    """
    return await _user_out(db, user)


@router.patch("/me/preferences", response_model=UserOut)
async def update_preferences(
    body: UserPreferencesUpdate, user: CurrentUser, db: DbSession
) -> UserOut:
    """Update account-level preferences (currently just UI language) so they
    follow the user across devices, rather than living in browser storage."""
    user.preferred_language = body.preferred_language
    await db.commit()
    await db.refresh(user)
    return await _user_out(db, user)
