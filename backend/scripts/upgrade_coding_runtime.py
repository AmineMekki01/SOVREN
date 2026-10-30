"""Add durable coding-runtime session/event tables without touching existing data."""
import asyncio

from sqlalchemy import text

from app.db.rls import apply_statements
from app.db.session import engine
from app.models.coding_workspace import CodingRuntimeEvent, CodingRuntimeSession


async def main() -> None:
    try:
        async with engine.begin() as connection:
            await connection.execute(text("SET LOCAL lock_timeout = '5s'"))
            await connection.run_sync(
                lambda sync: CodingRuntimeSession.__table__.create(bind=sync, checkfirst=True))
            await connection.run_sync(
                lambda sync: CodingRuntimeEvent.__table__.create(bind=sync, checkfirst=True))
            for statement in apply_statements(["coding_runtime_sessions", "coding_runtime_events"]):
                await connection.execute(text(statement))
            revision = await connection.scalar(text("SELECT version_num FROM alembic_version"))
            print(f"Coding runtime tables ready; Alembic revision {revision} preserved.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
