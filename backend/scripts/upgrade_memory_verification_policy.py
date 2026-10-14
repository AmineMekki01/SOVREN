"""Add the verification setting to an existing baseline database without a reset.

Run from backend/: uv run python -m scripts.upgrade_memory_verification_policy
"""

import asyncio

from sqlalchemy import text

from app.db.session import engine


async def main() -> None:
    try:
        async with engine.begin() as connection:
            await connection.execute(text(
                "ALTER TABLE agent_settings ADD COLUMN IF NOT EXISTS "
                "memory_verification_policy varchar(20) NOT NULL DEFAULT 'always'"
            ))
        print("Memory verification policy column is ready (default: always).")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
