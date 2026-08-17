"""Tenant admin: report an issue to Sovren staff, see what you've reported,
and see "known issues" -- other tenants' reports staff have flagged public.

Complements the /admin/status split -- once raw infra internals are hidden
from tenant admins, this is how they tell us "is this broken on my end or
yours?" instead of watching a Postgres/Qdrant/Redis panel they can't act on.
"""
import uuid

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from app.api.deps import AIAdminUser, DbSession, PlatformDb
from app.core.config import settings as app_settings
from app.core.rate_limit import limiter
from app.core.tenant_context import get_current_tenant
from app.models import Conversation, IssueReport, User
from app.domains.support.schemas import (
    IssueReportCreate,
    IssueReportOut,
    IssueReportStatus,
    PublicIssueReportOut,
)

router = APIRouter(prefix="/issue-reports", tags=["admin"])


def _to_out(report: IssueReport, reported_by_email: str) -> IssueReportOut:
    return IssueReportOut(
        id=report.id,
        subject=report.subject,
        description=report.description,
        status=report.status,
        reported_by_email=reported_by_email,
        is_public=report.is_public,
        conversation_id=report.conversation_id,
        created_at=report.created_at,
        updated_at=report.updated_at,
    )


@router.get("", response_model=list[IssueReportOut])
async def list_my_issue_reports(
    user: AIAdminUser, db: DbSession, status: IssueReportStatus | None = None
) -> list[IssueReportOut]:
    """This tenant's own reports, newest first (RLS-scoped -- the explicit
    tenant_id filter below is defense-in-depth, not the primary guard),
    optionally filtered by status."""
    stmt = (
        select(IssueReport, User.email)
        .join(User, User.id == IssueReport.reported_by_user_id)
        .where(IssueReport.tenant_id == get_current_tenant())
        .order_by(IssueReport.created_at.desc())
    )
    if status is not None:
        stmt = stmt.where(IssueReport.status == status)
    rows = (await db.execute(stmt)).all()
    return [_to_out(report, email) for report, email in rows]


@router.get("/known", response_model=list[PublicIssueReportOut])
async def list_known_issues(
    user: AIAdminUser, pdb: PlatformDb, status: IssueReportStatus | None = None
) -> list[IssueReport]:
    """"Known issues": reports staff have flagged public, across every
    tenant. Deliberately unscoped (PlatformDb) -- these are meant to be
    cross-tenant by design -- but PublicIssueReportOut strips tenant_id and
    reported_by_user_id so no tenant identity leaks to another tenant."""
    stmt = (
        select(IssueReport)
        .where(IssueReport.is_public.is_(True))
        .order_by(IssueReport.created_at.desc())
    )
    if status is not None:
        stmt = stmt.where(IssueReport.status == status)
    rows = await pdb.scalars(stmt)
    return list(rows.all())


@router.post("", response_model=IssueReportOut, status_code=201)
@limiter.limit(lambda: app_settings.rate_limit_actions)
async def create_issue_report(
    request: Request, body: IssueReportCreate, user: AIAdminUser, db: DbSession
) -> IssueReportOut:
    conversation_id = body.conversation_id
    if conversation_id is not None:
        owned = await db.scalar(
            select(Conversation.id).where(Conversation.id == conversation_id, Conversation.user_id == user.id)
        )
        if owned is None:
            raise HTTPException(status_code=400, detail="Conversation not found")

    row = IssueReport(
        reported_by_user_id=user.id,
        conversation_id=conversation_id,
        subject=body.subject.strip(),
        description=body.description.strip(),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return _to_out(row, user.email)


@router.get("/{report_id}", response_model=IssueReportOut)
async def get_issue_report(report_id: uuid.UUID, user: AIAdminUser, db: DbSession) -> IssueReportOut:
    stmt = (
        select(IssueReport, User.email)
        .join(User, User.id == IssueReport.reported_by_user_id)
        .where(IssueReport.id == report_id, IssueReport.tenant_id == get_current_tenant())
    )
    row = (await db.execute(stmt)).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Issue report not found")
    report, email = row
    return _to_out(report, email)
