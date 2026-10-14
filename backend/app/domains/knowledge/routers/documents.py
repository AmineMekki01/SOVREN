"""Document download: resolve a cited source back to a working file link.

The `url` stored on a citation is the raw object address (e.g. an S3 URL),
which either 403s on private buckets or force-downloads without rendering.
This endpoint resolves it to a short-lived presigned GET URL (or the original
source URL for Notion/GDrive) so both chat users and API-key callers land on
something they can actually open.

Returns JSON by default ({"url", "filename", "content_type"}) so callers can
open it however they like; `?redirect=1` issues a real 307 instead for
clients that just want to follow a link (e.g. curl -L).
"""
import logging
import mimetypes
import uuid
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import DbSession, UserOrApiKey
from app.domains.connectors.services.credentials import get_connector_credentials
from app.domains.knowledge.services.rag import get_rag_service
from app.domains.knowledge.sync.s3 import _get_s3_client
from app.models import AgentSettings, AgentApiKey, KnowledgeSource

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/knowledge/documents", tags=["knowledge"])

# Browser-renderable types open in a viewer (still saveable); the rest force
# a real download since browsers can't render them anyway.
_INLINE_EXTENSIONS = {".pdf", ".txt", ".md", ".csv"}
_PRESIGN_TTL_SECONDS = 300


@router.get("/{source_id}/download")
async def download_document(
    source_id: uuid.UUID,
    caller: UserOrApiKey,
    db: DbSession,
    redirect: bool = Query(False),
):
    """Resolve a cited document to a working URL (presigned for S3)."""
    rag = get_rag_service()
    payload = await rag.get_document_payload(str(source_id))
    if payload is None:
        raise HTTPException(status_code=404, detail="Document not found")

    ks = await _resolve_knowledge_source(payload, db)
    if ks is None:
        raise HTTPException(status_code=404, detail="Document not found")

    # An API key may only download documents its agent is actually wired to.
    # Cited source_ids are already handed to callers, but this keeps a key
    # for agent A from fetching docs belonging to agent B's sources.
    if isinstance(caller, AgentApiKey):
        agent = await db.scalar(select(AgentSettings).where(AgentSettings.slug == caller.agent_slug))
        connected = set(agent.connected_sources or []) if agent else set()
        if ks.slug not in connected and str(ks.id) not in connected:
            raise HTTPException(status_code=404, detail="Document not found")

    if payload.get("source_type") == "s3":
        url, filename, content_type = _s3_download_url(payload, ks)
    else:
        url = payload.get("source_url")
        filename = payload.get("file_name") or payload.get("title")
        content_type = mimetypes.guess_type(str(filename or ""))[0]
        if not url:
            raise HTTPException(status_code=404, detail="No downloadable link for this document")

    # Both browser redirects and client-resolved links must be web navigations.
    try:
        destination = urlsplit(url)
        safe = (destination.scheme in {"http", "https"} and destination.hostname
                and not destination.username and not destination.password
                and not any(char in url for char in "\r\n\t"))
    except (TypeError, ValueError):
        safe = False
    if not safe:
        raise HTTPException(status_code=404, detail="No downloadable link for this document")

    headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
    if redirect:
        return RedirectResponse(url, headers=headers)
    return JSONResponse({"url": url, "filename": filename, "content_type": content_type}, headers=headers)


async def _resolve_knowledge_source(payload: dict, db: DbSession) -> KnowledgeSource | None:
    """Find the KnowledgeSource a chunk belongs to. Stored as the row UUID
    normally, but older syncs may have written the slug instead."""
    ks_id = payload.get("knowledge_source_id")
    if not ks_id:
        return None
    try:
        cond = KnowledgeSource.id == uuid.UUID(str(ks_id))
    except ValueError:
        cond = KnowledgeSource.slug == ks_id
    return await db.scalar(
        select(KnowledgeSource).options(selectinload(KnowledgeSource.connector)).where(cond)
    )


def _s3_download_url(payload: dict, ks: KnowledgeSource) -> tuple[str, str, str | None]:
    if ks.connector is None:
        raise HTTPException(status_code=404, detail="Document storage not available")
    bucket = payload.get("s3_bucket")
    key = payload.get("s3_key")
    if not bucket or not key:
        raise HTTPException(status_code=404, detail="Document not found")

    creds = get_connector_credentials(ks.connector)
    client = _get_s3_client(creds)

    filename = payload.get("file_name") or key.rsplit("/", 1)[-1]
    content_type = mimetypes.guess_type(filename)[0]
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    disposition = "inline" if ext in _INLINE_EXTENSIONS else "attachment"
    params = {
        "Bucket": bucket,
        "Key": key,
        "ResponseContentDisposition": f'{disposition}; filename="{filename}"',
    }
    if content_type:
        params["ResponseContentType"] = content_type
    url = client.generate_presigned_url("get_object", Params=params, ExpiresIn=_PRESIGN_TTL_SECONDS)
    return url, filename, content_type
