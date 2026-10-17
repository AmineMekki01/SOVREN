"""Connector management API (admin-only). Connectors reference a Secret for
credentials - see app/api/secrets.py."""

import logging

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import AIAdminUser, DbSession
from app.core.errors import ErrorCode, classify_exception, public_error
from app.core.tenant_context import get_current_tenant
from app.models import Connector, KnowledgeSource, Secret, UploadSettings
from app.domains.connectors.services import mcp as mcp_service
from app.domains.connectors.schemas import (
    ConnectorCreate,
    ConnectorOut,
    ConnectorTestResult,
    ConnectorUpdate,
    _validate_connector_config,
)
from app.domains.usage.services.audit import record_audit

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin/connectors", tags=["admin"])


async def _get_secret_or_404(secret_id, db: DbSession) -> Secret:
    """Load a secret owned by the current tenant. The explicit tenant
    predicate keeps a connector from binding to another tenant's secret even
    where RLS is not in play."""
    secret = await db.scalar(
        select(Secret).where(
            Secret.id == secret_id,
            Secret.tenant_id == get_current_tenant(),
        )
    )
    if secret is None:
        raise HTTPException(status_code=404, detail="Secret not found")
    return secret


async def _check_mcp_endpoint(url: str) -> None:
    """Bounded DNS check that an MCP endpoint resolves publicly."""
    try:
        await mcp_service.validate_mcp_endpoint_dns(url)
    except mcp_service.McpCallError as exc:
        raise HTTPException(status_code=422, detail=exc.detail) from exc


@router.get("", response_model=list[ConnectorOut])
async def list_connectors(user: AIAdminUser, db: DbSession) -> list[ConnectorOut]:
    """List all connectors."""
    result = await db.scalars(select(Connector).order_by(Connector.created_at.desc()))
    return [ConnectorOut.model_validate(r) for r in result.all()]


@router.post("", response_model=ConnectorOut, status_code=201)
async def create_connector(
    user: AIAdminUser,
    db: DbSession,
    body: ConnectorCreate,
) -> ConnectorOut:
    """
    Create a new connector, referencing an existing secret for credentials.

    Raises:
        HTTPException: If slug already exists, secret not found, or the
            secret's type doesn't match connector_type.
    """
    existing = await db.scalar(select(Connector).where(Connector.slug == body.slug))
    if existing:
        raise HTTPException(status_code=409, detail="Slug already exists")

    # A public MCP connector (auth_type 'none') links no secret at all; the
    # schema already enforced secret_id is null in that case.
    mcp_public = (
        body.connector_type == "mcp"
        and isinstance(body.config, dict)
        and body.config.get("auth_type") == "none"
    )
    if not mcp_public:
        secret = await _get_secret_or_404(body.secret_id, db)
        if secret.secret_type != body.connector_type:
            raise HTTPException(
                status_code=400,
                detail=f"Secret type '{secret.secret_type}' does not match connector_type '{body.connector_type}'",
            )

    if body.connector_type == "mcp":
        # body.config was already shape-validated and normalized by the schema.
        await _check_mcp_endpoint((body.config or {})["url"])

    conn = Connector(
        slug=body.slug,
        name=body.name,
        connector_type=body.connector_type,
        secret_id=body.secret_id,
        config=body.config,
    )
    db.add(conn)
    await record_audit(
        db, actor_email=user.email, actor_user_id=user.id,
        action="connector.create", target_type="connector", target_id=body.slug,
        connector_type=body.connector_type,
    )
    await db.commit()
    await db.refresh(conn)
    return ConnectorOut.model_validate(conn)


@router.patch("/{slug}", response_model=ConnectorOut)
async def update_connector(
    slug: str,
    user: AIAdminUser,
    db: DbSession,
    body: ConnectorUpdate,
) -> ConnectorOut:
    """Rename a connector, re-point it to a different secret, or change its config."""
    conn = await db.scalar(select(Connector).where(Connector.slug == slug))
    if conn is None:
        raise HTTPException(status_code=404, detail="Connector not found")

    if body.name is not None:
        conn.name = body.name
    if conn.connector_type == "mcp":
        # The effective auth mode always comes from the normalized config:
        # an explicit null config fails validation instead of being ignored,
        # and a stored config is re-validated on every update so a malformed
        # row cannot bypass the auth-mode rules. A name-only PATCH upgrades a
        # legacy stored config to include auth_type.
        try:
            merged_config = _validate_connector_config(
                "mcp",
                body.config if "config" in body.model_fields_set else conn.config,
            )
        except ValueError as exc:
            logger.warning("Rejected connector configuration: %s", exc)
            raise HTTPException(
                status_code=422, detail="The connector configuration is invalid."
            ) from exc
        if "config" in body.model_fields_set:
            await _check_mcp_endpoint(merged_config["url"])
        conn.config = merged_config
        auth_type = merged_config["auth_type"]
        secret_field_set = "secret_id" in body.model_fields_set
        if secret_field_set and body.secret_id is not None:
            if auth_type == "none":
                raise HTTPException(
                    status_code=422,
                    detail="A public MCP connector does not use a secret.",
                )
            secret = await _get_secret_or_404(body.secret_id, db)
            if secret.secret_type != "mcp":
                raise HTTPException(
                    status_code=400,
                    detail=f"Secret type '{secret.secret_type}' does not match connector_type 'mcp'",
                )
            conn.secret_id = body.secret_id
        elif auth_type == "none":
            # Switching to public mode unlinks the secret automatically; the
            # vault record itself is kept.
            conn.secret_id = None
        elif secret_field_set:
            raise HTTPException(
                status_code=422,
                detail="A bearer MCP connector requires a secret.",
            )
        elif conn.secret_id is None:
            raise HTTPException(
                status_code=422,
                detail="An MCP connector with bearer auth requires a secret.",
            )
        else:
            # Re-verify the bound secret is still a same-tenant mcp secret.
            secret = await _get_secret_or_404(conn.secret_id, db)
            if secret.secret_type != "mcp":
                raise HTTPException(
                    status_code=400,
                    detail=f"Secret type '{secret.secret_type}' does not match connector_type 'mcp'",
                )
    else:
        if "secret_id" in body.model_fields_set:
            if body.secret_id is None:
                raise HTTPException(status_code=422, detail="secret_id cannot be cleared")
            secret = await _get_secret_or_404(body.secret_id, db)
            if secret.secret_type != conn.connector_type:
                raise HTTPException(
                    status_code=400,
                    detail=f"Secret type '{secret.secret_type}' does not match connector_type '{conn.connector_type}'",
                )
            conn.secret_id = body.secret_id
        if body.config is not None:
            try:
                normalized = _validate_connector_config(conn.connector_type, body.config)
            except ValueError as exc:
                logger.warning("Rejected connector configuration: %s", exc)
                raise HTTPException(
                    status_code=422, detail="The connector configuration is invalid."
                ) from exc
            conn.config = normalized

    await db.commit()
    await db.refresh(conn)
    return ConnectorOut.model_validate(conn)


@router.delete("/{slug}", status_code=204)
async def delete_connector(slug: str, user: AIAdminUser, db: DbSession):
    """
    Delete a connector.

    Raises:
        HTTPException: If connector not found, or 409 if it's still
            referenced by upload settings or a knowledge source -- both FKs
            are ondelete="SET NULL", so without this check the delete
            succeeds silently and, for uploads, chat uploads keep working by
            falling back to any other S3 connector instead of failing loudly.
    """
    conn = await db.scalar(select(Connector).where(Connector.slug == slug))
    if conn is None:
        raise HTTPException(status_code=404, detail="Connector not found")

    dependents: list[str] = []
    upload_settings = await db.scalar(
        select(UploadSettings).where(UploadSettings.s3_connector_id == conn.id)
    )
    if upload_settings is not None:
        dependents.append("upload settings")
    sources = (
        await db.scalars(select(KnowledgeSource).where(KnowledgeSource.connector_id == conn.id))
    ).all()
    dependents.extend(f"knowledge source '{s.name}'" for s in sources)
    if dependents:
        raise HTTPException(
            status_code=409,
            detail=f"Connector is used by: {', '.join(dependents)}",
        )

    await record_audit(
        db, actor_email=user.email, actor_user_id=user.id,
        action="connector.delete", target_type="connector", target_id=slug,
    )
    await db.delete(conn)
    await db.commit()


async def _run_connector_test(conn: Connector) -> ConnectorTestResult:
    """Make one cheap, real authenticated call to the provider -- unlike
    validate_credentials(), which only checks required fields are present,
    this confirms the credentials actually work."""
    try:
        if conn.connector_type == "notion":
            from app.domains.connectors.routers.browse import _get_notion_client

            client = _get_notion_client(conn)
            client.users.me()
        elif conn.connector_type == "s3":
            from app.domains.connectors.services.credentials import get_connector_credentials
            from app.domains.knowledge.sync.s3 import _get_s3_client

            client = _get_s3_client(get_connector_credentials(conn))
            client.list_buckets()
        elif conn.connector_type == "jira":
            from app.clients.jira import get_jira_service_from_connector

            service = await get_jira_service_from_connector(conn)
            await service.get_current_user()
        elif conn.connector_type == "slack":
            from app.domains.connectors.services.credentials import get_connector_credentials
            from app.clients.slack import SlackService

            creds = get_connector_credentials(conn)
            service = SlackService(bot_token=creds.get("bot_token", ""))
            await service.test_auth()
        elif conn.connector_type == "gdrive":
            from app.domains.connectors.routers.browse import _get_gdrive_service

            service = _get_gdrive_service(conn)
            service.about().get(fields="user").execute()
        elif conn.connector_type == "snowflake":
            from app.domains.connectors.services.snowflake import test_connection

            await test_connection(conn.slug)
        elif conn.connector_type == "git":
            from app.domains.coding.git_provider import GitProvider
            from app.domains.connectors.services.credentials import get_connector_credentials

            provider = GitProvider(conn.config, get_connector_credentials(conn))
            await provider.request("GET", provider.api)
        elif conn.connector_type == "mcp":
            # One initialize + tools/list round trip; never a tools/call.
            credentials = mcp_service.mcp_connector_credentials(conn)
            await mcp_service.discover_tools(conn, credentials)
        else:
            return ConnectorTestResult(ok=False, detail=f"Unsupported connector type '{conn.connector_type}'")
    except HTTPException as exc:
        error = classify_exception(exc)
        return ConnectorTestResult(
            ok=False,
            detail=error.detail,
            code=error.code.value,
            retryable=error.retryable,
        )
    except mcp_service.McpCallError as exc:
        return ConnectorTestResult(
            ok=False,
            detail=exc.detail,
            code=exc.code,
            retryable=exc.code in ("timeout", "unavailable"),
        )
    except ValueError as exc:
        logger.warning("Connector credential test rejected for %s: %s", conn.slug, exc)
        error = public_error(
            ErrorCode.INVALID_REQUEST,
            detail="The connector is not fully configured.",
        )
        return ConnectorTestResult(
            ok=False,
            detail=error.detail,
            code=error.code.value,
            retryable=error.retryable,
        )
    except Exception:
        logger.exception("Connector credential test failed for %s", conn.slug)
        error = public_error(ErrorCode.PROVIDER_UNAVAILABLE)
        return ConnectorTestResult(
            ok=False,
            detail=error.detail,
            code=error.code.value,
            retryable=error.retryable,
        )
    return ConnectorTestResult(ok=True)


@router.post("/{slug}/test", response_model=ConnectorTestResult, response_model_exclude_none=True)
async def test_connector(slug: str, user: AIAdminUser, db: DbSession) -> ConnectorTestResult:
    """Live-test a connector's credentials with one real authenticated call.

    Always returns 200 with `ok`/`detail` -- never a raw HTTP error status --
    since a failed provider auth call is an expected, displayable outcome,
    not a server error.
    """
    conn = await db.scalar(select(Connector).where(Connector.slug == slug))
    if conn is None:
        raise HTTPException(status_code=404, detail="Connector not found")
    return await _run_connector_test(conn)
