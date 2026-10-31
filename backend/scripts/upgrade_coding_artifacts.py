"""Add shared coding-artifact metadata table without touching existing data."""
import asyncio

from sqlalchemy import text

from app.db.rls import apply_statements
from app.db.session import engine
from app.models.coding_workspace import CodingArtifact


async def main() -> None:
    try:
        async with engine.begin() as connection:
            await connection.execute(text("SET LOCAL lock_timeout = '5s'"))
            await connection.run_sync(
                lambda sync: CodingArtifact.__table__.create(bind=sync, checkfirst=True))
            for statement in apply_statements(["coding_artifacts"]):
                await connection.execute(text(statement))
            revision = await connection.scalar(text("SELECT version_num FROM alembic_version"))
            print(f"Coding artifact table ready; Alembic revision {revision} preserved.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
