import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TenantSSOConfig(Base):
    """Tenant SSO configuration model"""

    __tablename__ = "tenant_sso_config"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    provider_name: Mapped[str] = mapped_column(String(100), nullable=False, server_default="")
    client_id: Mapped[str] = mapped_column(String(255), nullable=False, server_default="")
    client_secret_encrypted: Mapped[str | None] = mapped_column(Text(), nullable=True)
    issuer_url: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    enabled: Mapped[bool] = mapped_column(Boolean(), nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
