"""Real PostgreSQL project memory isolation and project-delete cascades."""

import uuid
import pytest
from sqlalchemy import text

pytestmark = [pytest.mark.asyncio, pytest.mark.pg]


async def test_project_memory_rls_and_delete_keeps_chat(pg_engine):
    tid, other_tid, uid, pid, cid = [uuid.uuid4() for _ in range(5)]
    async with pg_engine.begin() as conn:
        for tenant_id, slug in [(tid, "project-owner"), (other_tid, "other")]:
            await conn.execute(
                text("INSERT INTO tenants(id,slug,name) VALUES (:id,:slug,:slug)"),
                {"id": tenant_id, "slug": slug},
            )
        await conn.execute(
            text(
                "INSERT INTO users(id,email,password_hash,tenant_id,role) VALUES (:u,'project@example.test','x',:t,'user')"
            ),
            {"u": uid, "t": tid},
        )
        await conn.execute(
            text(
                "INSERT INTO conversation_folders(id,user_id,tenant_id,name,is_project) VALUES (:p,:u,:t,'Launch',true)"
            ),
            {"p": pid, "u": uid, "t": tid},
        )
        await conn.execute(
            text("INSERT INTO conversations(id,user_id,tenant_id,project_id) VALUES (:c,:u,:t,:p)"),
            {"c": cid, "u": uid, "t": tid, "p": pid},
        )
        await conn.execute(
            text(
                "INSERT INTO project_memories(id,project_id,user_id,tenant_id,content) VALUES (gen_random_uuid(),:p,:u,:t,'Private')"
            ),
            {"p": pid, "u": uid, "t": tid},
        )
    for scope, expected in [(other_tid, 0), (tid, 1)]:
        async with pg_engine.connect() as conn:
            await conn.execute(text("SET ROLE app_rls"))
            await conn.execute(
                text("SELECT set_config('app.tenant_id',:t,true)"), {"t": str(scope)}
            )
            assert await conn.scalar(text("SELECT count(*) FROM project_memories")) == expected
    async with pg_engine.begin() as conn:
        await conn.execute(text("DELETE FROM conversation_folders WHERE id=:p"), {"p": pid})
        assert await conn.scalar(text("SELECT count(*) FROM project_memories")) == 0
        row = (
            await conn.execute(
                text("SELECT folder_id, project_id FROM conversations WHERE id=:c"), {"c": cid}
            )
        ).one()
        assert row.folder_id is None and row.project_id is None


async def test_initial_schema_creates_project_columns_and_rls(pg_engine):
    import importlib.util
    from pathlib import Path
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect

    module_path = Path(__file__).parents[2] / "alembic/versions/0001_initial_schema.py"
    spec = importlib.util.spec_from_file_location("initial_project_schema", module_path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    async with pg_engine.begin() as conn:
        # pg_engine is the isolated app_test database, never the development DB.
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))

        def install(sync):
            with Operations.context(MigrationContext.configure(sync)):
                migration.upgrade()
            columns = {
                column["name"] for column in inspect(sync).get_columns("conversation_folders")
            }
            assert {"is_project", "instructions", "context", "memory_enabled"} <= columns
            assert "project_memories" in inspect(sync).get_table_names()

        await conn.run_sync(install)
        assert (
            await conn.scalar(
                text(
                    "SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE relname='project_memories'"
                )
            )
            is True
        )


async def test_upgrade_backfills_existing_project_chats_idempotently(pg_engine, monkeypatch):
    from scripts import upgrade_project_workspaces as upgrade

    tid, uid, pid, regular, cid = [uuid.uuid4() for _ in range(5)]
    async with pg_engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO tenants(id,slug,name) VALUES (:id,'backfill','Backfill')"),
            {"id": tid},
        )
        await conn.execute(
            text(
                "INSERT INTO users(id,email,password_hash,tenant_id,role) VALUES (:id,'backfill@example.test','x',:t,'user')"
            ),
            {"id": uid, "t": tid},
        )
        for id_, is_project in [(pid, True), (regular, False)]:
            await conn.execute(
                text(
                    "INSERT INTO conversation_folders(id,user_id,tenant_id,name,is_project) VALUES (:id,:u,:t,'Existing',:p)"
                ),
                {"id": id_, "u": uid, "t": tid, "p": is_project},
            )
        # Simulate the earlier representation, where project membership was folder_id.
        await conn.execute(
            text(
                "INSERT INTO conversations(id,user_id,tenant_id,folder_id,title) VALUES (:id,:u,:t,:p,'Keep me')"
            ),
            {"id": cid, "u": uid, "t": tid, "p": pid},
        )
        await conn.execute(
            text("CREATE TABLE IF NOT EXISTS alembic_version (version_num varchar(32) PRIMARY KEY)")
        )
        await conn.execute(
            text("INSERT INTO alembic_version VALUES ('0001') ON CONFLICT DO NOTHING")
        )
    monkeypatch.setattr(upgrade, "engine", pg_engine)
    await upgrade.main()
    await upgrade.main()
    async with pg_engine.connect() as conn:
        row = (
            await conn.execute(
                text("SELECT project_id,folder_id,title FROM conversations WHERE id=:id"),
                {"id": cid},
            )
        ).one()
        assert row.project_id == pid and row.folder_id is None and row.title == "Keep me"
        assert await conn.scalar(text("SELECT count(*) FROM conversation_folders")) == 2
        assert await conn.scalar(text("SELECT version_num FROM alembic_version")) == "0001"
