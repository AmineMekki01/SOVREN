import uuid
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from app.core.config import settings

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 15
REFRESH_TOKEN_EXPIRE_DAYS = 7
INVITE_TOKEN_EXPIRE_DAYS = 7
WORKFLOW_TEST_RUN_CONTINUATION_EXPIRE_HOURS = 1

_password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """
    Hash a plaintext password using Argon2.
    
    Args:
        password: The plaintext password to hash
        
    Returns:
        The hashed password
    """
    return _password_hash.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    """
    Verify a plaintext password against a stored hash.
    
    Args:
        plain: The plaintext password to verify
        hashed: The stored hash to verify against
        
    Returns:
        True if the password matches, False otherwise
    """
    return _password_hash.verify(plain, hashed)


def create_access_token(
    user_id: uuid.UUID, role: str, tenant_id: uuid.UUID | None = None
) -> str:
    """
    Create a JWT access token for a user.

    Args:
        user_id: The user ID
        role: The user role
        tenant_id: The user's tenant ID (added as a signed claim used to scope
            the request to the tenant before any DB lookup)

    Returns:
        The JWT access token
    """
    payload = {
        "sub": str(user_id),
        "role": role,
        "exp": datetime.now(UTC) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
        "iat": datetime.now(UTC),
    }
    if tenant_id is not None:
        payload["tenant_id"] = str(tenant_id)
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def create_refresh_token(user_id: uuid.UUID, session_id: str, version: int) -> str:
    """Mint the long-lived half of the pair.

    Carries no role or tenant claim: it can only be exchanged for an access
    token, and that exchange re-reads authorization from the database, so a
    role change lands on the next refresh instead of a week later. `sid` is
    the session row this token belongs to, and `version` is that session's
    rotation counter -- together they make rotation per-session, so a
    replayed token only kills the one session it was stolen from, not every
    session the user has on every device.
    """
    payload = {
        "sub": str(user_id),
        "typ": "refresh",
        "sid": session_id,
        "version": version,
        "exp": datetime.now(UTC) + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS),
        "iat": datetime.now(UTC),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def decode_refresh_token(token: str) -> dict:
    """Raises jwt.PyJWTError unless this is a well-formed, unexpired token
    that was minted as a refresh token. Both types share a signing secret,
    so the typ check is the whole boundary between them."""
    payload = jwt.decode(token, settings.jwt_secret, algorithms=[ALGORITHM])
    if payload.get("typ") != "refresh":
        raise jwt.InvalidTokenError("not a refresh token")
    return payload


def token_was_revoked(issued_at: int | None, tokens_revoked_at: datetime | None) -> bool:
    """True if a token predates (or was issued in the same second as) the
    user's last logout, i.e. it must be rejected even though it's not
    expired and the signature is valid.

    Access tokens are stateless (no session store, no per-token jti), so the
    only way to invalidate one before its 24h expiry is to compare its `iat`
    against a per-user cutoff set at logout -- this necessarily invalidates
    every token issued before that moment, not just the one being logged out
    from (logout-everywhere, not logout-this-device).

    `iat` is a JWT-spec integer Unix timestamp with 1-second resolution, so a
    token issued in the same wall-clock second as a logout call (including,
    typically, the very token used to call it) can't be ordered relative to
    it precisely -- comparing at second resolution (`<=` on the floored
    second) deliberately treats that whole second as "before", which is what
    makes the calling token's own immediate self-revocation reliable. The
    trade-off: logging in and out within the same second can make the new
    token look revoked too; a fast retry after the second rolls over clears
    it.
    """
    if tokens_revoked_at is None or issued_at is None:
        return False
    # Written in UTC at logout but read back naive by SQLite; treating naive
    # as UTC keeps the cutoff correct -- otherwise the timestamp assumes
    # local time and shifts by the host TZ offset, silently un-revoking tokens.
    if tokens_revoked_at.tzinfo is None:
        tokens_revoked_at = tokens_revoked_at.replace(tzinfo=UTC)
    return issued_at <= int(tokens_revoked_at.timestamp())


def decode_access_token(token: str) -> dict:
    """
    Decode and verify a JWT access token.

    Args:
        token: The JWT access token to decode

    Returns:
        The decoded token payload
    """
    payload = jwt.decode(token, settings.jwt_secret, algorithms=[ALGORITHM])
    if payload.get("typ") == "refresh":
        raise jwt.InvalidTokenError("refresh token is not valid for access")
    return payload


def create_invite_token(user_id: uuid.UUID) -> str:
    """Create a short-lived, single-purpose token for the "set your password
    and activate your account" step of a user invite. Deliberately not a
    login token: it carries no role/tenant_id claim, so it can never
    authenticate a session even if the purpose check below were bypassed.
    """
    payload = {
        "sub": str(user_id),
        "purpose": "invite",
        "exp": datetime.now(UTC) + timedelta(days=INVITE_TOKEN_EXPIRE_DAYS),
        "iat": datetime.now(UTC),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def decode_invite_token(token: str) -> dict:
    """Decode and verify an invite token, rejecting anything without the
    invite purpose claim, including a validly-signed login token, since
    both are JWTs signed with the same secret and only the claim tells them
    apart.
    """
    payload = jwt.decode(token, settings.jwt_secret, algorithms=[ALGORITHM])
    if payload.get("purpose") != "invite":
        raise jwt.InvalidTokenError("not an invite token")
    return payload


def create_workflow_test_run_continuation_token(
    variables: dict, skipped_node_ids: list[str], paused_at_node_id: str,
) -> str:
    """Create a short-lived token carrying a paused test-run's resume state.
    Test-runs are explicitly never persisted to the DB (see
    WorkflowTestRunResult's docstring) -- this is the client-held
    equivalent of a WorkflowPausedRun row, scoped to one editor session
    rather than a real conversation.
    """
    payload = {
        "purpose": "workflow_test_run_continue",
        "variables": variables,
        "skipped_node_ids": skipped_node_ids,
        "paused_at_node_id": paused_at_node_id,
        "exp": datetime.now(UTC) + timedelta(hours=WORKFLOW_TEST_RUN_CONTINUATION_EXPIRE_HOURS),
        "iat": datetime.now(UTC),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def decode_workflow_test_run_continuation_token(token: str) -> dict:
    """Decode and verify a workflow test-run continuation token, rejecting
    anything without the matching purpose claim."""
    payload = jwt.decode(token, settings.jwt_secret, algorithms=[ALGORITHM])
    if payload.get("purpose") != "workflow_test_run_continue":
        raise jwt.InvalidTokenError("not a workflow test-run continuation token")
    return payload
