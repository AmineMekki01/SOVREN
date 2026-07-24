"""Public endpoint for access requests from the marketing site."""
import logging

from fastapi import APIRouter, Request

from app.api.deps import DbSession
from app.core.config import settings as app_settings
from app.core.rate_limit import limiter
from app.models import AccessRequest
from app.domains.platform.schemas import AccessRequestAck, AccessRequestCreate
from app.integrations.email import (
    send_access_request_acknowledgement,
    send_access_request_notification,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/access-requests", tags=["public"])


@router.post("", response_model=AccessRequestAck, status_code=201)
@limiter.limit(app_settings.rate_limit_actions)
async def create_access_request(
    request: Request,
    db: DbSession,
    body: AccessRequestCreate,
) -> AccessRequestAck:
    """Record a request for access. Public and rate-limited."""
    row = AccessRequest(
        company=body.company.strip(),
        full_name=body.full_name.strip(),
        email=str(body.email).lower().strip(),
        job_title=(body.job_title or "").strip() or None,
        message=(body.message or "").strip() or None,
        locale=body.locale,
    )
    db.add(row)
    await db.commit()

    await send_access_request_acknowledgement(row)
    await send_access_request_notification(row)

    logger.warning(
        "ACCESS REQUEST - %s at %s <%s> [%s]",
        row.full_name,
        row.company,
        row.email,
        row.locale,
    )
    return AccessRequestAck()
