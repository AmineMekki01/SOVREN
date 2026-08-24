import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field

from app.core.security import INVITE_TOKEN_EXPIRE_DAYS


class LoginRequest(BaseModel):
    """
    Login request schema.

    This schema represents the login request data that can be sent
    by clients, including:
    - User email
    - User password
    """
    email: EmailStr
    password: str


class LoginResolveRequest(BaseModel):
    email: EmailStr


class LoginResolveResponse(BaseModel):
    method: Literal["sso", "password"]
    sso_login_url: str | None = None


class UserOut(BaseModel):
    """
    User output schema.
    """
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    first_name: str | None
    last_name: str | None
    occupation: str | None
    role: str
    is_platform_staff: bool = False
    is_active: bool = True
    invited_at: datetime | None = None
    invite_accepted_at: datetime | None = None
    preferred_language: str = "fr"
    tenant_name: str | None = None
    tenant_slug: str | None = None
    created_at: datetime

    @computed_field
    @property
    def invite_status(self) -> Literal["pending", "expired"] | None:
        """None means either never invited (legacy/seed user) or the invite
        was already accepted -- is_active alone can't tell "never accepted"
        apart from "accepted, then later deactivated by an admin"."""
        if self.invited_at is None or self.invite_accepted_at is not None:
            return None
        invited_at = self.invited_at
        if invited_at.tzinfo is None:
            invited_at = invited_at.replace(tzinfo=UTC)
        expiry = invited_at + timedelta(days=INVITE_TOKEN_EXPIRE_DAYS)
        return "pending" if datetime.now(UTC) < expiry else "expired"


class UserPreferencesUpdate(BaseModel):
    preferred_language: Literal["fr", "en"]


class UserInviteCreate(BaseModel):
    """Body for inviting a new teammate into the current tenant."""
    email: EmailStr
    role: Literal["user", "admin", "ai_admin", "analyst"] = "user"


class UserRoleUpdate(BaseModel):
    """Body for changing an existing teammate's role or active state."""
    role: Literal["user", "admin", "ai_admin", "analyst"] | None = None
    is_active: bool | None = None


class AcceptInviteRequest(BaseModel):
    """Body for completing an invite: set a password, activate the account."""
    token: str
    password: str = Field(min_length=8)


class SSOExchangeRequest(BaseModel):
    """Body for redeeming the short-lived code from an SSO callback redirect
    for the real access token -- see sso_callback's docstring."""
    code: str


class WsTicketOut(BaseModel):
    """A short-lived, single-use credential for opening the deep-research
    WebSocket connection without putting the real bearer token in the
    connect URL -- see create_ws_ticket's docstring."""
    ticket: str


class TokenResponse(BaseModel):
    """
    Token response schema.
    
    This schema represents the token response data that can be returned to clients,
    including:
    - Access token
    - Token type
    - User data
    """
    access_token: str
    token_type: str = "bearer"
    user: UserOut


from pydantic import BaseModel


class SSOSettingsOut(BaseModel):
    provider_name: str
    client_id: str
    client_secret_set: bool
    issuer_url: str
    enabled: bool


class SSOSettingsUpdate(BaseModel):
    provider_name: str
    client_id: str
    client_secret: str | None = None
    issuer_url: str
    enabled: bool


class SSOTestRequest(BaseModel):
    issuer_url: str


class SSOTestResult(BaseModel):
    ok: bool
    authorization_endpoint: str | None = None
    token_endpoint: str | None = None
    jwks_uri: str | None = None
