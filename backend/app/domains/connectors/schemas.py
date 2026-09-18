from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator

_CONNECTOR_CONFIG_STRING_KEYS: dict[str, tuple[str, ...]] = {
    "jira": ("project_key",),
    "slack": ("team_id",),
    "snowflake": ("role", "warehouse", "database", "schema"),
}


def _validate_connector_config(connector_type: str, config: dict[str, Any] | None) -> dict[str, Any] | None:
    for key in _CONNECTOR_CONFIG_STRING_KEYS.get(connector_type, ()):
        value = (config or {}).get(key)
        if value is not None and not isinstance(value, str):
            raise ValueError(f"config.{key} must be a string, got {type(value).__name__}")
    return config


class SecretCreate(BaseModel):
    slug: str
    name: str
    secret_type: str
    credentials: dict[str, Any]


class SecretUpdate(BaseModel):
    """Partial update. `credentials`, if provided, is merged into the existing
    stored dict (only the keys present are overwritten) - lets an admin rotate
    a single field like api_token without resubmitting everything."""
    name: str | None = None
    credentials: dict[str, Any] | None = None


class SecretOut(BaseModel):
    """List/summary view - non-sensitive credential fields only, never raw ciphertext."""
    id: UUID
    slug: str
    name: str
    secret_type: str
    connector_count: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SecretDetailOut(SecretOut):
    """Single-secret view - includes non-sensitive credential fields for display on edit."""
    non_sensitive_credentials: dict[str, Any] = {}


class ConnectorCreate(BaseModel):
    """
    Connector create schema.

    Connectors reference a Secret for credentials rather than storing their
    own - `secret_id` must point to a Secret whose secret_type matches
    connector_type.
    """
    slug: str
    name: str
    connector_type: str
    secret_id: UUID
    config: dict[str, Any] | None = None

    @field_validator("config")
    @classmethod
    def _check_config(cls, v: dict[str, Any] | None, info) -> dict[str, Any] | None:
        return _validate_connector_config(info.data.get("connector_type", ""), v)


class ConnectorUpdate(BaseModel):
    """Partial update - rename, re-point to a different secret, or change config."""
    name: str | None = None
    secret_id: UUID | None = None
    config: dict[str, Any] | None = None


class ConnectorOut(BaseModel):
    """
    Connector output schema.

    This schema represents the connector data that can be returned to clients,
    including:
    - Connector ID
    - Connector slug
    - Connector name
    - Connector type
    - Connector creation timestamp
    """
    id: UUID
    slug: str
    name: str
    connector_type: str
    secret_id: UUID | None
    secret_name: str | None = None
    config: dict[str, Any] | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ConnectorTestResult(BaseModel):
    """Result of a live credential test -- `validate_credentials` only
    checks required fields are present, this actually calls the provider."""
    ok: bool
    detail: str | None = None
    code: str | None = None
    retryable: bool | None = None


class NotionResource(BaseModel):
    """
    Notion resource schema.
    
    This schema represents a Notion resource (database or page) that can be
    returned to clients, including:
    - Resource ID
    - Resource name
    - Resource type
    - Resource URL
    """
    id: str
    name: str
    type: str
    url: str | None = None


class S3Bucket(BaseModel):
    """
    S3 bucket schema.
    
    This schema represents an S3 bucket that can be returned to clients,
    including:
    - Bucket name
    - Bucket creation date
    """
    name: str
    created_at: datetime | None = None


class GDriveResource(BaseModel):
    """
    Google Drive resource schema.
    
    This schema represents a Google Drive resource (folder or file) that can be
    returned to clients, including:
    - Resource ID
    - Resource name
    - Resource type (folder or file)
    - MIME type
    - Resource URL
    """
    id: str
    name: str
    type: str
    mime_type: str | None = None
    url: str | None = None
