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

    platform_fee_eur: Mapped[float] = mapped_column(
        Float(), nullable=False, server_default="0"
    )
    seat_price_eur: Mapped[float] = mapped_column(
        Float(), nullable=False, server_default="0"
    )
    plus_allowance_eur_per_seat: Mapped[float] = mapped_column(
        Float(), nullable=False, server_default="6"
    )
    pro_allowance_eur_per_seat: Mapped[float] = mapped_column(
        Float(), nullable=False, server_default="3"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
