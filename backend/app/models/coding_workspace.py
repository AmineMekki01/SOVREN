"""Private coding sessions and bounded, inspectable operation history."""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PersonalCodingRepository(Base):
    """Owner-only Git connection, separate from organization connectors/secrets."""
    __tablename__ = 'personal_coding_repositories'
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('tenants.id', ondelete='CASCADE'), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    name: Mapped[str] = mapped_column(String(200))
    config: Mapped[dict] = mapped_column(JSON)
    credentials_encrypted: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CodingWorkspace(Base):
    __tablename__ = 'coding_workspaces'
    __table_args__ = (
        UniqueConstraint('conversation_id', name='uq_coding_workspace_conversation'),
        Index('uq_local_checkout_writer', 'personal_repository_id', unique=True,
              postgresql_where=text("execution_kind = 'local' AND status IN ('ready','provisioning','publishing','transferring')"),
              sqlite_where=text("execution_kind = 'local' AND status IN ('ready','provisioning','publishing','transferring')")),
        CheckConstraint('(connector_id IS NOT NULL) <> (personal_repository_id IS NOT NULL)', name='ck_coding_workspace_repository_scope'),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('tenants.id', ondelete='CASCADE'), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('conversations.id', ondelete='CASCADE'), index=True)
    connector_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('connectors.id', ondelete='RESTRICT'), nullable=True)
    personal_repository_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('personal_coding_repositories.id', ondelete='RESTRICT'), nullable=True)
    agent_slug: Mapped[str] = mapped_column(String(100))
    repository: Mapped[str] = mapped_column(String(300))
    base_branch: Mapped[str] = mapped_column(String(200))
    base_commit: Mapped[str] = mapped_column(String(64))
    working_branch: Mapped[str] = mapped_column(String(200))
    binding_hash: Mapped[str] = mapped_column(String(64))
    execution_kind: Mapped[str] = mapped_column(String(20), default='server', server_default='server')
    ownership_generation: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default='1')
    status: Mapped[str] = mapped_column(String(30), default='provisioning')
    publication_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    publication_revision: Mapped[str | None] = mapped_column(String(64), nullable=True)
    review_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CodingOperation(Base):
    __tablename__ = 'coding_operations'
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('tenants.id', ondelete='CASCADE'), index=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('coding_workspaces.id', ondelete='CASCADE'), index=True)
    operation: Mapped[str] = mapped_column(String(30))
    detail: Mapped[str] = mapped_column(Text, default='')
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    request: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    claim_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default='running')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CodingArtifact(Base):
    """Shared agent-generated artifact metadata; bytes live in the tenant S3 bucket."""
    __tablename__ = 'coding_artifacts'
    __table_args__ = (
        UniqueConstraint('workspace_id', 'artifact_id', name='uq_coding_artifact_local_id'),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('tenants.id', ondelete='CASCADE'), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('conversations.id', ondelete='CASCADE'), index=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('coding_workspaces.id', ondelete='CASCADE'), index=True)
    message_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('messages.id', ondelete='SET NULL'), nullable=True, index=True)
    artifact_id: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(30), default='screenshot')
    mime_type: Mapped[str] = mapped_column(String(100), default='application/octet-stream')
    file_size: Mapped[int] = mapped_column(Integer(), default=0)
    sha256: Mapped[str] = mapped_column(String(64))
    s3_bucket: Mapped[str] = mapped_column(String(255))
    s3_key: Mapped[str] = mapped_column(Text)
    shared: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text('true'))
    retention_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CodingProjectRepository(Base):
    __tablename__ = 'coding_project_repositories'
    __table_args__ = (
        UniqueConstraint('project_id', 'connector_id', 'agent_slug', name='uq_coding_project_repository'),
        UniqueConstraint('project_id', 'personal_repository_id', 'agent_slug', name='uq_coding_project_personal_repository'),
        CheckConstraint('(connector_id IS NOT NULL) <> (personal_repository_id IS NOT NULL)', name='ck_coding_project_repository_scope'),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('tenants.id', ondelete='CASCADE'), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('conversation_folders.id', ondelete='CASCADE'), index=True)
    connector_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('connectors.id', ondelete='CASCADE'), nullable=True)
    personal_repository_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('personal_coding_repositories.id', ondelete='CASCADE'), nullable=True)
    agent_slug: Mapped[str] = mapped_column(String(100))


class CodingRuntimeSession(Base):
    """Durable state for the standalone coding loop (one per conversation)."""
    __tablename__ = 'coding_runtime_sessions'

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('tenants.id', ondelete='CASCADE'), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey('conversations.id', ondelete='CASCADE'), unique=True, index=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey('coding_workspaces.id', ondelete='CASCADE'), index=True)
    agent_slug: Mapped[str] = mapped_column(String(100))
    model_id: Mapped[str] = mapped_column(String(100))
    reasoning_level: Mapped[str | None] = mapped_column(String(20), nullable=True)
    workflow: Mapped[str] = mapped_column(String(20), default='auto', server_default='auto')
    status: Mapped[str] = mapped_column(String(30), default='active', server_default='active')
    state: Mapped[dict] = mapped_column(JSON, default=dict, server_default='{}')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class CodingRuntimeEvent(Base):
    """Append-only runtime event log for resume, audit and UI replay."""
    __tablename__ = 'coding_runtime_events'
    __table_args__ = (UniqueConstraint('session_id', 'seq', name='uq_coding_runtime_event_seq'),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('tenants.id', ondelete='CASCADE'), index=True)
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey('coding_runtime_sessions.id', ondelete='CASCADE'), index=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(80))
    payload: Mapped[dict] = mapped_column(JSON, default=dict, server_default='{}')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
