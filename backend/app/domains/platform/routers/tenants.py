"""Platform-plane endpoints: the customer tenant roster."""
import logging
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import func, select

from app.api.deps import DbSession, PlatformDb, PlatformStaff
from app.core.rate_limit import limiter
from app.core.tenant_settings_cache import invalidate
from app.models import (
    Conversation,
    KnowledgeSource,
    LLMSettings,
    Message,
    Tenant,
    TenantCreditPlan,
    TokenUsage,
    User,
)
from app.core.config import settings
from app.core.pricing import COST_MARKUP, MIN_CONTRACT_PRICE_EUR, credits_to_eur, eur_to_credits
from app.domains.platform.schemas import (
    TenantBilling,
    TenantBillingUpdate,
    TenantCreditPreview,
    TenantMetrics,
    TenantOut,
    TenantPurgeRequest,
    TenantPurgeResponse,
    TenantStatusUpdate,
    TenantWorkflowHttpSettingsUpdate,
)

router = APIRouter(prefix="/platform/tenants", tags=["platform"])
logger = logging.getLogger(__name__)

_USAGE_WINDOW_DAYS = 30


async def _counts_by_tenant(db, model) -> dict[uuid.UUID, int]:
    """COUNT(*) grouped by tenant_id for one table, in a single query.

    Grouping rather than one query per tenant keeps this O(tables) instead of
    O(tables x tenants), which matters once the roster is more than a handful.
    """
    rows = await db.execute(
        select(model.tenant_id, func.count()).group_by(model.tenant_id)
    )
    return {tid: n for tid, n in rows.all() if tid is not None}


@router.get("", response_model=list[TenantOut])
async def list_tenants(user: PlatformStaff, db: DbSession, pdb: PlatformDb) -> list[TenantOut]:
    """Every customer tenant, with usage aggregates. Newest first."""
    tenants = list(
        (await db.execute(select(Tenant).order_by(Tenant.created_at.desc()))).scalars().all()
    )
    if not tenants:
        return []

    users = await _counts_by_tenant(pdb, User)
    conversations = await _counts_by_tenant(pdb, Conversation)
    messages = await _counts_by_tenant(pdb, Message)
    documents = await _counts_by_tenant(pdb, KnowledgeSource)

    since = datetime.now(timezone.utc) - timedelta(days=_USAGE_WINDOW_DAYS)
    provider_cost_eur_expr = func.coalesce(
        TokenUsage.provider_cost_eur,
        TokenUsage.estimated_cost_usd * settings.usd_to_eur_rate,
    )
    billed_cost_eur_expr = func.coalesce(
        TokenUsage.billed_cost_eur,
        TokenUsage.estimated_cost_usd * settings.usd_to_eur_rate * COST_MARKUP,
    )
    usage_rows = await pdb.execute(
        select(
            TokenUsage.tenant_id,
            func.coalesce(func.sum(TokenUsage.total_tokens), 0),
            func.coalesce(func.sum(TokenUsage.estimated_cost_usd), 0.0),
            func.coalesce(func.sum(provider_cost_eur_expr), 0.0),
            func.coalesce(func.sum(billed_cost_eur_expr), 0.0),
        )
        .where(TokenUsage.created_at >= since)
        .group_by(TokenUsage.tenant_id)
    )
    usage = {tid: (int(tok), float(cost), float(provider_eur), float(billed_eur))
             for tid, tok, cost, provider_eur, billed_eur in usage_rows.all() if tid}

    activity_rows = await pdb.execute(
        select(Message.tenant_id, func.max(Message.created_at)).group_by(Message.tenant_id)
    )
    last_activity = {tid: ts for tid, ts in activity_rows.all() if tid is not None}

    profile_rows = await pdb.execute(
        select(LLMSettings.tenant_id, LLMSettings.sovereignty_profile)
    )
    profiles = {tid: p for tid, p in profile_rows.all() if tid is not None}

    fx = settings.usd_to_eur_rate

    out: list[TenantOut] = []
    for t in tenants:
        tokens, cost, cogs_eur, billed_eur = usage.get(t.id, (0, 0.0, 0.0, 0.0))
        seats = users.get(t.id, 0)
        mrr = t.contract_price_eur
        margin = mrr - cogs_eur
        credits_used = eur_to_credits(billed_eur)
        credits_value_eur = round(credits_to_eur(credits_used), 2)
        out.append(
            TenantOut(
                id=t.id,
                slug=t.slug,
                name=t.name,
                status=t.status,
                created_at=t.created_at,
                workflow_http_timeout_max_seconds=t.workflow_http_timeout_max_seconds,
                sovereignty_profile=profiles.get(t.id) or "eu_sovereign",
                metrics=TenantMetrics(
                    users=users.get(t.id, 0),
                    conversations=conversations.get(t.id, 0),
                    messages=messages.get(t.id, 0),
                    documents=documents.get(t.id, 0),
                    tokens_30d=tokens,
                    cost_30d_usd=round(cost, 4),
                    credits_used_30d=credits_used,
                    credits_value_eur_30d=credits_value_eur,
                    last_activity_at=last_activity.get(t.id),
                ),
                billing=TenantBilling(
                    contract_price_eur=t.contract_price_eur,
                    seats=seats,
                    mrr_eur=round(mrr, 2),
                    cogs_30d_eur=round(cogs_eur, 4),
                    margin_eur=round(margin, 2),
                    margin_pct=round(100 * margin / mrr, 1) if mrr > 0 else None,
                    fx_rate=fx,
                ),
            )
        )
    return out


@router.get("/{tenant_id}/credit-preview", response_model=TenantCreditPreview)
async def preview_tenant_credit_change(
    tenant_id: uuid.UUID,
    contract_price_eur: float,
    user: PlatformStaff,
    db: PlatformDb,
) -> TenantCreditPreview:
    """What a proposed contract-price change would do to this tenant's
    credit cap, before actually saving it via update_tenant_billing.

    Usage is computed fresh here rather than via get_tenant_month_spend
    (used by credit enforcement and the tenant's own usage dashboard):
    that helper reads through tenant_scoped_session, whose RLS policy scopes
    to the *calling* session's own tenant -- for platform staff that's their
    own Sovren tenant, not the arbitrary tenant_id in this URL, so it would
    silently return 0 for every other tenant. This uses PlatformDb (RLS
    bypassed) instead, same reasoning as update_tenant_billing below.

    Deliberately calendar-month-to-date, matching what actually gates a
    cutoff -- the tenant list's credits_used_30d is a rolling 30-day window
    and would show a different, misleading number here.
    """
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")

    month_start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    fx = settings.usd_to_eur_rate
    billed_cost_eur_expr = func.coalesce(
        TokenUsage.billed_cost_eur,
        TokenUsage.estimated_cost_usd * fx * COST_MARKUP,
    )
    used_eur = await db.scalar(
        select(func.coalesce(func.sum(billed_cost_eur_expr), 0.0)).where(
            TokenUsage.tenant_id == tenant_id,
            TokenUsage.created_at >= month_start,
        )
    )
    used_eur = float(used_eur or 0.0)

    plan = await db.scalar(select(TenantCreditPlan).where(TenantCreditPlan.tenant_id == tenant_id))
    current_cap_eur = credits_to_eur(plan.monthly_credits) if plan else 0.0
    # Never advertise legacy overage flags as active: the credit enforcer
    # blocks at the included cap until settlement/invoicing exists.
    overage_enabled = False

    new_monthly_credits = eur_to_credits(contract_price_eur)
    new_cap_eur = credits_to_eur(new_monthly_credits)

    return TenantCreditPreview(
        used_eur=round(used_eur, 2),
        current_cap_eur=round(current_cap_eur, 2),
        new_cap_eur=round(new_cap_eur, 2),
        new_monthly_credits=new_monthly_credits,
        overage_enabled=overage_enabled,
        would_exceed_cap=used_eur > new_cap_eur,
    )


@router.patch("/{tenant_id}/billing", response_model=TenantOut)
async def update_tenant_billing(
    tenant_id: uuid.UUID,
    body: TenantBillingUpdate,
    user: PlatformStaff,
    db: PlatformDb,
) -> TenantOut:
    """Set what a tenant pays.

    Negotiated per tenant, so this writes the number directly rather than
    assigning a named plan. Model access is NOT gated by price yet -- the
    catalogue is still fenced only by sovereignty profile -- so a cheap
    contract can still select an expensive model. That gap is deliberate for
    now and is the thing to close before list pricing exists, because COGS per
    user varies ~75x across the catalogue.

    The contract price also funds the tenant's Sovren-credit pool: the euros
    they pay literally buy their monthly credits at the platform-wide fixed
    rate, so re-pricing a contract re-provisions `TenantCreditPlan.monthly_credits`
    here rather than leaving the tenant's own admin to separately notice and
    update it. `alert_threshold_pct` remains the tenant's setting. Overage is
    forcibly disabled because the platform does not yet have a settlement or
    invoicing ledger for it; a legacy flag must never turn unlimited spend
    back on when an operator changes a contract.

    Uses PlatformDb (RLS-bypassing), not DbSession: this writes a
    TenantCreditPlan row -- an RLS-protected, tenant-owned table -- for
    whatever tenant_id is in the URL, which is essentially never the calling
    platform staff member's own tenant. A tenant-scoped DbSession stamps
    app.tenant_id to the caller's own tenant, so the INSERT/UPDATE here would
    violate the RLS policy on every tenant but the operator's own.
    """
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")

    if 0 < body.contract_price_eur < MIN_CONTRACT_PRICE_EUR:
        raise HTTPException(
            status_code=400,
            detail=f"Contract price must be €0 (no contract) or at least €{MIN_CONTRACT_PRICE_EUR:.0f}/month.",
        )

    tenant.contract_price_eur = body.contract_price_eur

    monthly_credits = eur_to_credits(body.contract_price_eur)
    plan = await db.scalar(select(TenantCreditPlan).where(TenantCreditPlan.tenant_id == tenant_id))
    if plan is None:
        db.add(TenantCreditPlan(tenant_id=tenant_id, monthly_credits=monthly_credits))
    else:
        plan.monthly_credits = monthly_credits
        plan.overage_enabled = False

    await db.commit()
    await db.refresh(tenant)

    return TenantOut(
        id=tenant.id,
        slug=tenant.slug,
        name=tenant.name,
        status=tenant.status,
        created_at=tenant.created_at,
        workflow_http_timeout_max_seconds=tenant.workflow_http_timeout_max_seconds,
        billing=TenantBilling(
            contract_price_eur=tenant.contract_price_eur,
        ),
    )


@router.patch("/{tenant_id}", response_model=TenantOut)
async def update_tenant_status(
    tenant_id: uuid.UUID,
    body: TenantStatusUpdate,
    user: PlatformStaff,
    db: DbSession,
) -> TenantOut:
    """Suspend or reactivate a customer.

    Suspension is reversible and touches only the tenants row, it does not
    delete data. Deleting a tenant is deliberately not exposed here: it would
    destroy a customer's entire workspace behind one click, and it needs a
    purge flow (Postgres rows, Qdrant vectors, Langfuse traces) rather than a
    status change.
    """
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")

    tenant.status = body.status
    await db.commit()
    await db.refresh(tenant)

    return TenantOut(
        id=tenant.id,
        slug=tenant.slug,
        name=tenant.name,
        status=tenant.status,
        created_at=tenant.created_at,
        workflow_http_timeout_max_seconds=tenant.workflow_http_timeout_max_seconds,
    )


@router.patch("/{tenant_id}/workflow-http-settings", response_model=TenantOut)
async def update_tenant_workflow_http_settings(
    tenant_id: uuid.UUID,
    body: TenantWorkflowHttpSettingsUpdate,
    user: PlatformStaff,
    db: PlatformDb,
) -> TenantOut:
    """Approve a bounded HTTP timeout maximum for one tenant only.

    This is deliberately on the platform plane: tenant admins can request an
    increase but cannot grant themselves a longer-lived outbound connection.
    """
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")

    previous_limit = tenant.workflow_http_timeout_max_seconds
    tenant.workflow_http_timeout_max_seconds = body.max_timeout_seconds
    await db.commit()
    await db.refresh(tenant)
    invalidate(tenant.id)
    logger.info(
        "Platform staff updated workflow HTTP timeout entitlement tenant_id=%s actor_id=%s previous=%s current=%s",
        tenant.id, user.id, previous_limit, tenant.workflow_http_timeout_max_seconds,
    )
    return TenantOut(
        id=tenant.id,
        slug=tenant.slug,
        name=tenant.name,
        status=tenant.status,
        created_at=tenant.created_at,
        workflow_http_timeout_max_seconds=tenant.workflow_http_timeout_max_seconds,
    )


@router.post("/{tenant_id}/purge", response_model=TenantPurgeResponse)
@limiter.limit(lambda: settings.rate_limit_actions)
async def purge_tenant(
    request: Request,
    tenant_id: uuid.UUID,
    body: TenantPurgeRequest,
    user: PlatformStaff,
    db: DbSession,
) -> TenantPurgeResponse:
    """Permanently erase a tenant: Langfuse traces, Qdrant vectors, S3
    objects, and every Postgres row. Irreversible -- requires typing the
    tenant's own slug back as confirmation, the same "type to confirm"
    pattern this codebase already uses elsewhere for destructive actions.

    Runs as a background Celery task (`app.domains.platform.tasks.purge_tenant`)
    since walking every RLS-scoped table plus two external systems is too
    slow for a request/response cycle. The tenant simply disappearing from
    the roster (`GET /platform/tenants`) is the completion signal -- no
    separate job-status endpoint exists elsewhere in this app to mirror.
    """
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")

    if body.confirm_slug != tenant.slug:
        raise HTTPException(
            status_code=400,
            detail="Confirmation text does not match this tenant's slug",
        )

    from app.domains.platform.tasks import purge_tenant as purge_tenant_task

    task = purge_tenant_task.delay(tenant_id=str(tenant_id))
    return TenantPurgeResponse(task_id=task.id)
