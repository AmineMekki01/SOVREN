"""Connector management API (admin-only). Connectors reference a Secret for
credentials - see app/api/secrets.py."""

import logging

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import AIAdminUser, DbSession
from app.core.errors import ErrorCode, classify_exception, public_error
from app.models import Connector, KnowledgeSource, Secret, UploadSettings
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
    secret = await db.get(Secret, secret_id)
    if secret is None:
        raise HTTPException(status_code=404, detail="Secret not found")
    return secret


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

    secret = await _get_secret_or_404(body.secret_id, db)
    if secret.secret_type != body.connector_type:
        raise HTTPException(
            status_code=400,
            detail=f"Secret type '{secret.secret_type}' does not match connector_type '{body.connector_type}'",
        )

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
    if body.secret_id is not None:
        secret = await _get_secret_or_404(body.secret_id, db)
        if secret.secret_type != conn.connector_type:
            raise HTTPException(
                status_code=400,
                detail=f"Secret type '{secret.secret_type}' does not match connector_type '{conn.connector_type}'",
            )
        conn.secret_id = body.secret_id
    if body.config is not None:
        try:
            _validate_connector_config(conn.connector_type, body.config)
        except ValueError as exc:
            logger.warning("Rejected connector configuration: %s", exc)
            raise HTTPException(
                status_code=422, detail="The connector configuration is invalid."
            ) from exc
        conn.config = body.config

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
            from app.domains.connectors.service import get_connector_credentials
            from app.domains.knowledge.sync.s3 import _get_s3_client

            client = _get_s3_client(get_connector_credentials(conn))
            client.list_buckets()
        elif conn.connector_type == "jira":
            from app.integrations.jira import get_jira_service_from_connector

            service = await get_jira_service_from_connector(conn)
            await service.get_current_user()
        elif conn.connector_type == "slack":
            from app.domains.connectors.service import get_connector_credentials
            from app.integrations.slack import SlackService

            creds = get_connector_credentials(conn)
            service = SlackService(bot_token=creds.get("bot_token", ""))
            await service.test_auth()
        elif conn.connector_type == "gdrive":
            from app.domains.connectors.routers.browse import _get_gdrive_service

            service = _get_gdrive_service(conn)
            service.about().get(fields="user").execute()
        elif conn.connector_type == "snowflake":
            from app.domains.connectors.snowflake import test_connection

            await test_connection(conn.slug)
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
