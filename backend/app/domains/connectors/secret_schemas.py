"""Typed field registry for Secret credentials, per secret_type."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SecretField:
    key: str
    label: str
    sensitive: bool
    required: bool = True


SECRET_TYPE_SCHEMAS: dict[str, list[SecretField]] = {
    "git": [SecretField("token", "Git access token (optional for public repositories)", sensitive=True, required=False)],
    "jira": [
        SecretField("base_url", "Base URL", sensitive=False),
        SecretField("email", "Account Email", sensitive=False),
        SecretField("api_token", "API Token", sensitive=True),
    ],
    "s3": [
        SecretField("access_key", "Access Key ID", sensitive=True),
        SecretField("secret_key", "Secret Access Key", sensitive=True),
        SecretField("region", "Region", sensitive=False, required=False),
        SecretField("endpoint_url", "Endpoint URL", sensitive=False, required=False),
    ],
    "notion": [
        SecretField("token", "Integration Token", sensitive=True),
    ],
    "gdrive": [
        SecretField("service_account_json", "Service Account JSON", sensitive=True),
        SecretField("delegated_user", "Delegated User", sensitive=False, required=False),
    ],
    "slack": [
        SecretField("bot_token", "Bot Token", sensitive=True),
        SecretField("signing_secret", "Signing Secret", sensitive=True),
    ],
    "snowflake": [
        SecretField("account", "Account Identifier", sensitive=False),
        SecretField("user", "Service User", sensitive=False),
        SecretField("private_key", "RSA Private Key", sensitive=True),
        SecretField("private_key_passphrase", "Private Key Passphrase", sensitive=True, required=False),
    ],
    "smtp": [
        SecretField("host", "SMTP Host", sensitive=False),
        SecretField("port", "Port", sensitive=False, required=False),
        SecretField("username", "Username", sensitive=False, required=False),
        SecretField("password", "Password", sensitive=True, required=False),
        SecretField("from_address", "Sender Address", sensitive=False),
        SecretField("from_name", "Sender Name", sensitive=False, required=False),
    ],
    "mcp": [
        SecretField("bearer_token", "Bearer Token", sensitive=True),
    ],
}

# A bearer token travels in an HTTP header on every MCP request, so it must
# stay a single line and small enough for header limits.
MCP_BEARER_TOKEN_MAX_LENGTH = 2000

DEFAULT_S3_REGION = "eu-west-3"

EU_AWS_REGIONS = frozenset({
    "eu-west-1", "eu-west-2", "eu-west-3",
    "eu-central-1", "eu-central-2",
    "eu-north-1", "eu-south-1", "eu-south-2",
})


def validate_credentials(secret_type: str, credentials: dict) -> list[str]:
    """Return a list of missing required field names for this secret_type. Empty = valid."""
    schema = SECRET_TYPE_SCHEMAS.get(secret_type)
    if schema is None:
        return []
    return [f.key for f in schema if f.required and not credentials.get(f.key)]


def validate_s3_region(secret_type: str, credentials: dict) -> str | None:
    """For a real-AWS S3 secret (no endpoint_url override), require an
    explicit EU region rather than letting a missing one silently default to
    a US region downstream. An explicit endpoint_url means a different
    S3-compatible provider (OVH, Scaleway, MinIO...) is in play, whose
    residency isn't something an AWS-region allowlist can judge, so it's
    left to the admin's own choice of URL. Returns an error message, or
    None if the credentials are fine.
    """
    if secret_type != "s3" or credentials.get("endpoint_url"):
        return None
    region = credentials.get("region")
    if not region:
        return (
            "region is required for an AWS S3 secret (no default - must be "
            "an explicit EU region, e.g. eu-west-3)"
        )
    if region not in EU_AWS_REGIONS:
        return (
            f"region '{region}' is not an EU AWS region; use one of: "
            f"{', '.join(sorted(EU_AWS_REGIONS))}"
        )
    return None


def validate_mcp_credentials(secret_type: str, credentials: dict) -> str | None:
    """Validate an MCP secret's bearer token.

    Returns a static rejection detail, or None when the secret_type is not
    ``mcp`` or the token is acceptable.
    """
    if secret_type != "mcp":
        return None
    token = credentials.get("bearer_token")
    if not isinstance(token, str) or not token.strip():
        return "bearer_token must be a non-empty string"
    if len(token) > MCP_BEARER_TOKEN_MAX_LENGTH:
        return "bearer_token must be at most 2000 characters"
    # The token travels in an HTTP Authorization header, so anything that is
    # not printable ASCII (CR/LF, control bytes, non-ASCII) is unsafe.
    if not token.isascii() or not token.isprintable():
        return "bearer_token must contain only printable ASCII characters"
    return None


def non_sensitive_fields(secret_type: str, credentials: dict) -> dict:
    """Return only the non-sensitive fields of a decrypted credentials dict, safe to return to clients."""
    schema = SECRET_TYPE_SCHEMAS.get(secret_type)
    if schema is None:
        return {}
    return {f.key: credentials[f.key] for f in schema if not f.sensitive and f.key in credentials}
