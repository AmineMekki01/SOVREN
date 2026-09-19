import logging
import secrets
import uuid
from datetime import UTC, datetime
from urllib.parse import urlsplit

import jwt
from authlib.common.security import generate_token
from authlib.integrations.httpx_client import AsyncOAuth2Client
from authlib.jose import jwt as oidc_jwt
from authlib.oidc.core import CodeIDToken
from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy import update as sqlalchemy_update

from app.api.deps import CurrentUser, DbSession, PlatformDb
from app.core.config import settings as app_settings
from app.core.public_https import PublicHTTPSAsyncTransport
from app.core.rate_limit import limiter
from app.core.redis_state import pop_exchange_code, pop_sso_state, store_exchange_code, store_sso_state
from app.core.security import (
    create_refresh_token,
    decode_refresh_token,
    create_access_token,
    decode_access_token,
    decode_invite_token,
    hash_password,
    token_was_revoked,
    verify_password,
)
from app.models.tenant import Tenant
from app.models.tenant_sso_config import TenantSSOConfig
from app.models.user import User
from app.models.session import Session
from app.domains.identity.sso import decrypt_client_secret, fetch_discovery_document, fetch_jwks
from app.domains.identity.cookies import (
    REFRESH_COOKIE_NAME,
    clear_refresh_cookie,
    set_refresh_cookie,
)
from app.domains.identity.schemas import (
    AcceptInviteRequest,
    LoginRequest,
    LoginResolveRequest,
    LoginResolveResponse,
    SSOExchangeRequest,
    TokenResponse,
    UserOut,
    UserPreferencesUpdate,
    WsTicketOut,
)

_EXCHANGE_CODE_TTL_SECONDS = 60

router = APIRouter(prefix="/auth", tags=["auth"])

logger = logging.getLogger(__name__)

_DUMMY_PASSWORD_HASH = hash_password("not-a-real-password-timing-safety-only")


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


async def _create_session(db, user: User, response: Response) -> str:
    """Create a new session row for this login and set the refresh cookie.

    Each login (password, SSO, invite-accept) gets its own session with its
    own rotation chain, so logging in on a new device doesn't invalidate
    sessions on other devices.
    """
    session_id = secrets.token_urlsafe(32)
    session = Session(id=session_id, user_id=user.id, refresh_token_version=0)
    db.add(session)
    await db.commit()
    await db.refresh(session)
    set_refresh_cookie(response, create_refresh_token(user.id, session_id, session.refresh_token_version))
    return session_id


@router.post("/login/resolve", response_model=LoginResolveResponse)
@limiter.limit(lambda: app_settings.rate_limit_login)
async def resolve_login_method(
    request: Request, body: LoginResolveRequest, db: PlatformDb,
) -> LoginResolveResponse:
    """Whether this email should be redirected to SSO or shown a password
    field. Never reveals whether the email is registered at all -- an
    unknown email gets the same "password" response as a real one with SSO
    disabled, matching how /auth/login itself never distinguishes "wrong
    password" from "no such user".

    Uses PlatformDb, not DbSession: which tenant this email belongs to is
    the very thing being resolved, so this must look across all tenants by
    design -- same as sso_login/sso_callback below. DbSession would
    currently still work here too (no tenant in context pre-login means
    get_db never switches to the RLS-scoped role), but only because the
    app's DB user happens to be a superuser in this environment; that's an
    accident of local setup; not something a security-relevant query
    should depend on. PlatformDb makes the cross-tenant read deliberate
    instead."""
    user = await db.scalar(select(User).where(User.email == body.email.lower()))
    if user is not None and user.tenant_id is not None:
        sso_config = await db.scalar(
            select(TenantSSOConfig).where(TenantSSOConfig.tenant_id == user.tenant_id)
        )
        if sso_config is not None and sso_config.enabled:
            tenant = await db.get(Tenant, user.tenant_id)
            if tenant is not None:
                return LoginResolveResponse(
                    method="sso", sso_login_url=f"/api/auth/sso/{tenant.slug}/login",
                )

    return LoginResolveResponse(method="password")


@router.post("/login", response_model=TokenResponse)
@limiter.limit(lambda: app_settings.rate_limit_login)
async def login(
    request: Request, response: Response, body: LoginRequest, db: PlatformDb
) -> TokenResponse:
    """
    Authenticate a user and return an access token.

    Rate-limited by client IP (no user/token exists yet at this point) to
    slow down credential-stuffing/brute-force attempts against a known email.

    Uses PlatformDb, not DbSession, for the same reason as
    resolve_login_method above: which tenant this email belongs to is the
    very thing being resolved, so the lookup must cross tenants by design
    rather than accidentally working because the app's DB role happens to
    bypass RLS.

    Args:
        request: FastAPI request, required by the rate limiter
        body: Login request data
        db: Database session

    Returns:
        TokenResponse with access token and user data

    Raises:
        HTTPException: If email or password is invalid

    Always runs verify_password, even when no user matches -- against a
    fixed dummy hash in that case, so response time doesn't leak whether
    the email is registered. `or` short-circuiting `not verify_password(...)`
    behind `user is None` would make Argon2's ~tens-of-ms cost run only for
    real accounts, a remotely measurable timing side-channel that defeats
    the anti-enumeration intent documented on resolve_login_method above.
    """
    user = await db.scalar(select(User).where(User.email == body.email.lower()))
    password_hash = user.password_hash if user is not None else _DUMMY_PASSWORD_HASH
    password_ok = verify_password(body.password, password_hash)
    if user is None or not user.is_active or not password_ok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    await _create_session(db, user, response)
    token = create_access_token(user.id, user.role, user.tenant_id)
    return TokenResponse(access_token=token, user=await _user_out(db, user))


def _sso_callback_url(tenant_slug: str) -> str:
    """The fixed redirect_uri registered with the IdP for this tenant.
    Must exactly match what's configured on the IdP's side."""
    return f"{app_settings.frontend_base_url.rstrip('/')}/api/auth/sso/{tenant_slug}/callback"


@router.get("/sso/{tenant_slug}/login")
@limiter.limit(lambda: app_settings.rate_limit_login)
async def sso_login(request: Request, tenant_slug: str, db: PlatformDb):
    """Uses PlatformDb -- see resolve_login_method's docstring. Which
    tenant this is happens by tenant_slug in the URL, before login."""
    tenant = await db.scalar(select(Tenant).where(Tenant.slug == tenant_slug))
    if tenant is None:
        raise HTTPException(status_code=404, detail="Unknown tenant")

    sso_config = await db.scalar(
        select(TenantSSOConfig).where(TenantSSOConfig.tenant_id == tenant.id)
    )
    if sso_config is None or not sso_config.enabled:
        raise HTTPException(status_code=404, detail="SSO not enabled for this tenant")

    discovery = await fetch_discovery_document(sso_config.issuer_url)
    if discovery is None:
        raise HTTPException(status_code=503, detail="Identity provider is unreachable")

    client_secret = (
        decrypt_client_secret(sso_config.client_secret_encrypted)
        if sso_config.client_secret_encrypted else ""
    )
    oauth_client = AsyncOAuth2Client(
        client_id=sso_config.client_id,
        client_secret=client_secret,
        redirect_uri=_sso_callback_url(tenant_slug),
        code_challenge_method="S256",
    )
    nonce = generate_token()
    code_verifier = generate_token(48)
    authorization_url, state = oauth_client.create_authorization_url(
        discovery["authorization_endpoint"],
        scope="openid email profile",
        nonce=nonce,
        code_verifier=code_verifier,
    )

    await store_sso_state(state, nonce=nonce, code_verifier=code_verifier, tenant_slug=tenant_slug)

    return RedirectResponse(authorization_url)


@router.get("/sso/{tenant_slug}/callback")
@limiter.limit(lambda: app_settings.rate_limit_login)
async def sso_callback(request: Request, tenant_slug: str, state: str, code: str, db: PlatformDb):
    """Uses PlatformDb, see resolve_login_method's docstring.

    Redirects with a short-lived, single-use exchange code rather than the
    real access token: this whole request is a 302 to a frontend URL, which
    means the token would otherwise sit in plain sight in any reverse
    proxy/CDN/APM access log that records full request URLs, for its entire
    24h lifetime. The frontend immediately redeems the code via
    POST /auth/sso/exchange (see below), only that low-value, one-time
    code is ever exposed to a URL logger.
    """
    login_page = f"{app_settings.frontend_base_url.rstrip('/')}/login"

    stored = await pop_sso_state(state)
    if stored is None or stored["tenant_slug"] != tenant_slug:
        return RedirectResponse(f"{login_page}?error=sso_session_expired")

    tenant = await db.scalar(select(Tenant).where(Tenant.slug == tenant_slug))
    sso_config = (
        await db.scalar(select(TenantSSOConfig).where(TenantSSOConfig.tenant_id == tenant.id))
        if tenant is not None else None
    )
    if tenant is None or sso_config is None or not sso_config.enabled:
        return RedirectResponse(f"{login_page}?error=sso_not_configured")

    discovery = await fetch_discovery_document(sso_config.issuer_url)
    if discovery is None:
        return RedirectResponse(f"{login_page}?error=sso_provider_unreachable")

    client_secret = (
        decrypt_client_secret(sso_config.client_secret_encrypted)
        if sso_config.client_secret_encrypted else ""
    )
    try:
        issuer_hostname = urlsplit(discovery["issuer"]).hostname
        assert issuer_hostname is not None
        async with AsyncOAuth2Client(
            client_id=sso_config.client_id,
            client_secret=client_secret,
            redirect_uri=_sso_callback_url(tenant_slug),
            timeout=8.0,
            follow_redirects=False,
            transport=PublicHTTPSAsyncTransport(issuer_hostname),
        ) as oauth_client:
            token = await oauth_client.fetch_token(
                discovery["token_endpoint"],
                authorization_response=f"{_sso_callback_url(tenant_slug)}?state={state}&code={code}",
                code_verifier=stored["code_verifier"],
            )
    except Exception:
        return RedirectResponse(f"{login_page}?error=sso_token_exchange_failed")

    try:
        jwks = await fetch_jwks(discovery["issuer"], discovery["jwks_uri"])
        if jwks is None:
            raise ValueError("JWKS unavailable")
        claims = oidc_jwt.decode(token["id_token"], jwks["keys"], claims_cls=CodeIDToken)
        claims.validate(leeway=10)
        if claims["iss"] != discovery["issuer"]:
            raise ValueError("issuer mismatch")
        audience = claims["aud"]
        if not (
            audience == sso_config.client_id
            or (isinstance(audience, list) and sso_config.client_id in audience)
        ):
            raise ValueError("audience mismatch")
        if claims.get("nonce") != stored["nonce"]:
            raise ValueError("nonce mismatch")
    except Exception:
        return RedirectResponse(f"{login_page}?error=sso_invalid_token")

    email = claims.get("email")
    if not email:
        return RedirectResponse(f"{login_page}?error=sso_no_email_claim")

    user = await db.scalar(
        select(User).where(User.email == email.lower(), User.tenant_id == tenant.id)
    )
    if user is None or not user.is_active:
        return RedirectResponse(f"{login_page}?error=sso_no_account")

    access_token = create_access_token(user.id, user.role, user.tenant_id)
    exchange_code = secrets.token_urlsafe(32)
    await store_exchange_code(exchange_code, access_token, ttl_seconds=_EXCHANGE_CODE_TTL_SECONDS)
    return RedirectResponse(
        f"{app_settings.frontend_base_url.rstrip('/')}/sso-callback?code={exchange_code}"
    )


@router.post("/accept-invite", response_model=TokenResponse)
@limiter.limit(lambda: app_settings.rate_limit_login)
async def accept_invite(
    request: Request, response: Response, body: AcceptInviteRequest, db: PlatformDb
) -> TokenResponse:
    """Complete a user invite: verify the invite token, set the real
    password, activate the account, and log the user straight in.

    Uses PlatformDb like login/resolve_login_method: the invite token is
    the only thing authenticating this request, and no tenant is in
    context yet when it's looked up by user id."""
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

    await _create_session(db, user, response)
    token = create_access_token(user.id, user.role, user.tenant_id)
    return TokenResponse(access_token=token, user=await _user_out(db, user))


@router.post("/sso/exchange", response_model=TokenResponse)
async def sso_exchange(
    response: Response, body: SSOExchangeRequest, db: PlatformDb
) -> TokenResponse:
    """Redeem the one-time code from an SSO callback redirect for the real
    access token -- see sso_callback's docstring for why the redirect never
    carries the token itself. Uses PlatformDb like login: no tenant is in
    context yet, and this must work regardless of which tenant the code's
    underlying token belongs to.
    """
    access_token = await pop_exchange_code(body.code)
    if access_token is None:
        raise HTTPException(status_code=401, detail="Invalid or expired login link")

    try:
        payload = decode_access_token(access_token)
        user = await db.get(User, uuid.UUID(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        user = None
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid or expired login link")
    if token_was_revoked(payload.get("iat"), user.tokens_revoked_at):
        raise HTTPException(status_code=401, detail="Invalid or expired login link")

    await _create_session(db, user, response)
    return TokenResponse(access_token=access_token, user=await _user_out(db, user))


# Long enough to cover two tabs (or a StrictMode double-mount) waking on the
# same cookie, short enough that a stolen cookie used any later than the
# rotation it lost to is still caught.
_ROTATION_GRACE_SECONDS = 15


def _within_rotation_grace(version: int, session: Session) -> bool:
    """Whether a cookie exactly one rotation behind lost a race rather than
    being replayed. Anything further behind is never a race."""
    rotated_at = session.refresh_token_rotated_at
    if version != session.refresh_token_version - 1 or rotated_at is None:
        return False
    if rotated_at.tzinfo is None:  # SQLite hands back naive datetimes
        rotated_at = rotated_at.replace(tzinfo=UTC)
    return (datetime.now(UTC) - rotated_at).total_seconds() < _ROTATION_GRACE_SECONDS


@router.post("/refresh", response_model=TokenResponse)
async def refresh(request: Request, response: Response, db: PlatformDb) -> TokenResponse:
    """Exchange the refresh cookie for a new access token, rotating the cookie.

    Rotation is per-session: the token carries a `sid` identifying which
    session row it belongs to, and the version check is against that
    session's counter, not a global per-user one. A replayed token only
    revokes the one session it was stolen from, not every session the user
    has on every device.

    The exception is _ROTATION_GRACE_SECONDS after a rotation. The cookie
    jar is shared by every tab in one browser context, so two tabs waking
    together both send the value they read before either rotation landed,
    and the loser looks exactly like a replay. Punishing that logs the
    user out for opening a second tab, so a token one version behind a
    rotation that just happened is served without rotating again.
    """
    raw = request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw:
        raise HTTPException(status_code=401, detail="Not authenticated")
    payload = None
    try:
        payload = decode_refresh_token(raw)
        user = await db.get(User, uuid.UUID(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        user = None
    if user is None or not user.is_active or payload is None:
        clear_refresh_cookie(response)
        raise HTTPException(status_code=401, detail="Not authenticated")

    if token_was_revoked(payload.get("iat"), user.tokens_revoked_at):
        clear_refresh_cookie(response)
        raise HTTPException(status_code=401, detail="Not authenticated")

    session = await db.get(Session, payload.get("sid"))
    if session is None or session.user_id != user.id or session.revoked_at is not None:
        clear_refresh_cookie(response)
        raise HTTPException(status_code=401, detail="Not authenticated")

    if payload["version"] != session.refresh_token_version:
        if _within_rotation_grace(payload["version"], session):
            return TokenResponse(
                access_token=create_access_token(user.id, user.role, user.tenant_id),
                user=await _user_out(db, user),
            )
        session.revoked_at = datetime.now(UTC)
        await db.commit()
        clear_refresh_cookie(response)
        logger.warning(
            "Refresh token replay for user=%s session=%s; revoked this session",
            user.id, session.id,
        )
        raise HTTPException(status_code=401, detail="Not authenticated")

    session.refresh_token_version += 1
    session.refresh_token_rotated_at = datetime.now(UTC)
    await db.commit()
    set_refresh_cookie(
        response, create_refresh_token(user.id, session.id, session.refresh_token_version)
    )
    return TokenResponse(
        access_token=create_access_token(user.id, user.role, user.tenant_id),
        user=await _user_out(db, user),
    )


@router.post("/ws-ticket", response_model=WsTicketOut)
async def create_ws_ticket(user: CurrentUser) -> WsTicketOut:
    """Mint a short-lived, single-use ticket for opening the deep-research
    WebSocket connection. Browsers can't attach an Authorization header to a
    WebSocket handshake, so that connection has always needed its token in
    the URL, but the URL is on the wire (and in proxy/CDN logs) for
    connections that can stay open far longer than this ticket's TTL, and
    that used to be the real 24h bearer token. Now the connect URL only ever
    carries this one-time ticket; _authenticate_ws (chat/routers/ws.py)
    redeems it server-side for the real token before it does anything else.
    """
    ticket = secrets.token_urlsafe(32)
    fresh_token = create_access_token(user.id, user.role, user.tenant_id)
    await store_exchange_code(ticket, fresh_token, ttl_seconds=_EXCHANGE_CODE_TTL_SECONDS)
    return WsTicketOut(ticket=ticket)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response, user: CurrentUser, db: DbSession) -> None:
    """Revoke every access token issued to this user before now, not just
    the one used to call this endpoint. Access tokens are stateless and
    carry no per-token identifier, so a single per-user cutoff (compared
    against each token's `iat` in get_current_user/_authenticate_ws) is the
    only way to invalidate them early -- logging out kills every session on
    every device, not just this one."""
    user.tokens_revoked_at = datetime.now(UTC)
    await db.execute(
        sqlalchemy_update(Session)
        .where(Session.user_id == user.id, Session.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    await db.commit()
    clear_refresh_cookie(response)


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
