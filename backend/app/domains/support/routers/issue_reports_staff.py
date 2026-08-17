"""Platform-plane endpoints: issue reports filed by tenant admins, across
every tenant. Unscoped (PlatformDb) like the tenant roster -- staff need
cross-tenant visibility RLS deliberately denies everyone else."""
import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import PlatformDb, PlatformStaff
from app.models import IssueReport, Tenant, User
from app.domains.support.schemas import (
    IssueReportStatus,
    IssueReportStatusUpdate,
    IssueReportVisibilityUpdate,
    PlatformIssueReportOut,
)

router = APIRouter(prefix="/platform/issue-reports", tags=["platform"])


def _to_out(report: IssueReport, tenant_name: str, reported_by_email: str) -> PlatformIssueReportOut:
    return PlatformIssueReportOut(
        id=report.id,
        subject=report.subject,
        description=report.description,
        status=report.status,
        is_public=report.is_public,
        conversation_id=report.conversation_id,
        created_at=report.created_at,
        updated_at=report.updated_at,
        tenant_id=report.tenant_id,
        tenant_name=tenant_name,
        reported_by_email=reported_by_email,
    )


async def _load_out(pdb, row: IssueReport) -> PlatformIssueReportOut:
    tenant = await pdb.get(Tenant, row.tenant_id)
    reporter = await pdb.get(User, row.reported_by_user_id)
    return _to_out(row, tenant.name if tenant else "", reporter.email if reporter else "")


@router.get("", response_model=list[PlatformIssueReportOut])
async def list_issue_reports(
    user: PlatformStaff,
    pdb: PlatformDb,
    status: IssueReportStatus | None = None,
) -> list[PlatformIssueReportOut]:
    """Every tenant's reports, newest first, optionally filtered by status."""
    stmt = (
        select(IssueReport, Tenant.name, User.email)
        .join(Tenant, Tenant.id == IssueReport.tenant_id)
        .join(User, User.id == IssueReport.reported_by_user_id)
        .order_by(IssueReport.created_at.desc())
    )
    if status is not None:
        stmt = stmt.where(IssueReport.status == status)

    rows = (await pdb.execute(stmt)).all()
    return [_to_out(report, tenant_name, reported_by_email) for report, tenant_name, reported_by_email in rows]


@router.patch("/{report_id}", response_model=PlatformIssueReportOut)
async def update_issue_report_status(
    report_id: uuid.UUID,
    body: IssueReportStatusUpdate,
    user: PlatformStaff,
    pdb: PlatformDb,
) -> PlatformIssueReportOut:
    row = await pdb.get(IssueReport, report_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Issue report not found")

    row.status = body.status
    await pdb.commit()
    await pdb.refresh(row)
    return await _load_out(pdb, row)


@router.patch("/{report_id}/visibility", response_model=PlatformIssueReportOut)
async def update_issue_report_visibility(
    report_id: uuid.UUID,
    body: IssueReportVisibilityUpdate,
    user: PlatformStaff,
    pdb: PlatformDb,
) -> PlatformIssueReportOut:
    """Flag/unflag a report as a "known issue" -- visible read-only, without
    tenant identity, to every tenant admin once public."""
    row = await pdb.get(IssueReport, report_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Issue report not found")

    row.is_public = body.is_public
    await pdb.commit()
    await pdb.refresh(row)
    return await _load_out(pdb, row)
