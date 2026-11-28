"""Drop the removed coding-agent tables from an existing development database.

Destructive: deletes coding workspaces, operations, repositories, artifacts and
runtime sessions, plus Coding Agent definitions (with their versions, evals and
skill assignments) and the coding tool definition. Chat conversations and
messages are kept. Fresh databases
never create these tables. Run once, explicitly:

    docker compose exec backend uv run python -m scripts.drop_coding_tables --apply
"""
import asyncio
import sys

from sqlalchemy import text

from app.db.session import engine

TABLES = (
    "coding_runtime_events", "coding_runtime_sessions", "coding_artifacts", "coding_project_repositories",
    "coding_operations", "coding_workspaces", "personal_coding_repositories",
)


async def main(apply: bool) -> None:
    try:
        async with engine.begin() as connection:
            for table in TABLES:
                exists = await connection.scalar(text("SELECT to_regclass(:name)"), {"name": table})
                rows = await connection.scalar(text(f"SELECT count(*) FROM {table}")) if exists else None
                print(f"{table}: {'absent' if rows is None else f'{rows} rows'}")
                if apply and exists:
                    await connection.execute(text(f"DROP TABLE {table} CASCADE"))
            # Rows left in shared tables: Coding Agent definitions and the removed tool.
            for label, where in (("coding agents", "agent_settings WHERE agent_type = 'coding'"),
                                 ("coding tool definitions", "tool_definitions WHERE handler_key = 'coding_workspace'")):
                print(f"{label}: {await connection.scalar(text(f'SELECT count(*) FROM {where}'))} rows")
                if apply:
                    await connection.execute(text(f"DELETE FROM {where}"))
        print("Removed. Restart backend and workers to refresh the agent runtime." if apply
              else "Preview only; pass --apply to remove.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main("--apply" in sys.argv))
