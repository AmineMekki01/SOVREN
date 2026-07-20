from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AuditLogOut(BaseModel):
    """One audit entry, returned to the reporting tenant's own admins."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    actor_email: str
    action: str
    target_type: str
    target_id: str | None
    extra: dict[str, Any] | None
    created_at: datetime
