"""Shared coding artifacts use the tenant's existing upload bucket."""
from __future__ import annotations

import asyncio
import base64
import hashlib
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.clients.s3 import get_s3_client, presigned_get_url
from app.domains.connectors.services.credentials import get_connector_credentials
from app.models import CodingArtifact, Connector, UploadSettings


class ArtifactStorageUnavailable(Exception):
    """The tenant has not configured an upload bucket."""


def _decode_data_url(value: object) -> bytes:
    if not isinstance(value, str) or not value.startswith('data:'):
        raise ValueError('Artifact image data is missing or invalid.')
    header, _, encoded = value.partition(',')
    if ';base64' not in header or not encoded:
        raise ValueError('Artifact image data is not base64 encoded.')
    try:
        return base64.b64decode(encoded, validate=True)
    except Exception as exc:
        raise ValueError('Artifact image data is not valid base64.') from exc


def _safe_artifact_id(value: object) -> str:
    artifact = str(value or '')
    if not artifact or len(artifact) > 160 or any(part in artifact for part in ('/', '\\', '..')):
        raise ValueError('Invalid artifact ID.')
    return artifact


async def _upload_settings(db) -> tuple[UploadSettings, object, str, dict]:
    settings = await db.scalar(select(UploadSettings))
    if settings is None or not settings.enabled or not settings.s3_bucket:
        raise ArtifactStorageUnavailable(
            'Shared artifacts require an enabled upload bucket. Ask your administrator to configure file uploads.')
    connector = None
    if settings.s3_connector_id:
        connector = await db.scalar(select(Connector).where(Connector.id == settings.s3_connector_id))
    if connector is None:
        connector = await db.scalar(select(Connector).where(Connector.connector_type == 's3'))
    if connector is None:
        raise ArtifactStorageUnavailable('No S3 connector is available for shared artifacts.')
    client = get_s3_client(get_connector_credentials(connector))
    prefix = settings.s3_base_prefix or ''
    if prefix and not prefix.endswith('/'):
        prefix += '/'
    return settings, client, prefix, get_connector_credentials(connector)


async def store_shared_artifact(db, user, workspace, result: dict) -> tuple[CodingArtifact, str]:
    """Upload one shared screenshot result and return metadata plus a temporary URL."""
    artifact_id = _safe_artifact_id(result.get('artifact_id'))
    data = _decode_data_url(result.get('image_data'))
    if not data or len(data) > 10_000_000:
        raise ValueError('Shared artifact is empty or too large.')
    digest = hashlib.sha256(data).hexdigest()
    expected = result.get('artifact_sha256') or result.get('screenshot_sha256')
    if expected and digest != expected:
        raise ValueError('Shared artifact checksum does not match the screenshot result.')
    settings, client, prefix, _credentials = await _upload_settings(db)
    key = f"{prefix}{user.id}/workspaces/{workspace.id}/{artifact_id}"
    extra = {}
    if settings.encryption == 'AES256':
        extra['ServerSideEncryption'] = 'AES256'
    elif settings.encryption == 'aws:kms':
        extra['ServerSideEncryption'] = 'aws:kms'
    await asyncio.to_thread(
        client.put_object,
        Bucket=settings.s3_bucket,
        Key=key,
        Body=data,
        ContentType='image/jpeg',
        Metadata={
            'user_id': str(user.id),
            'workspace_id': str(workspace.id),
            'artifact_id': artifact_id,
            'sha256': digest,
        },
        **extra,
    )
    retention = None
    if settings.retention_days > 0:
        retention = datetime.now(timezone.utc) + timedelta(days=settings.retention_days)
    artifact = CodingArtifact(
        tenant_id=user.tenant_id,
        user_id=user.id,
        conversation_id=workspace.conversation_id,
        workspace_id=workspace.id,
        artifact_id=artifact_id,
        kind='screenshot',
        mime_type='image/jpeg',
        file_size=len(data),
        sha256=digest,
        s3_bucket=settings.s3_bucket,
        s3_key=key,
        shared=True,
        retention_until=retention,
    )
    db.add(artifact)
    await db.flush()
    url = await asyncio.to_thread(
        presigned_get_url, client, settings.s3_bucket, key, 3600,
    )
    return artifact, url
