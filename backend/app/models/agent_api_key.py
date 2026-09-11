import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

API_KEY_PREFIX = "sovren_sk_"


class AgentApiKey(Base):
    """A per-agent API key for machine-to-machine invocation.

    Each key is scoped to one agent slug within one tenant. The plaintext
    key is shown once on creation; only the SHA-256 hash is stored. The
    key travels in the Authorization header as `Bearer sovren_sk_...`,
    and the TenantMiddleware resolves the tenant from it before any
    route dependency runs.

    Not in RLS_TABLES: the middleware looks up the key via PlatformDb
    (no tenant in context yet), same reason as Session.
    """
    __tablename__ = "agent_api_keys"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_slug: Mapped[str] = mapped_column(String(50), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
