"""Add summary validity metadata to an existing 0001 development database."""

import asyncio

from sqlalchemy import text

from app.db.session import engine


async def main():
    try:
        async with engine.begin() as connection:
            await connection.execute(text(
                "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS "
                "history_summary_partial_chars INTEGER NOT NULL DEFAULT 0"
            ))
            await connection.execute(text(
                "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS "
                "history_summary_source_hash VARCHAR(64)"
            ))
            await connection.execute(text(
                "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS "
                "history_summary_revision INTEGER NOT NULL DEFAULT 0"
            ))
        print("Summary validity metadata ready; existing data and revision preserved.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
