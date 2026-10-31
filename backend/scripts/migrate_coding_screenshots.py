"""Move legacy shared screenshot base64 into S3-backed coding artifacts.

Safe to re-run: rows that already reference an artifact are left alone, and
screenshots with no image_data are skipped. Without --apply this is a dry run.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.tenant_context import reset_current_tenant, set_current_tenant
from app.db.session import async_session_factory, tenant_scoped_session
from app.domains.coding.artifacts import ArtifactStorageUnavailable, store_shared_artifact
from app.models import CodingArtifact, CodingOperation, CodingWorkspace, Message, User


def _artifact_id(value, created_at: datetime, digest: str) -> str:
    if isinstance(value, str) and value:
        return value
    stamp = created_at.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%S')
    return f'screenshot-{stamp}-{digest[:8]}.jpg'


def _sha(activity: dict, image: str) -> str:
    value = activity.get('artifact_sha256') or activity.get('screenshot_sha256')
    if isinstance(value, str) and len(value) == 64:
        return value
    _, _, encoded = image.partition(',')
    return hashlib.sha256(__import__('base64').b64decode(encoded)).hexdigest()


async def migrate_tenant(tenant_id: uuid.UUID, apply: bool) -> dict[str, int]:
    counts = {'operations': 0, 'messages': 0, 'uploaded': 0, 'failed': 0, 'skipped': 0}
    async with tenant_scoped_session() as db:
        workspaces = list(await db.scalars(select(CodingWorkspace).where(CodingWorkspace.tenant_id == tenant_id)))
        by_conversation = {row.conversation_id: row for row in workspaces}
        by_workspace = {row.id: row for row in workspaces}
        artifacts_by_sha: dict[tuple[uuid.UUID, str], CodingArtifact] = {}
        urls_by_sha: dict[tuple[uuid.UUID, str], str] = {}
        operations = list(await db.scalars(select(CodingOperation).where(
            CodingOperation.tenant_id == tenant_id,
            CodingOperation.operation == 'browser_screenshot',
        ).order_by(CodingOperation.created_at)))
        for operation in operations:
            result = dict(operation.result or {})
            image = result.get('image_data')
            if not image:
                counts['skipped'] += 1
                continue
            workspace = by_workspace.get(operation.workspace_id)
            if workspace is None:
                counts['failed'] += 1
                continue
            digest = _sha(result, image)
            key = (workspace.id, digest)
            artifact = artifacts_by_sha.get(key)
            if artifact is None:
                artifact = await db.scalar(select(CodingArtifact).where(
                    CodingArtifact.workspace_id == workspace.id,
                    CodingArtifact.sha256 == digest,
                    CodingArtifact.deleted_at.is_(None),
                ))
            if artifact is None:
                user = await db.get(User, workspace.user_id)
                if user is None:
                    counts['failed'] += 1
                    continue
                candidate = dict(result)
                candidate['artifact_id'] = _artifact_id(result.get('artifact_id'), operation.created_at, digest)
                candidate['artifact_sha256'] = digest
                if not apply:
                    counts['uploaded'] += 1
                    continue
                try:
                    artifact, url = await store_shared_artifact(db, user, workspace, candidate)
                except (ArtifactStorageUnavailable, ValueError) as exc:
                    print(f"  operation {operation.id}: {exc}")
                    counts['failed'] += 1
                    continue
                artifacts_by_sha[key] = artifact
                urls_by_sha[key] = url
                counts['uploaded'] += 1
            artifacts_by_sha.setdefault(key, artifact)
            result.pop('image_data', None)
            result['artifact_id'] = artifact.artifact_id
            result['artifact_record_id'] = str(artifact.id)
            result['artifact_shared'] = True
            if key in urls_by_sha:
                result['artifact_url'] = urls_by_sha[key]
            operation.result = result
            counts['operations'] += 1
            if apply:
                await db.commit()

        messages = list(await db.scalars(select(Message).where(Message.tenant_id == tenant_id)))
        for message in messages:
            rows = message.tool_calls_log
            if not isinstance(rows, list):
                continue
            changed = False
            next_rows = []
            for row in rows:
                if not isinstance(row, dict):
                    next_rows.append(row)
                    continue
                activity = row.get('activity')
                if not isinstance(activity, dict) or activity.get('operation') != 'browser_screenshot':
                    next_rows.append(row)
                    continue
                image = activity.get('image_data')
                if not image:
                    next_rows.append(row)
                    continue
                workspace = by_conversation.get(message.conversation_id)
                if workspace is None:
                    next_rows.append(row)
                    counts['failed'] += 1
                    continue
                digest = _sha(activity, image)
                key = (workspace.id, digest)
                artifact = artifacts_by_sha.get(key)
                if artifact is None:
                    artifact = await db.scalar(select(CodingArtifact).where(
                        CodingArtifact.workspace_id == workspace.id,
                        CodingArtifact.sha256 == digest,
                        CodingArtifact.deleted_at.is_(None),
                    ))
                if artifact is None:
                    next_rows.append(row)
                    counts['failed'] += 1
                    continue
                updated = dict(activity)
                updated.pop('image_data', None)
                updated['artifact_id'] = artifact.artifact_id
                updated['artifact_record_id'] = str(artifact.id)
                updated['artifact_shared'] = True
                if key in urls_by_sha:
                    updated['artifact_url'] = urls_by_sha[key]
                next_rows.append({**row, 'activity': updated})
                changed = True
                counts['messages'] += 1
                continue
            if changed:
                message.tool_calls_log = next_rows
                if apply:
                    await db.commit()
        if apply:
            await db.commit()
    return counts


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    async with async_session_factory() as db:
        tenant_ids = list((await db.scalars(select(CodingWorkspace.tenant_id).distinct())).all())
    total = {'operations': 0, 'messages': 0, 'uploaded': 0, 'failed': 0, 'skipped': 0}
    for tenant_id in tenant_ids:
        token = set_current_tenant(tenant_id)
        try:
            counts = await migrate_tenant(tenant_id, args.apply)
        finally:
            reset_current_tenant(token)
        print(f"tenant {tenant_id}: {counts}")
        for key in total:
            total[key] += counts[key]
    print(('applied: ' if args.apply else 'dry-run: ') + str(total))


if __name__ == '__main__':
    asyncio.run(main())
