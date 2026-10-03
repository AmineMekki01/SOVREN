"""Small TTL cache for the per-tenant and platform-wide settings read on the
hot path."""
import time
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tracing import DEFAULT_TRACING_MODE
from app.core.workflow_http import DEFAULT_WORKFLOW_HTTP_TIMEOUT_LIMIT_SECONDS
from app.domains.agents.runtime.catalogue import DEFAULT_MODEL, EU_SOVEREIGN
from app.models.llm_settings import LLMSettings
from app.models.platform_llm_settings import PlatformLLMSettings
from app.models.tenant import Tenant

_TTL_SECONDS = 60.0

DEFAULT_EVAL_JUDGE_MODEL = "mistral-small-2603"


@dataclass(frozen=True)
class TenantRuntime:
    """The tenant settings needed while serving a request."""

    tracing_mode: str = DEFAULT_TRACING_MODE
    sovereignty_profile: str = EU_SOVEREIGN
    include_sovereign_models: bool = False
    workflow_http_timeout_max_seconds: float = DEFAULT_WORKFLOW_HTTP_TIMEOUT_LIMIT_SECONDS


DEFAULT_RUNTIME = TenantRuntime()

# A failed lookup is distinct from a tenant that simply has no settings row:
# an error must never widen privacy, so traces stay masked until the read
# succeeds again.
FAILSAFE_RUNTIME = TenantRuntime(tracing_mode="masked")

_cache: dict[uuid.UUID, tuple[TenantRuntime, float]] = {}


def invalidate(tenant_id: uuid.UUID) -> None:
    """Drop a tenant's cached settings (call after an admin edit)."""
    _cache.pop(tenant_id, None)


def clear() -> None:
    """Drop the whole cache (tests)."""
    _cache.clear()
    _platform_cache.clear()


async def get_tenant_runtime(db: AsyncSession, tenant_id: uuid.UUID) -> TenantRuntime:
    """Return the tenant's runtime settings, cached for _TTL_SECONDS."""
    now = time.monotonic()
    hit = _cache.get(tenant_id)
    if hit is not None and hit[1] > now:
        return hit[0]

    try:
        row = (
            await db.execute(
                select(
                    LLMSettings.tracing_mode,
                    LLMSettings.sovereignty_profile,
                    LLMSettings.include_sovereign_models,
                    Tenant.workflow_http_timeout_max_seconds,
                )
                .select_from(Tenant)
                .outerjoin(LLMSettings, LLMSettings.tenant_id == Tenant.id)
                .where(Tenant.id == tenant_id)
            )
        ).first()
    except Exception:
        return FAILSAFE_RUNTIME

    if row is None:
        return DEFAULT_RUNTIME

    runtime = TenantRuntime(
        tracing_mode=row[0] or DEFAULT_TRACING_MODE,
        sovereignty_profile=row[1] or EU_SOVEREIGN,
        include_sovereign_models=bool(row[2]),
        workflow_http_timeout_max_seconds=float(
            row[3] or DEFAULT_WORKFLOW_HTTP_TIMEOUT_LIMIT_SECONDS
        ),
    )
    _cache[tenant_id] = (runtime, now + _TTL_SECONDS)
    return runtime


@dataclass(frozen=True)
class PlatformRuntime:
    """Platform-wide settings for the internal/infra LLM calls (query
    routing, memory checks, reflection, etc.) and, separately, the eval-judge
    model -- neither is configured via any per-agent or per-tenant admin
    screen."""

    internal_model_eu_sovereign: str = DEFAULT_MODEL
    internal_model_frontier: str | None = None
    eval_judge_model_eu_sovereign: str = DEFAULT_EVAL_JUDGE_MODEL
    eval_judge_model_frontier: str | None = None
    vision_model_eu_sovereign: str = DEFAULT_MODEL
    vision_model_frontier: str | None = None


DEFAULT_PLATFORM_RUNTIME = PlatformRuntime()

_platform_cache: list[tuple[PlatformRuntime, float]] = []


def invalidate_platform() -> None:
    """Drop the cached platform LLM settings (call after a platform-staff edit)."""
    _platform_cache.clear()


async def get_platform_llm_runtime(db: AsyncSession) -> PlatformRuntime:
    """Return the platform-wide internal-model settings, cached for
    _TTL_SECONDS. Falls back to DEFAULT_MODEL (unfenced) if no platform admin
    has configured this yet -- matches today's hardcoded behavior exactly."""
    now = time.monotonic()
    if _platform_cache and _platform_cache[0][1] > now:
        return _platform_cache[0][0]

    try:
        row = (
            await db.execute(
                select(
                    PlatformLLMSettings.internal_model_eu_sovereign,
                    PlatformLLMSettings.internal_model_frontier,
                    PlatformLLMSettings.eval_judge_model_eu_sovereign,
                    PlatformLLMSettings.eval_judge_model_frontier,
                    PlatformLLMSettings.vision_model_eu_sovereign,
                    PlatformLLMSettings.vision_model_frontier,
                )
            )
        ).first()
    except Exception:
        return DEFAULT_PLATFORM_RUNTIME

    if row is None:
        return DEFAULT_PLATFORM_RUNTIME

    runtime = PlatformRuntime(
        internal_model_eu_sovereign=row[0] or DEFAULT_MODEL,
        internal_model_frontier=row[1],
        eval_judge_model_eu_sovereign=row[2] or DEFAULT_EVAL_JUDGE_MODEL,
        eval_judge_model_frontier=row[3],
        vision_model_eu_sovereign=row[4] or DEFAULT_MODEL,
        vision_model_frontier=row[5],
    )
    _platform_cache[:] = [(runtime, now + _TTL_SECONDS)]
    return runtime
