"""initial schema, multi-tenant foundation (tables, default tenant, RLS)

Consolidated single migration for the pre-deployment dev database. Creates every
table, seeds the default tenant, applies composite per-tenant uniqueness and
foreign keys, and enables Row-Level Security.

Revision ID: 0001
Revises:
"""
import uuid
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.core.config import settings
from app.db.rls import apply_rls, remove_rls

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DEFAULT_TENANT_ID = settings.default_tenant_id

OWNED = [
    "users", "agent_settings", "agent_versions", "agent_workflows", "agent_skills",
    "skills", "agent_memories",
    "agent_eval_tests", "agent_eval_test_sets", "agent_eval_runs", "agent_eval_results",
    "agent_eval_schedules", "conversations", "conversation_folders", "messages",
    "chat_attachments", "message_feedback", "feedback_attachments", "connectors",
    "secrets", "knowledge_sources", "token_usage", "upload_settings",
]

NOT_NULL = [
    "users", "agent_settings", "agent_versions", "agent_workflows", "agent_skills",
    "skills", "agent_memories",
    "agent_eval_tests", "agent_eval_test_sets", "agent_eval_runs", "agent_eval_results",
    "agent_eval_schedules", "conversations", "conversation_folders", "messages",
    "chat_attachments", "message_feedback", "feedback_attachments", "connectors",
    "secrets", "knowledge_sources", "token_usage", "upload_settings",
    "llm_settings",
]

SLUG_TABLES = ["agent_settings", "connectors", "knowledge_sources", "secrets"]


def upgrade() -> None:
    # ===== base tables =====
    # users
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("first_name", sa.String(length=100), nullable=True),
        sa.Column("last_name", sa.String(length=100), nullable=True),
        sa.Column("occupation", sa.String(length=100), nullable=True),
        sa.Column("role", sa.String(length=20), nullable=False, server_default="user"),
        sa.Column("is_platform_staff", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("invited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invite_accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tokens_revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("refresh_token_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("refresh_token_rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("preferred_language", sa.String(length=5), nullable=False, server_default="fr"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    # conversations
    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=255), nullable=True),
        sa.Column("entry_agent", sa.String(length=50), nullable=True),
        sa.Column("channel", sa.String(length=20), nullable=False, server_default="chat"),
        sa.Column("history_summary", sa.Text(), nullable=True),
        sa.Column("history_summary_message_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("history_summary_fold_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("history_summary_source_hash", sa.String(64), nullable=True),
        sa.Column("history_summary_partial_chars", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("history_summary_revision", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "shared_from_conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "shared_by_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("shared_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("shared_base_message_count", sa.Integer(), nullable=True),
    )
    op.create_index("ix_conversations_user_id", "conversations", ["user_id"])
    op.create_index(
        "ix_conversations_shared_from_conversation_id",
        "conversations",
        ["shared_from_conversation_id"],
    )
    op.create_index(
        "ix_conversations_shared_by_user_id",
        "conversations",
        ["shared_by_user_id"],
    )

    # messages
    op.create_table(
        "messages",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="success"),
        sa.Column("error_category", sa.String(length=50), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("agent_id", sa.String(length=50), nullable=True),
        sa.Column("agent_type", sa.String(length=50), nullable=True),
        sa.Column("citations", sa.JSON(), nullable=True),
        sa.Column("tool_calls_log", sa.JSON(), nullable=True),
        sa.Column("workflow_runs", sa.JSON(), nullable=True),
        sa.Column("trace_url", sa.String(length=500), nullable=True),
        sa.Column("chart_data", sa.JSON(), nullable=True),
        sa.Column("analysis_results", sa.JSON(), nullable=True),
        sa.Column("pending_question", sa.JSON(), nullable=True),
        sa.Column("contract_review", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("ix_messages_conversation_id", "messages", ["conversation_id"])

    # agent_settings
    op.create_table(
        "agent_settings",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("slug", sa.String(length=50), nullable=False, unique=True),
        sa.Column("name", sa.String(length=100), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("llm_model", sa.String(length=100), nullable=True),
        sa.Column("system_prompt", sa.Text(), nullable=True),
        sa.Column("retrieval_top_k", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("retrieval_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("web_search_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("web_search_max_results", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("jira_tickets_limit", sa.Integer(), nullable=False, server_default="20"),
        sa.Column("connected_sources", sa.JSON(), nullable=True, server_default="[]"),
        sa.Column("connected_connectors", sa.JSON(), nullable=True, server_default="[]"),
        sa.Column("tools", sa.JSON(), nullable=True, server_default="[]"),
        sa.Column("extensions", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("suggested_prompts", sa.JSON(), nullable=True, server_default="[]"),
        sa.Column("is_orchestrator", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_router", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("routes_to", sa.JSON(), nullable=True),
        sa.Column("visibility", sa.String(length=20), nullable=False, server_default="all"),
        sa.Column("agent_type", sa.String(length=20), nullable=False, server_default="standard"),
        sa.Column("research_config", sa.JSON(), nullable=True),
        sa.Column("legal_config", sa.JSON(), nullable=True),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
        sa.Column("allow_uploads", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("allowed_users", sa.JSON(), nullable=True, server_default="[]"),
        sa.Column("draft_config", sa.JSON(), nullable=True),
        sa.Column("is_published", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_version_id", sa.Uuid(), nullable=True),
        sa.Column("beta_users", sa.JSON(), nullable=True, server_default="[]"),
        sa.Column("memory_enabled", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("memory_verification_policy", sa.String(length=20), nullable=False, server_default="always"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION agent_settings_set_updated_at()
        RETURNS trigger AS $$
        BEGIN
            NEW.updated_at = now();
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_agent_settings_updated_at
        BEFORE UPDATE ON agent_settings
        FOR EACH ROW
        EXECUTE FUNCTION agent_settings_set_updated_at();
        """
    )

    # agent_versions
    op.create_table(
        "agent_versions",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "agent_settings_id",
            sa.Uuid(),
            sa.ForeignKey("agent_settings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_agent_versions_agent_settings_id",
        "agent_versions",
        ["agent_settings_id"],
    )
    op.create_index(
        "ix_agent_versions_version_number",
        "agent_versions",
        ["agent_settings_id", "version_number"],
        unique=True,
    )

    # FK from agent_settings to agent_versions
    op.create_foreign_key(
        "fk_agent_settings_published_version",
        "agent_settings",
        "agent_versions",
        ["published_version_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # secrets
    op.create_table(
        "secrets",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("slug", sa.String(length=50), nullable=False, unique=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("secret_type", sa.Enum("s3", "gdrive", "notion", "jira", "custom", "slack", "snowflake", "smtp", "mcp", "git", name="secret_type"), nullable=False),
        sa.Column("credentials_encrypted", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )

    # connectors
    op.create_table(
        "connectors",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("slug", sa.String(length=50), nullable=False, unique=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("connector_type", sa.Enum("notion", "s3", "jira", "gdrive", "slack", "snowflake", "smtp", "mcp", "git", name="connector_type"), nullable=False),
        sa.Column("secret_id", sa.Uuid(), nullable=True),
        sa.Column("config", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_foreign_key(
        "fk_connectors_secret",
        "connectors",
        "secrets",
        ["secret_id"],
        ["id"],
    )
    # Lets the Slack webhook resolve team_id -> tenant_id before any tenant
    # context exists, so it must be readable independent of RLS -- it's on
    # connectors.config (plain JSON), not the encrypted secret.
    op.create_index(
        "ix_connectors_slack_team_id",
        "connectors",
        [sa.text("(config->>'team_id')")],
        unique=True,
        postgresql_where=sa.text("connector_type = 'slack'"),
    )

    # knowledge_sources
    op.create_table(
        "knowledge_sources",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("slug", sa.String(length=50), nullable=False, unique=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column(
            "source_type",
            sa.Enum("notion", "s3", "gdrive", name="knowledge_source_type"),
            nullable=False,
        ),
        sa.Column("config", sa.JSON(), nullable=True, server_default="{}"),
        sa.Column(
            "status",
            sa.Enum("pending", "syncing", "ready", "error", "partial", name="knowledge_source_status"),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("connector_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_foreign_key(
        "fk_knowledge_sources_connector",
        "knowledge_sources",
        "connectors",
        ["connector_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # upload_settings
    op.create_table(
        "upload_settings",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("s3_connector_id", sa.Uuid(), nullable=True),
        sa.Column("s3_bucket", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("s3_base_prefix", sa.String(length=500), nullable=False, server_default="uploads/"),
        sa.Column("retention_days", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("max_file_size_mb", sa.Integer(), nullable=False, server_default="25"),
        sa.Column("encryption", sa.String(length=20), nullable=False, server_default="AES256"),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_foreign_key(
        "fk_upload_settings_connector",
        "upload_settings",
        "connectors",
        ["s3_connector_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # chat_attachments
    op.create_table(
        "chat_attachments",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("message_id", sa.Uuid(), nullable=True),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=100), nullable=True),
        sa.Column("file_size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("s3_bucket", sa.String(length=255), nullable=False),
        sa.Column("s3_key", sa.Text(), nullable=False),
        sa.Column("extracted_text", sa.Text(), nullable=True),
        sa.Column("extraction_status", sa.String(length=20), nullable=True),
        sa.Column("retention_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("ix_chat_attachments_conversation_id", "chat_attachments", ["conversation_id"])
    op.create_index("ix_chat_attachments_user_id", "chat_attachments", ["user_id"])
    op.create_index("ix_chat_attachments_message_id", "chat_attachments", ["message_id"])
    op.create_foreign_key(
        "fk_chat_attachments_message",
        "chat_attachments",
        "messages",
        ["message_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.create_table(
        "agent_workflows",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("slug", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("trigger_description", sa.Text(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("assigned_agent_slugs", sa.JSON(), nullable=True, server_default="[]"),
        sa.Column("definition", sa.JSON(), nullable=True),
        sa.Column("draft_definition", sa.JSON(), nullable=True),
        sa.Column("is_published", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_version_id", sa.Uuid(), nullable=True),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_run_skipped_steps", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_table(
        "tenants",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("slug", sa.String(50), nullable=False, unique=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("contract_price_eur", sa.Float(), nullable=False, server_default="0"),
        sa.Column("workflow_http_timeout_max_seconds", sa.Float(), nullable=False, server_default="120"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.bulk_insert(
        sa.table(
            "tenants",
            sa.column("id", sa.Uuid()), sa.column("slug", sa.String),
            sa.column("name", sa.String), sa.column("status", sa.String),
        ),
        [{"id": uuid.UUID(DEFAULT_TENANT_ID), "slug": "default", "name": "Default", "status": "active"}],
    )

    op.create_table(
        "tool_definitions",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("handler_key", sa.String(length=100), nullable=False),
        sa.Column("connector_slug", sa.String(length=100), nullable=True),
        sa.Column("resource_scope", sa.JSON(), nullable=True),
        sa.Column("input_schema", sa.JSON(), nullable=True),
        sa.Column("category", sa.String(length=50), nullable=False, server_default="General"),
        sa.Column("read_only", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("tenant_id", "slug", name="uq_tool_definitions_tenant_slug"),
    )

    # agent_workflow_versions
    op.create_table(
        "agent_workflow_versions",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "agent_workflow_id",
            sa.Uuid(),
            sa.ForeignKey("agent_workflows.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("definition", sa.JSON(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("ix_agent_workflow_versions_tenant_id", "agent_workflow_versions", ["tenant_id"])
    op.create_index("ix_agent_workflow_versions_agent_workflow_id", "agent_workflow_versions", ["agent_workflow_id"])
    op.create_index(
        "uq_agent_workflow_versions_number",
        "agent_workflow_versions",
        ["agent_workflow_id", "version_number"],
        unique=True,
    )
    op.create_foreign_key(
        "fk_agent_workflows_published_version",
        "agent_workflows",
        "agent_workflow_versions",
        ["published_version_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # workflow_paused_runs
    op.create_table(
        "workflow_paused_runs",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "conversation_id", sa.Uuid(), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "agent_workflow_id", sa.Uuid(), sa.ForeignKey("agent_workflows.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "workflow_version_id", sa.Uuid(),
            sa.ForeignKey("agent_workflow_versions.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column("message_id", sa.Uuid(), sa.ForeignKey("messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("paused_at_node_id", sa.String(length=100), nullable=False),
        sa.Column("variables", sa.JSON(), nullable=False),
        sa.Column("skipped_node_ids", sa.JSON(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
    )
    op.create_index("ix_workflow_paused_runs_tenant_id", "workflow_paused_runs", ["tenant_id"])
    op.create_index(
        "uq_workflow_paused_runs_conversation", "workflow_paused_runs", ["conversation_id"], unique=True
    )

    # tenant_credit_plans
    op.create_table(
        "tenant_credit_plans",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("monthly_credits", sa.Integer(), nullable=False),
        sa.Column("alert_threshold_pct", sa.Integer(), nullable=False, server_default="80"),
        sa.Column("overage_enabled", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("reserved_eur", sa.Float(), nullable=False, server_default="0"),
        sa.Column("threshold_alerted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cutoff_alerted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_tenant_credit_plans_tenant_id", "tenant_credit_plans", ["tenant_id"])
    op.create_unique_constraint("uq_tenant_credit_plans_tenant", "tenant_credit_plans", ["tenant_id"])

    # notifications
    op.create_table(
        "notification_batches",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("audience", sa.String(20), nullable=False),
        sa.Column("type", sa.String(50), nullable=False),
        sa.Column("idempotency_key", sa.String(100)),
        sa.Column("payload_hash", sa.String(64)),
        sa.Column("recipient_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_notification_batch_idempotency"),
    )
    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category", sa.String(length=20), nullable=False, server_default="admin"),
        sa.Column("type", sa.String(length=50), nullable=False),
        sa.Column("priority", sa.String(20), nullable=False, server_default="normal"),
        sa.Column("action", sa.String(40), nullable=False, server_default="none"),
        sa.Column("batch_id", sa.Uuid(), sa.ForeignKey("notification_batches.id", ondelete="SET NULL")),
        sa.Column("agent_slug", sa.String(length=50), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_notifications_tenant_id", "notifications", ["tenant_id"])
    op.create_index("ix_notifications_conversation_id", "notifications", ["conversation_id"])
    op.create_index("ix_notifications_batch_id", "notifications", ["batch_id"])
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])
    op.create_index(
        "ix_notifications_user_category_created_at",
        "notifications",
        ["user_id", "category", "created_at"],
    )
    op.create_index(
        "ix_notifications_user_agent_created_at",
        "notifications",
        ["user_id", "agent_slug", "created_at"],
    )
    op.create_index("ix_notifications_user_category_read_created", "notifications", ["user_id", "category", "read_at", "created_at", "id"])

    op.create_table(
        "notification_preferences",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("in_app_announcements", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("email_announcements", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("email_credit_alerts", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_notification_preference_user"),
    )
    op.create_table(
        "notification_email_deliveries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("notification_id", sa.Uuid(), sa.ForeignKey("notifications.id", ondelete="CASCADE")),
        sa.Column("kind", sa.String(50)),
        sa.Column("subject", sa.String(200)),
        sa.Column("body_text", sa.Text()),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("notification_id", name="uq_notification_email_delivery"),
    )
    op.create_index("ix_notification_email_due", "notification_email_deliveries", ["tenant_id", "status", "next_attempt_at"])

    op.create_table(
        "conversation_folders",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("color", sa.String(length=7), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_conversation_folders_user_id",
        "conversation_folders",
        ["user_id"],
    )

    op.add_column(
        "conversations",
        sa.Column(
            "folder_id",
            sa.Uuid(),
            sa.ForeignKey("conversation_folders.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_conversations_folder_id",
        "conversations",
        ["folder_id"],
    )

    # message_feedback
    op.create_table(
        "message_feedback",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "message_id",
            sa.Uuid(),
            sa.ForeignKey("messages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("agent_id", sa.String(length=50), nullable=True),
        sa.Column("thumbs_up", sa.Boolean(), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("screenshot_attachment_id", sa.Uuid(), nullable=True),
        sa.Column("conversation_snapshot", sa.JSON(), nullable=True),
        sa.Column("tool_calls_log", sa.JSON(), nullable=True),
        sa.Column("retrieved_sources", sa.JSON(), nullable=True),
        sa.Column("conversation_actions", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("ix_message_feedback_message_id", "message_feedback", ["message_id"])
    op.create_index("ix_message_feedback_conversation_id", "message_feedback", ["conversation_id"])
    op.create_index("ix_message_feedback_user_id", "message_feedback", ["user_id"])

    # feedback_attachments
    op.create_table(
        "feedback_attachments",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=100), nullable=True),
        sa.Column("file_size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("s3_bucket", sa.String(length=255), nullable=False),
        sa.Column("s3_key", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("ix_feedback_attachments_user_id", "feedback_attachments", ["user_id"])

    # agent_eval_test_sets
    op.create_table(
        "agent_eval_test_sets",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "agent_id",
            sa.Uuid(),
            sa.ForeignKey("agent_settings.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("created_by", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    # agent_eval_tests
    op.create_table(
        "agent_eval_tests",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "test_set_id",
            sa.Uuid(),
            sa.ForeignKey("agent_eval_test_sets.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("expected_answer", sa.Text(), nullable=False),
        sa.Column("assertions", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    # agent_eval_runs
    op.create_table(
        "agent_eval_runs",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "agent_id",
            sa.Uuid(),
            sa.ForeignKey("agent_settings.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("error_code", sa.String(length=50), nullable=True),
        sa.Column("thresholds", sa.JSON(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(length=255), nullable=False),
        sa.Column(
            "config_source",
            sa.String(length=20),
            nullable=False,
            server_default="published",
        ),
        sa.Column("config_hash", sa.String(length=64), nullable=True),
        sa.Column("config_snapshot", sa.JSON(), nullable=True),
        sa.Column("test_hash", sa.String(length=64), nullable=True),
        sa.Column("test_snapshot", sa.JSON(), nullable=True),
        sa.Column("judge_model", sa.String(length=255), nullable=True),
        sa.Column(
            "agent_version_id",
            sa.Uuid(),
            sa.ForeignKey("agent_versions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    # agent_eval_results
    op.create_table(
        "agent_eval_results",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "run_id",
            sa.Uuid(),
            sa.ForeignKey("agent_eval_runs.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("test_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("actual_answer", sa.Text(), nullable=True),
        sa.Column("retrieved_contexts", sa.JSON(), nullable=True),
        sa.Column("metrics", sa.JSON(), nullable=True),
        sa.Column("metric_passes", sa.JSON(), nullable=True),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("passed", sa.Boolean(), nullable=True),
        sa.Column(
            "status", sa.String(length=24), nullable=False, server_default="completed"
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("trace_url", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("run_id", "test_id", name="uq_eval_results_run_test"),
    )

    # agent_eval_schedules
    op.create_table(
        "agent_eval_schedules",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "agent_id",
            sa.Uuid(),
            sa.ForeignKey("agent_settings.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("frequency", sa.String(length=20), nullable=False),
        sa.Column("interval", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("start_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("test_set_ids", sa.JSON(), nullable=True),
        sa.Column("thresholds", sa.JSON(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("last_triggered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.String(length=255), nullable=False),
    )

    # llm_settings
    op.create_table(
        "llm_settings",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        # Defaults to the stronger guarantee: a tenant who never opens the
        # settings page must not silently run under US jurisdiction.
        sa.Column(
            "sovereignty_profile",
            sa.String(length=30),
            nullable=False,
            server_default="eu_sovereign",
        ),
        sa.Column(
            "include_sovereign_models",
            sa.Boolean(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    # platform_llm_settings: single row, platform-staff-only, no tenant_id
    # and deliberately not in RLS_TABLES -- this config belongs to no tenant.
    op.create_table(
        "platform_llm_settings",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "internal_model_eu_sovereign",
            sa.String(length=100),
            nullable=False,
            server_default="mistral-large-2512",
        ),
        sa.Column("internal_model_frontier", sa.String(length=100), nullable=True),
        sa.Column(
            "eval_judge_model_eu_sovereign",
            sa.String(length=100),
            nullable=False,
            server_default="mistral-small-2603",
        ),
        sa.Column("eval_judge_model_frontier", sa.String(length=100), nullable=True),
        sa.Column(
            "vision_model_eu_sovereign",
            sa.String(length=100),
            nullable=False,
            server_default="mistral-large-2512",
        ),
        sa.Column("vision_model_frontier", sa.String(length=100), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    # sessions: per-session refresh-token rotation. Not in RLS_TABLES --
    # the refresh endpoint runs via PlatformDb (no tenant in context).
    op.create_table(
        "sessions",
        sa.Column("id", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("refresh_token_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("refresh_token_rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )

    # agent_api_keys: per-agent API keys for machine-to-machine invocation.
    # Not in RLS_TABLES -- middleware looks up the key via PlatformDb.
    op.create_table(
        "agent_api_keys",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("agent_slug", sa.String(length=50), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_agent_api_keys_key_hash", "agent_api_keys", ["key_hash"], unique=True)

    # token_usage
    op.create_table(
        "token_usage",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True),
        sa.Column("actor_type", sa.String(40), nullable=False, server_default="legacy"),
        sa.Column("actor_id", sa.String(100), nullable=True),
        sa.Column("agent_slug", sa.String(50), nullable=False, index=True),
        sa.Column("channel", sa.String(40), nullable=False, server_default="legacy"),
        sa.Column("run_id", sa.String(64), nullable=True, index=True),
        sa.Column("conversation_id", sa.Uuid(), sa.ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("message_id", sa.Uuid(), nullable=True, index=True),
        sa.Column("operation", sa.String(80), nullable=False, server_default="legacy", index=True),
        sa.Column("provider", sa.String(64), nullable=False, server_default="unknown", index=True),
        sa.Column("billing_class", sa.String(24), nullable=False, server_default="legacy", index=True),
        sa.Column("cost_status", sa.String(24), nullable=False, server_default="legacy"),
        sa.Column("cost_source", sa.String(48), nullable=False, server_default="legacy"),
        sa.Column("resource_units", sa.Float(), nullable=False, server_default="0"),
        sa.Column("resource_unit", sa.String(24), nullable=False, server_default="tokens"),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cache_read_tokens", sa.Integer(), nullable=True),
        sa.Column("cache_write_tokens", sa.Integer(), nullable=True),
        sa.Column("cache_write_tokens_by_ttl", sa.JSON(), nullable=True),
        sa.Column("reasoning_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=True),
        sa.Column("pricing_version", sa.String(64), nullable=True),
        sa.Column("pricing_snapshot", sa.JSON(), nullable=True),
        sa.Column("usd_to_eur_rate_snapshot", sa.Float(), nullable=True),
        sa.Column("billing_markup_snapshot", sa.Float(), nullable=True),
        sa.Column("provider_cost_eur", sa.Float(), nullable=True),
        sa.Column("billed_cost_eur", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False, index=True),
    )

    op.create_table(
        "agent_extension_catalogue",
        sa.Column("slug", sa.String(100), primary_key=True),
        sa.Column("version", sa.String(50), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.String(2000), nullable=False),
        sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("created_by", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    # skills
    op.create_table(
        "skills",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False, server_default=""),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("resources", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("source", sa.Text(), nullable=True),
        sa.Column("revision_history", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("scope", sa.String(length=20), nullable=False, server_default="shared"),
        sa.Column(
            "agent_slug",
            sa.String(length=50),
            sa.ForeignKey("agent_settings.slug", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    # agent_skills
    op.create_table(
        "agent_skills",
        sa.Column("revision", sa.Integer(), nullable=True),
        sa.Column(
            "agent_slug",
            sa.String(length=50),
            sa.ForeignKey("agent_settings.slug", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "skill_id",
            sa.Uuid(),
            sa.ForeignKey("skills.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
    )

    op.create_table(
        "agent_memories",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("agent_slug", sa.String(length=50), nullable=False),
        sa.Column("category", sa.String(length=50), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="open"),
        sa.Column("importance_score", sa.Float(), nullable=False, server_default="0.5"),
        sa.Column("tags", sa.JSON(), nullable=True, server_default="[]"),
        sa.Column("embedding", sa.JSON(), nullable=True),
        sa.Column("qdrant_point_id", sa.String(length=255), nullable=True),
        sa.Column("conversation_id", sa.Uuid(), sa.ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_message_id", sa.Uuid(), nullable=True),
        # Postgres is the source of truth; Qdrant is a reconcilable projection.
        # pending/synced/failed + attempts/error so a worker can retry and the
        # reconciler can rebuild instead of silently diverging.
        sa.Column("vector_sync_status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("vector_sync_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("vector_sync_error", sa.Text(), nullable=True),
        sa.Column("vector_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_accessed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("access_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("decay_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_agent_memories_user_agent", "agent_memories", ["user_id", "agent_slug"])
    op.create_index("ix_agent_memories_user_category", "agent_memories", ["user_id", "category"])
    op.create_index("ix_agent_memories_vector_sync_status", "agent_memories", ["vector_sync_status"])
    # Rows that already carry a Qdrant point were indexed before sync tracking
    # existed; mark them synced so the reconciler doesn't re-embed history.
    op.execute(
        "UPDATE agent_memories SET vector_sync_status = 'synced' "
        "WHERE qdrant_point_id IS NOT NULL"
    )



    # llm_settings.tenant_id (unique - one settings row per tenant)
    op.add_column("llm_settings", sa.Column("tenant_id", sa.Uuid(), nullable=True))
    op.execute(f"UPDATE llm_settings SET tenant_id = '{DEFAULT_TENANT_ID}'")
    op.create_unique_constraint("uq_llm_settings_tenant", "llm_settings", ["tenant_id"])
    op.create_foreign_key(
        "fk_llm_settings_tenant", "llm_settings", "tenants",
        ["tenant_id"], ["id"], ondelete="CASCADE",
    )

    for table in OWNED:
        op.add_column(table, sa.Column("tenant_id", sa.Uuid(), nullable=True))
        op.execute(f"UPDATE {table} SET tenant_id = '{DEFAULT_TENANT_ID}'")
        op.create_index(f"ix_{table}_tenant_id", table, ["tenant_id"])
        op.create_foreign_key(
            f"fk_{table}_tenant", table, "tenants",
            ["tenant_id"], ["id"], ondelete="CASCADE",
        )

    # ===== NOT NULL + composite uniques + composite slug FKs =====
    for table in NOT_NULL:
        op.alter_column(table, "tenant_id", nullable=False)

    # Drop the FKs that target agent_settings.slug before dropping that unique.
    op.drop_constraint("agent_skills_agent_slug_fkey", "agent_skills", type_="foreignkey")
    op.drop_constraint("skills_agent_slug_fkey", "skills", type_="foreignkey")

    # Global slug uniques -> composite (tenant_id, slug)
    for table in SLUG_TABLES:
        op.drop_constraint(f"{table}_slug_key", table, type_="unique")
        op.create_unique_constraint(f"uq_{table}_tenant_slug", table, ["tenant_id", "slug"])

    # Recreate the slug FKs as composite (tenant_id, slug) -> agent_settings(tenant_id, slug)
    op.create_foreign_key(
        "fk_agent_skills_agent", "agent_skills", "agent_settings",
        ["tenant_id", "agent_slug"], ["tenant_id", "slug"], ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_skills_agent", "skills", "agent_settings",
        ["tenant_id", "agent_slug"], ["tenant_id", "slug"], ondelete="CASCADE",
    )
    op.create_unique_constraint(
        "uq_agent_workflows_tenant_slug", "agent_workflows", ["tenant_id", "slug"],
    )

    # ===== access requests (platform plane) =====
    op.create_table(
        "access_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("company", sa.String(200), nullable=False),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("job_title", sa.String(200), nullable=True),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("locale", sa.String(5), nullable=False, server_default="fr"),
        sa.Column("status", sa.String(20), nullable=False, server_default="new"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_access_requests_email", "access_requests", ["email"])

    # ===== issue reports (tenant admin -> platform staff) =====
    op.create_table(
        "issue_reports",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id", sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "reported_by_user_id", sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "conversation_id", sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column("is_public", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index("ix_issue_reports_tenant_id", "issue_reports", ["tenant_id"])

    # ===== audit log (sensitive admin actions, for security review) =====
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id", sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "actor_user_id", sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("actor_email", sa.String(255), nullable=False),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("target_type", sa.String(50), nullable=False),
        sa.Column("target_id", sa.String(255), nullable=True),
        sa.Column("extra", sa.JSON(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index("ix_audit_logs_tenant_id", "audit_logs", ["tenant_id"])
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])

    # ===== slack_conversations (Slack integration thread continuity) =====
    op.create_table(
        "slack_conversations",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("channel_id", sa.String(length=50), nullable=False),
        sa.Column("thread_ts", sa.String(length=50), nullable=False),
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "tenant_id", "channel_id", "thread_ts", name="uq_slack_conversations_thread"
        ),
    )
    op.create_index("ix_slack_conversations_tenant_id", "slack_conversations", ["tenant_id"])

    # ===== tenant_sso_config =====
    # Created before apply_rls() below: RLS_TABLES includes this table, and
    # apply_rls() ALTERs every table in that list, so a fresh `alembic
    # upgrade head` would fail with "relation tenant_sso_config does not
    # exist" if this stayed after the RLS section.
    op.create_table(
        "tenant_sso_config",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            unique=True,
            nullable=False,
        ),
        sa.Column("provider_name", sa.String(length=100), nullable=False, server_default=""),
        sa.Column("client_id", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("client_secret_encrypted", sa.Text(), nullable=True),
        sa.Column("issuer_url", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False,
        ),
    )

    # ===== customer-managed model endpoints =====
    op.create_table(
        "llm_connections",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("base_url", sa.String(length=500), nullable=False),
        sa.Column("api_key_encrypted", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("tenant_id", "name", name="uq_llm_connection_tenant_name"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_llm_connection_id_tenant"),
        sa.CheckConstraint("length(api_key_encrypted) > 0", name="ck_llm_connection_api_key"),
    )
    op.create_index("ix_llm_connections_tenant_id", "llm_connections", ["tenant_id"])
    op.create_table(
        "llm_connection_models",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("external_model_id", sa.String(length=200), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("context_window", sa.Integer(), nullable=False, server_default="32768"),
        sa.Column("supports_tools", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(
            ["connection_id", "tenant_id"],
            ["llm_connections.id", "llm_connections.tenant_id"],
            ondelete="CASCADE",
            name="fk_llm_connection_model_tenant_connection",
        ),
        sa.UniqueConstraint(
            "tenant_id", "connection_id", "external_model_id",
            name="uq_llm_connection_model_external",
        ),
    )
    op.create_index("ix_llm_connection_models_tenant_id", "llm_connection_models", ["tenant_id"])
    op.create_index("ix_llm_connection_models_connection_id", "llm_connection_models", ["connection_id"])

    # ===== private project workspaces =====
    op.add_column("conversation_folders", sa.Column("is_project", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("conversation_folders", sa.Column("instructions", sa.Text(), nullable=False, server_default=""))
    op.add_column("conversation_folders", sa.Column("context", sa.Text(), nullable=False, server_default=""))
    op.add_column("conversation_folders", sa.Column("memory_enabled", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("conversation_folders", sa.Column("project_id", sa.Uuid(), sa.ForeignKey("conversation_folders.id", ondelete="CASCADE"), nullable=True))
    op.create_index("ix_conversation_folders_project_id", "conversation_folders", ["project_id"])
    op.create_check_constraint("ck_project_not_nested", "conversation_folders", "NOT is_project OR project_id IS NULL")
    op.add_column("conversations", sa.Column("project_id", sa.Uuid(), sa.ForeignKey("conversation_folders.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_conversations_project_id", "conversations", ["project_id"])
    op.add_column("conversations", sa.Column("project_memory_enabled", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("chat_attachments", sa.Column("project_id", sa.Uuid(), sa.ForeignKey("conversation_folders.id", ondelete="CASCADE"), nullable=True))
    op.create_index("ix_chat_attachments_project_id", "chat_attachments", ["project_id"])
    op.alter_column("chat_attachments", "conversation_id", existing_type=sa.Uuid(), nullable=True)
    op.create_check_constraint("ck_attachment_single_scope", "chat_attachments",
        "(conversation_id IS NOT NULL AND project_id IS NULL) OR (conversation_id IS NULL AND project_id IS NOT NULL)")
    op.create_table("project_memories",
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("conversation_folders.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_message_id", sa.Uuid(), sa.ForeignKey("messages.id", ondelete="CASCADE"), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("excluded", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_project_memories_user_id", "project_memories", ["user_id"])
    op.create_index("ix_project_memories_tenant_id", "project_memories", ["tenant_id"])

    # ===== Row-Level Security =====
    # Persistent coding sessions; execution data stays tenant/owner scoped.
    from app.models.coding_workspace import (
        CodingOperation, CodingProjectRepository, CodingRuntimeEvent, CodingRuntimeSession,
        CodingWorkspace, PersonalCodingRepository,
    )
    PersonalCodingRepository.__table__.create(bind=op.get_bind(), checkfirst=True)
    CodingWorkspace.__table__.create(bind=op.get_bind(), checkfirst=True)
    CodingOperation.__table__.create(bind=op.get_bind(), checkfirst=True)
    CodingProjectRepository.__table__.create(bind=op.get_bind(), checkfirst=True)
    CodingRuntimeSession.__table__.create(bind=op.get_bind(), checkfirst=True)
    CodingRuntimeEvent.__table__.create(bind=op.get_bind(), checkfirst=True)

    from app.models.model_catalogue import CatalogueModel, CatalogueSettings
    from app.domains.platform.services.catalogue_bootstrap import seed_catalogue
    CatalogueModel.__table__.create(bind=op.get_bind(), checkfirst=True)
    CatalogueSettings.__table__.create(bind=op.get_bind(), checkfirst=True)
    seed_catalogue(op.get_bind())
    apply_rls(op.execute)
    op.execute("REVOKE INSERT, UPDATE, DELETE ON model_catalogue, model_catalogue_settings FROM app_rls")

    # ===== per-tenant tracing_mode =====
    op.add_column(
        "llm_settings",
        sa.Column("tracing_mode", sa.String(10), nullable=False, server_default="full"),
    )


def downgrade() -> None:
    op.drop_table("model_catalogue_settings")
    op.drop_table("model_catalogue")
    # ===== undo tenant_sso_config =====
    op.drop_table("tenant_sso_config")

    # ===== undo tracing_mode =====
    op.drop_column("llm_settings", "tracing_mode")

    # ===== undo Row-Level Security =====
    remove_rls(op.execute)
    op.drop_table("coding_runtime_events")
    op.drop_table("coding_runtime_sessions")
    op.drop_table("coding_project_repositories")
    op.drop_table("coding_operations")
    op.drop_table("coding_workspaces")
    op.drop_table("personal_coding_repositories")

    op.drop_table("project_memories")
    op.drop_constraint("ck_attachment_single_scope", "chat_attachments", type_="check")
    op.drop_index("ix_chat_attachments_project_id", table_name="chat_attachments")
    op.drop_column("chat_attachments", "project_id")
    op.alter_column("chat_attachments", "conversation_id", existing_type=sa.Uuid(), nullable=False)
    op.drop_column("conversations", "project_memory_enabled")
    op.drop_index("ix_conversations_project_id", table_name="conversations")
    op.drop_column("conversations", "project_id")
    op.drop_constraint("ck_project_not_nested", "conversation_folders", type_="check")
    op.drop_index("ix_conversation_folders_project_id", table_name="conversation_folders")
    op.drop_column("conversation_folders", "project_id")
    for column in ("is_project", "instructions", "context", "memory_enabled"):
        op.drop_column("conversation_folders", column)

    # ===== undo customer-managed model endpoints =====
    op.drop_table("llm_connection_models")
    op.drop_table("llm_connections")

    # ===== undo slack_conversations =====
    op.drop_index("ix_slack_conversations_tenant_id", table_name="slack_conversations")
    op.drop_table("slack_conversations")

    # ===== undo audit log =====
    op.drop_index("ix_audit_logs_created_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_tenant_id", table_name="audit_logs")
    op.drop_table("audit_logs")

    # ===== undo issue reports =====
    op.drop_index("ix_issue_reports_tenant_id", table_name="issue_reports")
    op.drop_table("issue_reports")

    # ===== undo access requests =====
    op.drop_index("ix_access_requests_email", table_name="access_requests")
    op.drop_table("access_requests")

    # ===== undo constraints =====
    op.drop_constraint("uq_agent_workflows_tenant_slug", "agent_workflows", type_="unique")
    op.drop_constraint("fk_skills_agent", "skills", type_="foreignkey")
    op.drop_constraint("fk_agent_skills_agent", "agent_skills", type_="foreignkey")

    for table in SLUG_TABLES:
        op.drop_constraint(f"uq_{table}_tenant_slug", table, type_="unique")
        op.create_unique_constraint(f"{table}_slug_key", table, ["slug"])

    op.create_foreign_key(
        "skills_agent_slug_fkey", "skills", "agent_settings",
        ["agent_slug"], ["slug"], ondelete="CASCADE",
    )
    op.create_foreign_key(
        "agent_skills_agent_slug_fkey", "agent_skills", "agent_settings",
        ["agent_slug"], ["slug"], ondelete="CASCADE",
    )
    for table in NOT_NULL:
        op.alter_column(table, "tenant_id", nullable=True)

    # ===== undo tenants + tenant_id =====
    for table in OWNED:
        op.drop_constraint(f"fk_{table}_tenant", table, type_="foreignkey")
        op.drop_index(f"ix_{table}_tenant_id", table)
        op.drop_column(table, "tenant_id")
    op.drop_constraint("fk_llm_settings_tenant", "llm_settings", type_="foreignkey")
    op.drop_constraint("uq_llm_settings_tenant", "llm_settings", type_="unique")
    op.drop_column("llm_settings", "tenant_id")
    op.drop_table("tool_definitions")
    op.drop_table("tenants")

    # ===== drop base tables =====
    op.drop_column("agent_settings", "suggested_prompts")
    op.drop_column("agent_settings", "memory_enabled")
    op.drop_column("agent_settings", "memory_verification_policy")
    op.drop_index("ix_agent_memories_user_category", table_name="agent_memories")
    op.drop_index("ix_agent_memories_user_agent", table_name="agent_memories")
    op.drop_table("agent_memories")
    op.drop_table("agent_skills")
    op.drop_table("agent_extension_catalogue")
    op.drop_table("skills")
    op.drop_table("llm_settings")
    op.drop_table("platform_llm_settings")
    op.drop_table("sessions")
    op.drop_index("ix_agent_api_keys_key_hash", table_name="agent_api_keys")
    op.drop_table("agent_api_keys")
    op.drop_table("token_usage")
    op.drop_table("agent_eval_schedules")
    op.drop_table("agent_eval_results")
    op.drop_table("agent_eval_runs")
    op.drop_table("agent_eval_tests")
    op.drop_table("agent_eval_test_sets")
    op.drop_table("feedback_attachments")
    op.drop_index("ix_message_feedback_user_id", table_name="message_feedback")
    op.drop_index("ix_message_feedback_conversation_id", table_name="message_feedback")
    op.drop_index("ix_message_feedback_message_id", table_name="message_feedback")
    op.drop_table("message_feedback")
    op.drop_index("ix_conversations_folder_id", table_name="conversations")
    op.drop_column("conversations", "folder_id")
    op.drop_index("ix_conversations_shared_by_user_id", table_name="conversations")
    op.drop_index("ix_conversations_shared_from_conversation_id", table_name="conversations")
    op.drop_column("conversations", "shared_base_message_count")
    op.drop_column("conversations", "shared_at")
    op.drop_column("conversations", "shared_by_user_id")
    op.drop_column("conversations", "shared_from_conversation_id")
    op.drop_index("ix_conversation_folders_user_id", table_name="conversation_folders")
    op.drop_table("conversation_folders")
    op.drop_index("uq_workflow_paused_runs_conversation", table_name="workflow_paused_runs")
    op.drop_index("ix_workflow_paused_runs_tenant_id", table_name="workflow_paused_runs")
    op.drop_table("workflow_paused_runs")
    op.drop_index("ix_notification_email_due", table_name="notification_email_deliveries")
    op.drop_table("notification_email_deliveries")
    op.drop_table("notification_preferences")
    op.drop_index("ix_notifications_user_category_read_created", table_name="notifications")
    op.drop_index("ix_notifications_user_agent_created_at", table_name="notifications")
    op.drop_index("ix_notifications_user_category_created_at", table_name="notifications")
    op.drop_index("ix_notifications_user_id", table_name="notifications")
    op.drop_index("ix_notifications_conversation_id", table_name="notifications")
    op.drop_index("ix_notifications_batch_id", table_name="notifications")
    op.drop_index("ix_notifications_tenant_id", table_name="notifications")
    op.drop_table("notifications")
    op.drop_table("notification_batches")
    op.drop_index("ix_tenant_credit_plans_tenant_id", table_name="tenant_credit_plans")
    op.drop_table("tenant_credit_plans")
    op.drop_constraint("fk_agent_workflows_published_version", "agent_workflows", type_="foreignkey")
    op.drop_index("uq_agent_workflow_versions_number", table_name="agent_workflow_versions")
    op.drop_index("ix_agent_workflow_versions_agent_workflow_id", table_name="agent_workflow_versions")
    op.drop_index("ix_agent_workflow_versions_tenant_id", table_name="agent_workflow_versions")
    op.drop_table("agent_workflow_versions")
    op.drop_table("agent_workflows")
    op.drop_constraint("fk_chat_attachments_message", "chat_attachments", type_="foreignkey")
    op.drop_index("ix_chat_attachments_message_id", table_name="chat_attachments")
    op.drop_index("ix_chat_attachments_user_id", table_name="chat_attachments")
    op.drop_index("ix_chat_attachments_conversation_id", table_name="chat_attachments")
    op.drop_table("chat_attachments")
    op.drop_constraint("fk_upload_settings_connector", "upload_settings", type_="foreignkey")
    op.drop_table("upload_settings")
    op.drop_table("knowledge_sources")
    op.execute("DROP TYPE IF EXISTS knowledge_source_status")
    op.execute("DROP TYPE IF EXISTS knowledge_source_type")
    op.drop_index("ix_connectors_slack_team_id", table_name="connectors")
    op.drop_table("connectors")
    op.execute("DROP TYPE IF EXISTS connector_type")
    op.drop_table("secrets")
    op.execute("DROP TYPE IF EXISTS secret_type")
    op.drop_constraint("fk_agent_settings_published_version", "agent_settings", type_="foreignkey")
    op.drop_index("ix_agent_versions_version_number", table_name="agent_versions")
    op.drop_index("ix_agent_versions_agent_settings_id", table_name="agent_versions")
    op.drop_table("agent_versions")
    op.execute("DROP TRIGGER IF EXISTS trg_agent_settings_updated_at ON agent_settings")
    op.execute("DROP FUNCTION IF EXISTS agent_settings_set_updated_at()")
    op.drop_table("agent_settings")
    op.drop_column("messages", "pending_question")
    op.drop_index("ix_messages_conversation_id", table_name="messages")
    op.drop_table("messages")
    op.drop_index("ix_conversations_user_id", table_name="conversations")
    op.drop_table("conversations")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
