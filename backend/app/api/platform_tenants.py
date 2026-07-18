"""Platform-plane endpoints: the customer tenant roster."""
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select

from app.api.deps import DbSession, PlatformDb, PlatformStaff
from app.models import (
    Conversation,
    KnowledgeSource,
    LLMSettings,
    Message,
    Tenant,
    TokenUsage,
    User,
)
from app.schemas.tenant import TenantMetrics, TenantOut, TenantStatusUpdate

router = APIRouter(prefix="/platform/tenants", tags=["platform"])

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
    usage_rows = await pdb.execute(
        select(
            TokenUsage.tenant_id,
            func.coalesce(func.sum(TokenUsage.total_tokens), 0),
            func.coalesce(func.sum(TokenUsage.estimated_cost_usd), 0.0),
        )
        .where(TokenUsage.created_at >= since)
        .group_by(TokenUsage.tenant_id)
    )
    usage = {tid: (int(tok), float(cost)) for tid, tok, cost in usage_rows.all() if tid}

    activity_rows = await pdb.execute(
        select(Message.tenant_id, func.max(Message.created_at)).group_by(Message.tenant_id)
    )
    last_activity = {tid: ts for tid, ts in activity_rows.all() if tid is not None}

    profile_rows = await pdb.execute(
        select(LLMSettings.tenant_id, LLMSettings.sovereignty_profile)
    )
    profiles = {tid: p for tid, p in profile_rows.all() if tid is not None}

    out: list[TenantOut] = []
    for t in tenants:
        tokens, cost = usage.get(t.id, (0, 0.0))
        out.append(
            TenantOut(
                id=t.id,
                slug=t.slug,
                name=t.name,
                status=t.status,
                created_at=t.created_at,
                sovereignty_profile=profiles.get(t.id) or "eu_sovereign",
                metrics=TenantMetrics(
                    users=users.get(t.id, 0),
                    conversations=conversations.get(t.id, 0),
                    messages=messages.get(t.id, 0),
                    documents=documents.get(t.id, 0),
                    tokens_30d=tokens,
                    cost_30d_usd=round(cost, 4),
                    last_activity_at=last_activity.get(t.id),
                ),
            )
        )
    return out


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
    )
