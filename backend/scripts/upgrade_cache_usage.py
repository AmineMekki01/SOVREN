"""Add nullable cache counters without changing historical usage or revision 0001."""

import asyncio

from sqlalchemy import text

from app.db.session import engine


async def main():
    """Apply the repeatable PostgreSQL development upgrade without a data backfill."""
    try:
        async with engine.begin() as connection:
            await connection.execute(text("SET LOCAL lock_timeout = '5s'"))
            await connection.execute(text("SET LOCAL statement_timeout = '30s'"))
            revision = await connection.scalar(text("SELECT version_num FROM alembic_version"))
            before = await connection.scalar(text("SELECT count(*) FROM token_usage"))
            for name, kind in (
                ("cache_read_tokens", "INTEGER"), ("cache_write_tokens", "INTEGER"),
                ("reasoning_tokens", "INTEGER"), ("cache_write_tokens_by_ttl", "JSON"),
                ("pricing_snapshot", "JSON"),
            ):
                await connection.execute(text(f"ALTER TABLE token_usage ADD COLUMN IF NOT EXISTS {name} {kind}"))
            after = await connection.scalar(text("SELECT count(*) FROM token_usage"))
            assert before == after
            assert revision == await connection.scalar(text("SELECT version_num FROM alembic_version"))
        print(f"Cache usage columns ready; {after} existing rows retained, revision {revision} preserved.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
