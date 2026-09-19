import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Tenant(Base):
    """A customer organization. The hard isolation boundary for all tenant-owned data."""
    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="active")

    contract_price_eur: Mapped[float] = mapped_column(
        Float(), nullable=False, server_default="0"
    )
    # Platform-staff-managed entitlement. Tenant admins may request an
    # increase, but cannot raise this guardrail themselves.
    workflow_http_timeout_max_seconds: Mapped[float] = mapped_column(
        Float(), nullable=False, server_default="120"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
