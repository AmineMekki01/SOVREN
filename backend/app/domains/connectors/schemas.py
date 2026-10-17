import ipaddress
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from app.core.public_https import UnsafeEndpointError, validate_public_https_url

_CONNECTOR_CONFIG_STRING_KEYS: dict[str, tuple[str, ...]] = {
    "jira": ("project_key",),
    "slack": ("team_id",),
    "snowflake": ("role", "warehouse", "database", "schema"),
}

MCP_CONFIG_KEYS = frozenset({"url", "enabled", "auth_type"})
MCP_AUTH_TYPES = frozenset({"bearer", "none"})


def normalize_mcp_connector_config(config: dict[str, Any] | None) -> dict[str, Any]:
    """Validate and normalize an MCP connector config.

    The only accepted keys are ``url`` (a public HTTPS endpoint on port 443,
    no credentials, query, or fragment), ``enabled`` (strict boolean,
    default True), and ``auth_type`` (``bearer`` or ``none``, default
    ``bearer``). Any other key is rejected so nothing sensitive can be
    smuggled into the returned config.

    Raises:
        ValueError: If the config shape or endpoint is invalid.
    """
    config = config or {}
    extra = set(config) - MCP_CONFIG_KEYS
    if extra:
        raise ValueError(f"config contains unsupported key(s): {', '.join(sorted(extra))}")
    url = config.get("url")
    if not isinstance(url, str) or not url.strip():
        raise ValueError("config.url must be a non-empty string")
    url = url.strip()
    try:
        hostname = validate_public_https_url(url)
    except UnsafeEndpointError as exc:
        raise ValueError("config.url must be a public HTTPS endpoint on port 443") from exc
    # Literal IPs and localhost-style names never pass the public-address
    # check, so reject them here for a clear error instead of a DNS failure.
    try:
        ipaddress.ip_address(hostname)
        is_ip_literal = True
    except ValueError:
        is_ip_literal = False
    if is_ip_literal or hostname == "localhost" or hostname.endswith((".localhost", ".local", ".internal")):
        raise ValueError("config.url must use a public DNS hostname, not an IP address or local name")
    if urlsplit(url).query or urlsplit(url).fragment:
        raise ValueError("config.url must not contain a query string or fragment")
    enabled = config.get("enabled", True)
    if not isinstance(enabled, bool):
        raise ValueError("config.enabled must be a boolean")
    auth_type = config.get("auth_type", "bearer")
    if not isinstance(auth_type, str) or auth_type not in MCP_AUTH_TYPES:
        raise ValueError("config.auth_type must be 'bearer' or 'none'")
    return {"url": url, "enabled": enabled, "auth_type": auth_type}


def _validate_connector_config(connector_type: str, config: dict[str, Any] | None) -> dict[str, Any] | None:
    if connector_type == "git":
        from app.domains.coding.git_provider import normalize_git_config
        return normalize_git_config(config)
    if connector_type == "mcp":
        return normalize_mcp_connector_config(config)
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
    connector_type. The one exception is a public MCP connector
    (``config.auth_type`` ``"none"``), which must not link a secret at all.
    """
    slug: str
    name: str
    connector_type: str
    secret_id: UUID | None = None
    config: dict[str, Any] | None = None

    @field_validator("config")
    @classmethod
    def _check_config(cls, v: dict[str, Any] | None, info) -> dict[str, Any] | None:
        return _validate_connector_config(info.data.get("connector_type", ""), v)

    @model_validator(mode="after")
    def _check_secret_requirement(self) -> "ConnectorCreate":
        """Only a public MCP connector may omit ``secret_id``."""
        auth_type = "bearer"
        if self.connector_type == "mcp":
            # Normalize even when config is omitted or null, so a missing or
            # malformed config can never reach the router as a KeyError.
            self.config = normalize_mcp_connector_config(self.config)
            auth_type = self.config["auth_type"]
        if auth_type == "none":
            if self.secret_id is not None:
                raise ValueError("secret_id must be null when config.auth_type is 'none'")
        elif self.secret_id is None:
            raise ValueError("secret_id is required")
        return self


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
