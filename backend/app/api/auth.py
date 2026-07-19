from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.core.security import create_access_token, verify_password
from app.models.tenant import Tenant
from app.models.user import User
from app.schemas.auth import LoginRequest, TokenResponse, UserOut, UserPreferencesUpdate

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
async def login(body: LoginRequest, db: DbSession) -> TokenResponse:
    """
    Authenticate a user and return an access token.
    
    Args:
        body: Login request data
        db: Database session
        
    Returns:
        TokenResponse with access token and user data
        
    Raises:
        HTTPException: If email or password is invalid
    """
    user = await db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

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
