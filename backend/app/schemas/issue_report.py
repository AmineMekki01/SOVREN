from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

IssueReportStatus = Literal["open", "investigating", "resolved", "closed"]


class IssueReportCreate(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=4000)


class IssueReportOut(BaseModel):
    """Returned to the reporting tenant's own admins."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    subject: str
    description: str
    status: IssueReportStatus
    created_at: datetime
    updated_at: datetime


class PlatformIssueReportOut(IssueReportOut):
    """Adds who/where and the public flag -- only ever returned to Sovren staff."""

    tenant_id: UUID
    tenant_name: str
    reported_by_email: str
    is_public: bool


class PublicIssueReportOut(BaseModel):
    """A "known issue": a report staff flagged public, shown read-only to
    every tenant admin. Deliberately excludes tenant_id/reported_by_email --
    marking one tenant's report public must never reveal to other tenants
    which customer filed it."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    subject: str
    description: str
    status: IssueReportStatus
    created_at: datetime
    updated_at: datetime


class IssueReportStatusUpdate(BaseModel):
    status: IssueReportStatus


class IssueReportVisibilityUpdate(BaseModel):
    is_public: bool
