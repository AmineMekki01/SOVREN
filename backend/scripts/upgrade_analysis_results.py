"""Add reusable analysis results to an existing 0001 development database."""

import asyncio

from sqlalchemy import text

from app.db.session import engine


async def main():
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text("ALTER TABLE messages ADD COLUMN IF NOT EXISTS analysis_results JSON")
            )
        print("Analysis result storage ready; existing data and Alembic revision preserved.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
