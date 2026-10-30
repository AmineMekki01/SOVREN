"""Remove obsolete coding conversations without rewriting billing history.

Dry-run by default. Apply only with an explicit --apply --yes after reviewing
the listed conversations and taking a database backup.

Conversation deletion cascades chat messages, attachments, feedback, coding
workspaces/operations and paused workflow runs. Token-usage rows are retained
with conversation_id set to NULL by the existing foreign key. LangGraph
checkpoints are deleted explicitly because they have no foreign key.
"""
import argparse
import asyncio
from datetime import UTC, datetime

from sqlalchemy import text

from app.db.session import engine

_CHECKPOINT_TABLES = ("checkpoint_writes", "checkpoint_blobs", "checkpoints")


async def _set_tenant(connection, tenant_id) -> None:
    await connection.execute(text("select set_config('app.tenant_id', :tenant, true)"),
                             {"tenant": str(tenant_id)})


async def _rows(connection, tenant_id, before=None):
    result = await connection.execute(text("""
        select c.id, c.tenant_id, c.title, c.updated_at,
               (select count(*) from messages m where m.conversation_id = c.id) as messages,
               (select count(*) from coding_workspaces w where w.conversation_id = c.id) as workspaces,
               (select count(*) from coding_operations o
                  join coding_workspaces w on w.id = o.workspace_id
                 where w.conversation_id = c.id) as operations,
               (select count(*) from token_usage u where u.conversation_id = c.id) as usage_rows
          from conversations c
          join agent_settings a on a.tenant_id = c.tenant_id and a.slug = c.entry_agent
         where a.agent_type = 'coding' and c.tenant_id = :tenant
           and (CAST(:before AS timestamptz) IS NULL OR c.updated_at < CAST(:before AS timestamptz))
         order by c.updated_at desc
    """), {"tenant": str(tenant_id), "before": before})
    return result.mappings().all()


async def main(apply: bool, yes: bool, tenant: str | None, before: str | None) -> None:
    if apply and not yes:
        raise SystemExit("Refusing to delete without --yes after reviewing the dry run.")
    async with engine.begin() as connection:
        cutoff = datetime.fromisoformat(before).astimezone(UTC) if before else None
        tenants = [tenant] if tenant else [
            str(row[0]) for row in (await connection.execute(text("select id from tenants order by id"))).all()
        ]
        rows = []
        for tenant_id in tenants:
            await _set_tenant(connection, tenant_id)
            rows.extend(await _rows(connection, tenant_id, cutoff))

        if not rows:
            print("No coding conversations found.")
            return
        print(f"{'id':38} {'tenant':38} {'messages':>8} {'workspaces':>10} {'ops':>5} {'usage':>6} title")
        for row in rows:
            print(f"{str(row['id']):38} {str(row['tenant_id']):38} {row['messages']:8} "
                  f"{row['workspaces']:10} {row['operations']:5} {row['usage_rows']:6} {row['title'] or ''}")
        print(f"{len(rows)} coding conversation(s); "
              f"{sum(row['messages'] for row in rows)} messages, "
              f"{sum(row['workspaces'] for row in rows)} workspaces, "
              f"{sum(row['operations'] for row in rows)} operations, "
              f"{sum(row['usage_rows'] for row in rows)} retained usage rows.")
        if not apply:
            print("Dry run only. Re-run with --apply --yes after a backup to delete these conversations.")
            return

        for row in rows:
            await _set_tenant(connection, row["tenant_id"])
            for table in _CHECKPOINT_TABLES:
                await connection.execute(
                    text(f"delete from {table} where thread_id = :thread"),
                    {"thread": str(row["id"])},
                )
            deleted = await connection.execute(
                text("delete from conversations where id = :id and tenant_id = :tenant"),
                {"id": row["id"], "tenant": row["tenant_id"]},
            )
            if deleted.rowcount != 1:
                raise RuntimeError(f"Conversation {row['id']} changed during cleanup; rolled back.")
        print(f"Deleted {len(rows)} coding conversation(s); usage history retained.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="delete after review")
    parser.add_argument("--yes", action="store_true", help="confirm the destructive apply")
    parser.add_argument("--tenant", help="limit to one tenant UUID")
    parser.add_argument("--before", help="only conversations updated before this ISO timestamp")
    args = parser.parse_args()
    asyncio.run(main(args.apply, args.yes, args.tenant, args.before))
