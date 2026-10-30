import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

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
    status: str = "active"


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


Provider = Literal["openai", "anthropic", "mistral", "scaleway"]
ModelStatus = Literal["pending", "active", "deprecated", "retired"]


class ModelWrite(BaseModel):
    """Staff-reviewed model metadata; activating requires explicit limits and prices."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9._:/-]{0,99}$")
    provider: Provider
    provider_model_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}$")
    label: str = Field(min_length=1, max_length=200)
    status: ModelStatus = "pending"
    context_window: int | None = Field(default=None, ge=1024, le=100_000_000)
    max_output_tokens: int | None = Field(default=None, ge=1, le=10_000_000)
    cost_per_1k_in: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    cost_per_1k_out: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    cost_per_1k_cache_read: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    cost_per_1k_cache_write: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    cache_write_rates: dict[Literal["5m", "1h", "30m", "12h"], Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]] = Field(default_factory=dict)
    supports_tools: bool = False
    supports_images: bool = False
    emits_reasoning: bool = False
    supports_reasoning_effort: bool = False
    default_reasoning_effort: Literal["omit", "none", "low", "medium", "high", "xhigh", "max"] = "omit"
    reasoning_efforts: list[Literal["low", "medium", "high", "xhigh", "max"]] = Field(default_factory=list)
    open_weight: bool = False
    use_responses_api: bool = False
    expected_revision: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def valid_configuration(self):
        """Keep pending discoveries non-routable and reject incomplete active definitions."""
        if self.id.startswith(("local:", "platform:", "openai/", "anthropic/", "mistral/", "scaleway/")):
            raise ValueError("This model ID namespace is reserved.")
        if len(self.reasoning_efforts) != len(set(self.reasoning_efforts)):
            raise ValueError("Reasoning levels must not be duplicated.")
        if self.reasoning_efforts and not self.supports_reasoning_effort:
            raise ValueError("Reasoning levels require supports_reasoning_effort.")
        if self.use_responses_api and self.provider != "openai":
            raise ValueError("The Responses route is supported for OpenAI only.")
        if self.context_window and self.max_output_tokens and self.max_output_tokens > self.context_window:
            raise ValueError("Output limit must not exceed the context window.")
        if self.status in {"active", "deprecated"} and any(value is None for value in (
            self.context_window, self.max_output_tokens, self.cost_per_1k_in, self.cost_per_1k_out,
        )):
            raise ValueError("Review context/output limits and both base token prices before activation.")
        return self


class CatalogueControls(BaseModel):
    """Optimistically versioned staff defaults and opt-in discovery controls."""
    model_config = ConfigDict(extra="forbid")
    generation: int = Field(ge=1)
    default_model_id: str = Field(min_length=1, max_length=100)
    automatic_sync: dict[Provider, bool] = Field(default_factory=dict)
