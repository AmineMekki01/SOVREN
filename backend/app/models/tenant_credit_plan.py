import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TenantCreditPlan(Base):
    """A tenant's monthly Sovren-credit subscription -- one row per tenant.
    No row for a tenant means unlimited/no gating, matching the "0 means
    unlimited" convention already used for the old plus/pro allowances."""
    __tablename__ = "tenant_credit_plans"
    __table_args__ = (
        UniqueConstraint("tenant_id", name="uq_tenant_credit_plans_tenant"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    monthly_credits: Mapped[int] = mapped_column(Integer(), nullable=False)
    alert_threshold_pct: Mapped[int] = mapped_column(Integer(), nullable=False, server_default="80")
    overage_enabled: Mapped[bool] = mapped_column(Boolean(), nullable=False, server_default="0")
    # Billed-EUR cost claimed by requests that are still streaming and haven't
    # recorded their real usage yet. Read alongside this month's recorded
    # spend when deciding whether a new request would push the tenant over
    # its cap -- closes the race where two concurrent requests both read the
    # same pre-write spend total and both pass the same cutoff check (see
    # reserve_tenant_credit / release_tenant_credit_reservation in chat.py).
    # Always released in a finally, so it self-corrects; a reservation only
    # survives permanently if the worker is killed before that finally runs
    # accepted as a known, rare ceiling rather than building a TTL-based
    # reaper for it.
    reserved_eur: Mapped[float] = mapped_column(Float(), nullable=False, server_default="0")
    threshold_alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cutoff_alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
