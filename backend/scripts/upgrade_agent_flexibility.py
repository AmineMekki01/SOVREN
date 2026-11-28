"""Add skill versions/extensions; preserve revision 0001."""
import asyncio

from sqlalchemy import text

from app.db.session import engine
from app.models import AgentExtension


async def main():
    try:
        async with engine.begin() as connection:
            await connection.execute(text("SET LOCAL lock_timeout = '5s'"))
            await connection.execute(text("SET LOCAL statement_timeout = '30s'"))
            revision = await connection.scalar(text('SELECT version_num FROM alembic_version'))
            if revision != '0001':
                raise RuntimeError('This additive development upgrade requires revision 0001.')
            counts = {table: await connection.scalar(text(f'SELECT count(*) FROM {table}'))
                      for table in ('skills', 'agent_skills', 'token_usage')}
            for table, column, kind in (
                ('skills', 'revision', 'INTEGER NOT NULL DEFAULT 1'),
                ('skills', 'resources', "JSON NOT NULL DEFAULT '{}'"),
                ('skills', 'source', 'TEXT'),
                ('skills', 'revision_history', "JSON NOT NULL DEFAULT '[]'"),
                ('agent_skills', 'revision', 'INTEGER'),
                ('agent_settings', 'extensions', "JSON NOT NULL DEFAULT '[]'"),
            ):
                await connection.execute(text(f'ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {kind}'))
            await connection.run_sync(lambda conn: AgentExtension.__table__.create(conn, checkfirst=True))
            await connection.execute(text('GRANT SELECT ON agent_extension_catalogue TO app_rls'))
            await connection.execute(text('REVOKE INSERT, UPDATE, DELETE ON agent_extension_catalogue FROM app_rls'))
            await connection.execute(text('UPDATE agent_skills AS assignment SET revision=skill.revision FROM skills AS skill WHERE assignment.skill_id=skill.id AND assignment.tenant_id=skill.tenant_id AND assignment.revision IS NULL'))
            assert revision == await connection.scalar(text('SELECT version_num FROM alembic_version'))
            for table, count in counts.items():
                assert count == await connection.scalar(text(f'SELECT count(*) FROM {table}'))
        print('Skill revisions and declarative extensions ready; all rows and revision 0001 preserved.')
    finally:
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
