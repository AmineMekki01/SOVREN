import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

TenantStatus = Literal["active", "suspended"]


class TenantMetrics(BaseModel):
    """Tenant metrics: users, conversations, messages, documents, tokens, cost, last activity."""
    users: int = 0
    conversations: int = 0
    messages: int = 0
    documents: int = 0
    tokens_30d: int = 0
    cost_30d_usd: float = 0.0
    last_activity_at: datetime | None = None


class TenantBilling(BaseModel):
    """Tenant billing: platform fee, seat price, seats, MRR, COGS, margin, FX rate, allowances, min margin."""

    platform_fee_eur: float = 0.0
    seat_price_eur: float = 0.0
    seats: int = 0
    mrr_eur: float = 0.0
    cogs_30d_eur: float = 0.0
    margin_eur: float = 0.0
    margin_pct: float | None = None
    fx_rate: float = 1.0
    plus_allowance_eur_per_seat: float = 0.0
    pro_allowance_eur_per_seat: float = 0.0
    max_cogs_eur: float = 0.0
    min_margin_pct: float | None = None


class TenantBillingUpdate(BaseModel):
    platform_fee_eur: float = Field(ge=0)
    seat_price_eur: float = Field(ge=0)
    plus_allowance_eur_per_seat: float = Field(default=6.0, ge=0)
    pro_allowance_eur_per_seat: float = Field(default=3.0, ge=0)


class TenantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    name: str
    status: str
    created_at: datetime
    sovereignty_profile: str = "eu_sovereign"
    metrics: TenantMetrics = Field(default_factory=TenantMetrics)
    billing: TenantBilling = Field(default_factory=TenantBilling)


class TenantStatusUpdate(BaseModel):
    status: TenantStatus


class TenantPurgeRequest(BaseModel):
    """Requires typing the tenant's slug back, so a misclick can't trigger
    permanent, cross-tenant erasure of a real customer's data."""

    confirm_slug: str


class TenantPurgeResponse(BaseModel):
    task_id: str
    status: str = "queued"
