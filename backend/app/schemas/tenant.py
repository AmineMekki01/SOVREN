import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

TenantStatus = Literal["active", "suspended"]


class TenantMetrics(BaseModel):
    """Cross-tenant aggregates for the operator console.

    Counts and sums only, deliberately. The platform plane can see how much a
    customer uses Sovren; it can never see what they wrote. Adding a field
    here that carries row content would break the "totals, never content"
    guarantee, see get_platform_db.
    """
    users: int = 0
    conversations: int = 0
    messages: int = 0
    documents: int = 0
    tokens_30d: int = 0
    cost_30d_usd: float = 0.0
    last_activity_at: datetime | None = None


class TenantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    name: str
    status: str
    created_at: datetime
    sovereignty_profile: str = "eu_sovereign"
    metrics: TenantMetrics = Field(default_factory=TenantMetrics)


class TenantStatusUpdate(BaseModel):
    status: TenantStatus
