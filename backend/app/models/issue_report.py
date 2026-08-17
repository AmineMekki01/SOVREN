import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, false, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IssueReport(Base):
    """An issue a tenant admin flags to Sovren staff.

    Tenant-owned and RLS-scoped like everything else a customer admin
    creates: a tenant admin only ever sees their own tenant's reports. Staff
    triage across every tenant via the platform plane (unscoped, like the
    tenant roster).

    is_public: staff can flag a report as a "known issue" -- surfaced
    read-only, across every tenant, with tenant_id/reported_by_user_id
    stripped out (see PublicIssueReportOut) so marking one tenant's report
    public never reveals which tenant filed it to anyone else.
    """
    __tablename__ = "issue_reports"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reported_by_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True
    )
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text(), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="open")
    is_public: Mapped[bool] = mapped_column(Boolean(), nullable=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
