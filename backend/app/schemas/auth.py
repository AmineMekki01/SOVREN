import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr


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
    preferred_language: str = "fr"
    tenant_name: str | None = None
    tenant_slug: str | None = None
    created_at: datetime


class UserPreferencesUpdate(BaseModel):
    preferred_language: Literal["fr", "en"]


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
