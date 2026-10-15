"""Add project workspace schema to an existing 0001 development database.

Run from backend/: uv run python -m scripts.upgrade_project_workspaces
Preserves folders, chats, attachments, and the Alembic revision.
"""

import argparse
import asyncio
from sqlalchemy import text
from app.db.session import engine
from app.db.rls import apply_statements
from app.models import ProjectMemory


async def main(*, prepare_only=False):
    try:
        async with engine.begin() as connection:
            for sql in [
                "ALTER TABLE conversation_folders ADD COLUMN IF NOT EXISTS is_project boolean NOT NULL DEFAULT false",
                "ALTER TABLE conversation_folders ADD COLUMN IF NOT EXISTS instructions text NOT NULL DEFAULT ''",
                "ALTER TABLE conversation_folders ADD COLUMN IF NOT EXISTS context text NOT NULL DEFAULT ''",
                "ALTER TABLE conversation_folders ADD COLUMN IF NOT EXISTS memory_enabled boolean NOT NULL DEFAULT true",
                "ALTER TABLE conversation_folders ADD COLUMN IF NOT EXISTS project_id uuid REFERENCES conversation_folders(id) ON DELETE CASCADE",
                "CREATE INDEX IF NOT EXISTS ix_conversation_folders_project_id ON conversation_folders(project_id)",
                "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS project_id uuid REFERENCES conversation_folders(id) ON DELETE SET NULL",
                "CREATE INDEX IF NOT EXISTS ix_conversations_project_id ON conversations(project_id)",
                "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='ck_project_not_nested' AND conrelid='conversation_folders'::regclass) THEN ALTER TABLE conversation_folders ADD CONSTRAINT ck_project_not_nested CHECK (NOT is_project OR project_id IS NULL); END IF; END $$",
                "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS project_memory_enabled boolean NOT NULL DEFAULT true",
                "ALTER TABLE chat_attachments ADD COLUMN IF NOT EXISTS project_id uuid REFERENCES conversation_folders(id) ON DELETE CASCADE",
                "CREATE INDEX IF NOT EXISTS ix_chat_attachments_project_id ON chat_attachments(project_id)",
                "ALTER TABLE chat_attachments ALTER COLUMN conversation_id DROP NOT NULL",
                "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='ck_attachment_single_scope' AND conrelid='chat_attachments'::regclass) THEN ALTER TABLE chat_attachments ADD CONSTRAINT ck_attachment_single_scope CHECK ((conversation_id IS NOT NULL AND project_id IS NULL) OR (conversation_id IS NULL AND project_id IS NOT NULL)); END IF; END $$",
            ]:
                await connection.execute(text(sql))
            if not prepare_only:
                await connection.execute(
                    text(
                        "UPDATE conversations AS c SET project_id = f.id, folder_id = NULL "
                        "FROM conversation_folders AS f WHERE c.folder_id = f.id AND f.is_project = true "
                        "AND c.user_id = f.user_id AND c.tenant_id = f.tenant_id AND c.project_id IS NULL"
                    )
                )
            await connection.run_sync(
                lambda sync: ProjectMemory.__table__.create(sync, checkfirst=True)
            )
            await connection.execute(
                text("DROP POLICY IF EXISTS tenant_isolation ON project_memories")
            )
            for sql in apply_statements(["project_memories"]):
                await connection.execute(text(sql))
        print("Project workspace schema ready; existing data and Alembic revision preserved.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare-only", action="store_true")
    asyncio.run(main(prepare_only=parser.parse_args().prepare_only))
