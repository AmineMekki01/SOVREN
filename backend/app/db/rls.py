"""Row-Level Security definitions, shared by migration and the test fixture."""
from collections.abc import Callable

RLS_TABLES = [
    "coding_workspaces", "coding_operations", "coding_project_repositories", "personal_coding_repositories", "coding_artifacts",
    "coding_runtime_sessions", "coding_runtime_events",
    "users", "agent_settings", "agent_versions", "agent_workflows", "agent_workflow_versions", "agent_skills",
    "skills", "agent_memories",
    "agent_eval_tests", "agent_eval_test_sets", "agent_eval_runs", "agent_eval_results",
    "agent_eval_schedules", "conversations", "conversation_folders", "messages",
    "chat_attachments", "message_feedback", "feedback_attachments", "connectors",
    "secrets", "knowledge_sources", "token_usage", "upload_settings", "tool_definitions",
    "llm_settings", "issue_reports", "audit_logs", "slack_conversations", "workflow_paused_runs",
    "tenant_credit_plans", "notifications", "notification_batches", "notification_preferences",
    "notification_email_deliveries", "tenant_sso_config",
    "llm_connections", "llm_connection_models", "project_memories",
]

_PREDICATE = "tenant_id = current_setting('app.tenant_id', true)::uuid"


def apply_statements(tables: list[str] | None = None) -> list[str]:
    """Ordered SQL to create the app_rls role and enable RLS + policies."""
    stmts = [
        "DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='app_rls') "
        "THEN CREATE ROLE app_rls NOLOGIN; END IF; END $$;",
        "GRANT app_rls TO CURRENT_USER;",
        "GRANT USAGE ON SCHEMA public TO app_rls;",
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_rls;",
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_rls;",
    ]
    for t in (RLS_TABLES if tables is None else tables):
        stmts.append(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;")
        stmts.append(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY;")
        stmts.append(
            f"CREATE POLICY tenant_isolation ON {t} "
            f"USING ({_PREDICATE}) WITH CHECK ({_PREDICATE});"
        )
    # Subset upgrades also issue GRANT ON ALL TABLES above. Revoke platform
    # extension writes every time, including when that table does not exist yet.
    stmts.append("DO $$ BEGIN IF to_regclass('public.agent_extension_catalogue') IS NOT NULL THEN "
                 "EXECUTE 'REVOKE INSERT, UPDATE, DELETE ON agent_extension_catalogue FROM app_rls'; "
                 "END IF; END $$;")
    return stmts


def remove_statements(tables: list[str] | None = None) -> list[str]:
    """Ordered SQL to reverse apply_statements (migration downgrade)."""
    stmts: list[str] = []
    for t in (RLS_TABLES if tables is None else tables):
        stmts.append(f"DROP POLICY IF EXISTS tenant_isolation ON {t};")
        stmts.append(f"ALTER TABLE {t} NO FORCE ROW LEVEL SECURITY;")
        stmts.append(f"ALTER TABLE {t} DISABLE ROW LEVEL SECURITY;")
    stmts.append(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM app_rls;"
    )
    stmts.append("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM app_rls;")
    stmts.append("REVOKE USAGE ON SCHEMA public FROM app_rls;")
    stmts.append("REVOKE app_rls FROM CURRENT_USER;")
    stmts.append("DROP ROLE IF EXISTS app_rls;")
    return stmts


def apply_rls(execute: Callable[[str], object], tables: list[str] | None = None) -> None:
    for stmt in apply_statements(tables):
        execute(stmt)


def remove_rls(execute: Callable[[str], object], tables: list[str] | None = None) -> None:
    for stmt in remove_statements(tables):
        execute(stmt)
