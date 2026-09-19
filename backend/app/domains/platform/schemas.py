import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

TenantStatus = Literal["active", "suspended"]


class PlatformLLMSettingsOut(BaseModel):
    """Platform-wide config for the internal/infra LLM calls (query routing,
    memory checks, RAG query expansion, orchestrator delegation, reflection),
    the eval-judge model, and the vision model for image description -- none
    of which are exposed through any per-tenant or per-agent settings screen."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    internal_model_eu_sovereign: str
    internal_model_frontier: str | None
    eval_judge_model_eu_sovereign: str
    eval_judge_model_frontier: str | None
    vision_model_eu_sovereign: str
    vision_model_frontier: str | None
    updated_at: datetime


class PlatformLLMSettingsUpdate(BaseModel):
    internal_model_eu_sovereign: str = Field(min_length=1)
    internal_model_frontier: str | None = None
    eval_judge_model_eu_sovereign: str = Field(min_length=1)
    eval_judge_model_frontier: str | None = None
    vision_model_eu_sovereign: str = Field(min_length=1)
    vision_model_frontier: str | None = None


class PlatformAttachmentRetentionOut(BaseModel):
    tenant_id: uuid.UUID
    tenant_name: str
    retention_days: int
    overdue_attachments: int


class PlatformModelOption(BaseModel):
    """A selectable model, scoped to one of the two sovereignty profiles."""

    name: str
    provider: str
    label: str
    jurisdiction: str = ""


class PlatformModelOptions(BaseModel):
    eu_sovereign: list[PlatformModelOption]
    frontier: list[PlatformModelOption]


class TenantMetrics(BaseModel):
    """Tenant metrics: users, conversations, messages, documents, tokens, cost, last activity."""
    users: int = 0
    conversations: int = 0
    messages: int = 0
    documents: int = 0
    tokens_30d: int = 0
    cost_30d_usd: float = 0.0
    credits_used_30d: int = 0
    credits_value_eur_30d: float = 0.0
    last_activity_at: datetime | None = None


class TenantBilling(BaseModel):
    """Tenant billing: one negotiated contract price, seats (informational
    usage count only, not a pricing input), MRR, COGS, margin, FX rate."""

    contract_price_eur: float = 0.0
    seats: int = 0
    mrr_eur: float = 0.0
    cogs_30d_eur: float = 0.0
    margin_eur: float = 0.0
    margin_pct: float | None = None
    fx_rate: float = 1.0


class TenantBillingUpdate(BaseModel):
    contract_price_eur: float = Field(ge=0)


class TenantWorkflowHttpSettingsUpdate(BaseModel):
    """A platform-staff-only tenant entitlement, never customer-controlled."""

    max_timeout_seconds: float = Field(ge=120.0, le=600.0)


class TenantCreditPreview(BaseModel):
    """What a proposed contract-price change would do to this tenant's
    credit cap, computed against usage already accrued this calendar month
    -- so staff can see a downgrade would cut the tenant off before saving it."""

    used_eur: float
    current_cap_eur: float
    new_cap_eur: float
    new_monthly_credits: int
    overage_enabled: bool
    would_exceed_cap: bool


class TenantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    name: str
    status: str
    created_at: datetime
    workflow_http_timeout_max_seconds: float = 120.0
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


class AccessRequestCreate(BaseModel):
    """Submitted from the public site by a prospective customer."""

    company: str = Field(min_length=1, max_length=200)
    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    job_title: str | None = Field(default=None, max_length=200)
    message: str | None = Field(default=None, max_length=2000)
    locale: Literal["fr", "en"] = "fr"


class AccessRequestAck(BaseModel):
    """Deliberately returns nothing about the stored record - this is a public
    endpoint, so it confirms receipt and nothing more."""

    received: bool = True


AccessRequestStatus = Literal["new", "contacted", "provisioned", "declined"]


class AccessRequestOut(BaseModel):
    """Full record - only ever returned to Sovren staff."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company: str
    full_name: str
    email: str
    job_title: str | None
    message: str | None
    locale: str
    status: AccessRequestStatus
    created_at: datetime


class AccessRequestStatusUpdate(BaseModel):
    status: AccessRequestStatus
