"""Tenant admin: report an issue to Sovren staff, see what you've reported,
and see "known issues" -- other tenants' reports staff have flagged public.

Complements the /admin/status split -- once raw infra internals are hidden
from tenant admins, this is how they tell us "is this broken on my end or
yours?" instead of watching a Postgres/Qdrant/Redis panel they can't act on.
"""
import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import AIAdminUser, DbSession, PlatformDb
from app.models import IssueReport
from app.domains.support.schemas import (
    IssueReportCreate,
    IssueReportOut,
    IssueReportStatus,
    PublicIssueReportOut,
)

router = APIRouter(prefix="/issue-reports", tags=["admin"])


@router.get("", response_model=list[IssueReportOut])
async def list_my_issue_reports(
    user: AIAdminUser, db: DbSession, status: IssueReportStatus | None = None
) -> list[IssueReport]:
    """This tenant's own reports, newest first (RLS-scoped), optionally
    filtered by status."""
    stmt = select(IssueReport).order_by(IssueReport.created_at.desc())
    if status is not None:
        stmt = stmt.where(IssueReport.status == status)
    rows = await db.scalars(stmt)
    return list(rows.all())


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
async def create_issue_report(
    body: IssueReportCreate, user: AIAdminUser, db: DbSession
) -> IssueReport:
    row = IssueReport(
        reported_by_user_id=user.id,
        subject=body.subject.strip(),
        description=body.description.strip(),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


@router.get("/{report_id}", response_model=IssueReportOut)
async def get_issue_report(report_id: uuid.UUID, user: AIAdminUser, db: DbSession) -> IssueReport:
    row = await db.get(IssueReport, report_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Issue report not found")
    return row
