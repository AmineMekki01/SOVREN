"""Chat file upload endpoint."""

import asyncio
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
from app.domains.chat.schemas import (
    MAX_ATTACHMENTS_PER_MESSAGE,
    ChatAttachmentOut,
    ChatUploadLimits,
)
from app.domains.chat.services.parsers import parse_upload, read_capped
from app.domains.connectors.services.credentials import get_connector_credentials
from app.clients.s3 import get_s3_client as _get_s3_client

logger = logging.getLogger(__name__)

router = APIRouter(tags=["chat"])

# Files below this size are parsed in a worker thread inside the request so
# the response can carry the text; anything larger is handed to Celery so a
# heavy parse never occupies the request path.
_ASYNC_EXTRACTION_MIN_BYTES = 2 * 1024 * 1024


def _sanitize_filename(name: str) -> str:
    """Remove path traversal and unsafe chars from a filename."""
    name = re.sub(r"[^\w.\-]", "_", name)
    return name.strip("._") or "upload"


@router.get("/chat/upload-settings", response_model=ChatUploadLimits)
async def get_chat_upload_limits(
    user: CurrentUser,
    db: DbSession,
) -> ChatUploadLimits:
    """Return the upload constraints any chat user needs for client-side
    validation, without exposing admin-only connector detail."""
    settings = await db.scalar(select(UploadSettings))
    return ChatUploadLimits(
        enabled=settings is not None and settings.enabled and bool(settings.s3_bucket),
        max_file_size_mb=settings.max_file_size_mb if settings else 25,
        max_files_per_message=MAX_ATTACHMENTS_PER_MESSAGE,
    )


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

    return await store_upload(file, user, db, conversation=conversation, subfolder=subfolder)


async def store_upload(file, user, db, *, conversation=None, project=None, subfolder=None):
    """Store one owner-scoped chat or project file through the same extraction pipeline."""
    conversation_id = conversation.id if conversation is not None else None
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
    scope = str(conversation_id) if conversation_id else f"projects/{project.id}"
    s3_key = f"{base_prefix}{folder_prefix}{user.id}/{scope}/{timestamp}_{uuid.uuid4().hex}_{safe_name}"

    s3_client = _get_s3_client(credentials)
    extra_args = {}
    if settings.encryption == "AES256":
        extra_args["ServerSideEncryption"] = "AES256"
    elif settings.encryption == "aws:kms":
        extra_args["ServerSideEncryption"] = "aws:kms"

    await asyncio.to_thread(
        s3_client.put_object,
        Bucket=settings.s3_bucket,
        Key=s3_key,
        Body=content,
        ContentType=file.content_type or "application/octet-stream",
        Metadata={
            "user_id": str(user.id),
            "conversation_id": str(conversation_id or ""),
            "project_id": str(project.id) if project else "",
            "original_name": file.filename or "upload",
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
        },
        **extra_args,
    )

    extraction_status = "extracting"
    text = ""
    if len(content) < _ASYNC_EXTRACTION_MIN_BYTES:
        try:
            text = await parse_upload(content, file.content_type, file.filename or "")
            extraction_status = "ready"
        except Exception:
            logger.exception("Failed to extract text from uploaded file")
            extraction_status = "failed"

    retention_until = None
    if settings.retention_days > 0:
        retention_until = datetime.now(timezone.utc) + timedelta(days=settings.retention_days)

    attachment = ChatAttachment(
        id=uuid.uuid4(),
        conversation_id=conversation_id,
        project_id=project.id if project else None,
        user_id=user.id,
        filename=file.filename or "upload",
        mime_type=file.content_type,
        file_size=len(content),
        s3_bucket=settings.s3_bucket,
        s3_key=s3_key,
        extracted_text=text or None,
        extraction_status=extraction_status,
        retention_until=retention_until,
    )
    db.add(attachment)
    await db.commit()
    await db.refresh(attachment)

    if extraction_status == "extracting":
        from app.domains.chat.tasks import extract_attachment_text

        extract_attachment_text.apply_async(
            kwargs={
                "attachment_id": str(attachment.id),
                "tenant_id": str(attachment.tenant_id),
            },
            task_id=f"extract-attachment:{attachment.id}",
        )

    from app.domains.usage.services.token_tracker import record_usage

    await record_usage(
        user_id=user.id,
        agent_slug=(conversation.entry_agent if conversation else None) or "chat",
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
        channel=conversation.channel if conversation else "chat",
        run_id=str(attachment.id),
    )

    return ChatAttachmentOut(
        id=attachment.id,
        filename=attachment.filename,
        mime_type=attachment.mime_type,
        file_size=attachment.file_size,
        extracted_text=attachment.extracted_text,
        extraction_status=attachment.extraction_status,
        created_at=attachment.created_at,
    )


@router.get("/chat/{conversation_id}/attachments/{attachment_id}", response_model=ChatAttachmentOut)
async def get_chat_attachment(
    conversation_id: uuid.UUID,
    attachment_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
):
    """Poll a single attachment, primarily so the client can watch a large
    file move from extracting to ready or failed."""
    await get_owned_conversation(conversation_id, user.id, db)
    attachment = await db.scalar(
        select(ChatAttachment).where(
            ChatAttachment.id == attachment_id,
            ChatAttachment.conversation_id == conversation_id,
        )
    )
    if attachment is None or attachment.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found")
    return ChatAttachmentOut.model_validate(attachment)
