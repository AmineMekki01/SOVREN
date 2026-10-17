"""Non-destructive development upgrade; retains Alembic revision 0001."""
import asyncio
from sqlalchemy import text
from app.db.session import engine
from app.db.rls import apply_statements
from app.models.coding_workspace import CodingWorkspace, CodingOperation, CodingProjectRepository, PersonalCodingRepository


async def main():
    try:
        # PostgreSQL enum values must commit before they can be used.
        async with engine.begin() as connection:
            for enum in ('secret_type', 'connector_type'):
                await connection.execute(text(f"ALTER TYPE {enum} ADD VALUE IF NOT EXISTS 'git'"))
        async with engine.begin() as connection:
            for table in (PersonalCodingRepository.__table__, CodingWorkspace.__table__, CodingOperation.__table__, CodingProjectRepository.__table__):
                await connection.run_sync(lambda conn, table=table: table.create(conn, checkfirst=True))
                exists = await connection.scalar(text('SELECT 1 FROM pg_policies WHERE tablename=:name AND policyname=\'tenant_isolation\''), {'name': table.name})
                if not exists:
                    for statement in apply_statements([table.name]):
                        await connection.execute(text(statement))
        async with engine.begin() as connection:
            await connection.execute(text('ALTER TABLE coding_workspaces ADD COLUMN IF NOT EXISTS publication_started_at TIMESTAMPTZ'))
            await connection.execute(text('ALTER TABLE coding_workspaces ADD COLUMN IF NOT EXISTS publication_revision VARCHAR(64)'))
            await connection.execute(text('ALTER TABLE coding_operations ADD COLUMN IF NOT EXISTS request JSON'))
            await connection.execute(text('ALTER TABLE coding_operations ADD COLUMN IF NOT EXISTS claim_token_hash VARCHAR(64)'))
            await connection.execute(text("ALTER TABLE coding_workspaces ADD COLUMN IF NOT EXISTS execution_kind VARCHAR(20) NOT NULL DEFAULT 'server'"))
            for table, constraint, deletion in (
                ('coding_workspaces', 'ck_coding_workspace_repository_scope', 'RESTRICT'),
                ('coding_project_repositories', 'ck_coding_project_repository_scope', 'CASCADE'),
            ):
                await connection.execute(text(f'ALTER TABLE {table} ALTER COLUMN connector_id DROP NOT NULL'))
                await connection.execute(text(f'ALTER TABLE {table} ADD COLUMN IF NOT EXISTS personal_repository_id UUID REFERENCES personal_coding_repositories(id) ON DELETE {deletion}'))
                exists = await connection.scalar(text('SELECT 1 FROM pg_constraint WHERE conrelid=CAST(:table AS regclass) AND conname=:name'), {'table': table, 'name': constraint})
                if not exists:
                    await connection.execute(text(f'ALTER TABLE {table} ADD CONSTRAINT {constraint} CHECK ((connector_id IS NOT NULL) <> (personal_repository_id IS NOT NULL))'))
            await connection.execute(text('CREATE UNIQUE INDEX IF NOT EXISTS uq_coding_project_personal_repository ON coding_project_repositories (project_id, personal_repository_id, agent_slug)'))
        print('Coding workspace schema ready; existing data and revision 0001 preserved.')
    finally:
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
