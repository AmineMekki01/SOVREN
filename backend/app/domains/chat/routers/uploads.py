"""Chat file upload endpoint."""

import logging
import re
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Request, UploadFile, status
from sqlalchemy import select

from app.domains.chat.routers.conversations import get_owned_conversation
from app.api.deps import CurrentUser, DbSession
from app.core.config import settings as app_settings
from app.core.rate_limit import limiter
from app.models import ChatAttachment, Connector, UploadSettings
from app.domains.chat.schemas import ChatAttachmentOut
from app.domains.chat.services.parsers import parse_upload, read_capped
from app.domains.connectors.service import get_connector_credentials
from app.integrations.s3 import get_s3_client as _get_s3_client

logger = logging.getLogger(__name__)

router = APIRouter(tags=["chat"])


def _sanitize_filename(name: str) -> str:
    """Remove path traversal and unsafe chars from a filename."""
    name = re.sub(r"[^\w.\-]", "_", name)
    return name.strip("._") or "upload"


@router.post("/chat/{conversation_id}/upload", response_model=ChatAttachmentOut)
@limiter.limit(lambda: app_settings.rate_limit_actions)
async def upload_chat_file(
    request: Request,
    conversation_id: uuid.UUID,
    file: UploadFile,
    user: CurrentUser,
    db: DbSession,
    subfolder: str | None = None,
):
    """
    Upload a file into a chat conversation.

    The file is stored in S3 under the configured bucket/prefix.
    Extracted text is returned so the frontend can inline it into the message.
    """
    conversation = await get_owned_conversation(conversation_id, user.id, db)

    settings = await db.scalar(select(UploadSettings))
    if settings is None or not settings.enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File uploads are disabled",
        )

    if not settings.s3_bucket:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Upload bucket not configured",
        )

    content = await read_capped(file, settings.max_file_size_mb * 1024 * 1024)

    connector = None
    if settings.s3_connector_id:
        connector = await db.scalar(
            select(Connector).where(Connector.id == settings.s3_connector_id)
        )
    if connector is None:
        connector = await db.scalar(
            select(Connector).where(Connector.connector_type == "s3")
        )
    if connector is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No S3 connector available for uploads",
        )

    credentials = get_connector_credentials(connector)

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    safe_name = _sanitize_filename(file.filename or "upload")
    base_prefix = settings.s3_base_prefix
    if base_prefix and not base_prefix.endswith("/"):
        base_prefix += "/"
    safe_subfolder = "/".join(_sanitize_filename(part) for part in subfolder.split("/")) if subfolder else ""
    folder_prefix = f"{safe_subfolder}/" if safe_subfolder else ""
    s3_key = f"{base_prefix}{folder_prefix}{user.id}/{conversation_id}/{timestamp}_{safe_name}"

    s3_client = _get_s3_client(credentials)
    extra_args = {}
    if settings.encryption == "AES256":
        extra_args["ServerSideEncryption"] = "AES256"
    elif settings.encryption == "aws:kms":
        extra_args["ServerSideEncryption"] = "aws:kms"

    s3_client.put_object(
        Bucket=settings.s3_bucket,
        Key=s3_key,
        Body=content,
        ContentType=file.content_type or "application/octet-stream",
        Metadata={
            "user_id": str(user.id),
            "conversation_id": str(conversation_id),
            "original_name": file.filename or "upload",
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
        },
        **extra_args,
    )

    text = ""
    try:
        text = await parse_upload(content, file.content_type, file.filename or "")
    except Exception:
        logger.exception("Failed to extract text from uploaded file")

    retention_until = None
    if settings.retention_days > 0:
        retention_until = datetime.now(timezone.utc) + timedelta(days=settings.retention_days)

    attachment = ChatAttachment(
        id=uuid.uuid4(),
        conversation_id=conversation_id,
        user_id=user.id,
        filename=file.filename or "upload",
        mime_type=file.content_type,
        file_size=len(content),
        s3_bucket=settings.s3_bucket,
        s3_key=s3_key,
        extracted_text=text or None,
        retention_until=retention_until,
    )
    db.add(attachment)
    await db.commit()
    await db.refresh(attachment)

    from app.domains.usage.services.token_tracker import record_usage

    await record_usage(
        user_id=user.id,
        agent_slug=conversation.entry_agent or "chat",
        model="s3-compatible",
        input_tokens=0,
        output_tokens=0,
        conversation_id=conversation_id,
        operation="storage_object_upload",
        provider="s3_compatible",
        billing_class="customer_hosted",
        cost_status="customer_hosted",
        cost_source="customer_storage_connector",
        provider_cost_usd=0.0,
        resource_units=float(len(content)),
        resource_unit="bytes",
        actor_type="user",
        actor_id=str(user.id),
        channel=conversation.channel,
        run_id=str(attachment.id),
    )

    return ChatAttachmentOut(
        id=attachment.id,
        filename=attachment.filename,
        mime_type=attachment.mime_type,
        file_size=attachment.file_size,
        extracted_text=attachment.extracted_text,
        created_at=attachment.created_at,
    )
