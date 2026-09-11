import uuid
from collections.abc import AsyncIterator
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_access_token, token_was_revoked
from app.db.session import get_db, get_platform_db
from app.models.agent_api_key import AgentApiKey
from app.models.user import User, UserRole

_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AsyncIterator[User]:
    """
    Validate the bearer token and return the authenticated user.
    
    Args:
        credentials: The HTTP authorization credentials
        db: Database session
        
    Returns:
        User object
        
    Raises:
        HTTPException: If authentication fails
    """
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )
    if token_was_revoked(payload.get("iat"), user.tokens_revoked_at):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    resets: list = []
    if user.tenant_id is not None:
        from app.core.tenant_settings_cache import get_tenant_runtime
        from app.core.tracing import reset_tracing_mode, set_tracing_mode

        runtime = await get_tenant_runtime(db, user.tenant_id)
        resets.append((reset_tracing_mode, set_tracing_mode(runtime.tracing_mode)))

    try:
        yield user
    finally:
        for reset, token in reversed(resets):
            try:
                reset(token)
            except Exception:
                pass


CurrentUser = Annotated[User, Depends(get_current_user)]


async def require_admin(user: CurrentUser) -> User:
    """
    Ensure the current user has admin privileges.
    
    Args:
        user: The authenticated user
        
    Returns:
        User object
        
    Raises:
        HTTPException: If user is not an admin
    """
    if user.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    return user


AdminUser = Annotated[User, Depends(require_admin)]


async def require_admin_or_ai_admin(user: CurrentUser) -> User:
    """
    Ensure the current user has admin or AI-admin privileges.

    AI Admin is a scoped role: full access to everything an Admin can do
    except user management and SSO configuration (those two router files
    stay on the stricter `AdminUser`/`require_admin` dependency).
    """
    if user.role not in (UserRole.ADMIN, UserRole.AI_ADMIN):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    return user


AIAdminUser = Annotated[User, Depends(require_admin_or_ai_admin)]


async def require_admin_ai_admin_or_analyst(user: CurrentUser) -> User:
    """Admin, ai_admin, or analyst: the read-only tier for usage/analytics/
    trace endpoints. Analyst never appears in AIAdminUser -- that gate is for
    admin capability, this one is for the subset of that data which is safe
    to expose read-only."""
    if user.role not in (UserRole.ADMIN, UserRole.AI_ADMIN, UserRole.ANALYST):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return user


AnalystUser = Annotated[User, Depends(require_admin_ai_admin_or_analyst)]


async def require_platform_staff(user: CurrentUser) -> User:
    """Ensure the caller works for Sovren, not for a customer.

    Guards platform-level data that belongs to no tenant, inbound access
    requests being the first case. A customer's admin must never see these:
    they are other companies' leads.
    """
    if not user.is_platform_staff:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform staff access required",
        )
    return user


PlatformStaff = Annotated[User, Depends(require_platform_staff)]
DbSession = Annotated[AsyncSession, Depends(get_db)]
PlatformDb = Annotated[AsyncSession, Depends(get_platform_db)]


async def get_api_key(request: Request) -> AgentApiKey:
    """Validate the bearer API key and return the key record.

    The middleware already looked up the key and stored it in scope state;
    this dependency just reads it back. If the key wasn't found (or the
    request used a JWT instead), reject with 401.
    """
    key = request.scope.get("state", {}).get("api_key")
    if key is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Valid API key required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return key


ApiKeyDep = Annotated[AgentApiKey, Depends(get_api_key)]


async def get_user_or_api_key(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: DbSession,
) -> User | AgentApiKey:
    """Accept either a user JWT (chat UI) or a tenant API key (gateway callers).

    The middleware stashes a resolved key in scope state for sovren_sk_ tokens;
    when it's absent we fall through to the normal JWT path. Used by endpoints
    both audiences legitimately hit, like document downloads.
    """
    api_key = request.scope.get("state", {}).get("api_key")
    if api_key is not None:
        return api_key

    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = await db.get(User, user_id)
    if user is None or not user.is_active or token_was_revoked(payload.get("iat"), user.tokens_revoked_at):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


UserOrApiKey = Annotated[User | AgentApiKey, Depends(get_user_or_api_key)]
