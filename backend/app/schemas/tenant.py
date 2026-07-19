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


class TenantBilling(BaseModel):
    """What this tenant pays us, against what it costs us to serve them.

    Revenue is EUR (the invoicing currency); provider costs are quoted in USD,
    so `cogs_30d_eur` is converted at a static configured rate and is an
    internal estimate, never an invoice figure. `fx_rate` is echoed back so the
    console can show the assumption rather than hide it.
    """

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
