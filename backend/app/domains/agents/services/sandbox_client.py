"""HTTP client for sandbox-runner's /execute endpoint, plus the helpers that
turn ChatAttachment rows into the dataframe_refs it expects. backend never
touches the Docker socket -- this is the only thing that talks to
sandbox-runner, which lives on the internal Docker network as 'sandbox-runner'."""
from typing import Any, Callable

import httpx
from sqlalchemy import select

from app.core.config import settings
from app.clients.s3 import derive_parquet_cache_key, get_s3_client


def build_dataframe_refs(
    attachments: list[dict],
    get_url: Callable[[str, str], str],
    put_url: Callable[[str, str], str],
) -> list[dict]:
    """attachments: [{id, filename, s3_bucket, s3_key}, ...]
    get_url/put_url: (bucket, key) -> presigned URL, injected so this stays
    pure and testable without real boto3 credentials."""
    refs = []
    for index, att in enumerate(attachments, start=1):
        cache_key = derive_parquet_cache_key(att["s3_key"])
        refs.append({
            # User filenames are display-only. The runner accepts only this
            # generated identifier as a dataframe/filesystem key.
            "name": f"df_{index}",
            "display_name": att["filename"],
            "source_get_url": get_url(att["s3_bucket"], att["s3_key"]),
            "cache_get_url": get_url(att["s3_bucket"], cache_key),
            "cache_put_url": put_url(att["s3_bucket"], cache_key),
        })
    return refs


def dataframe_internal_ids(attachments: list[dict]) -> list[str]:
    """The stable keys exposed to agent-authored sandbox code."""
    return [f"df_{index}" for index, _ in enumerate(attachments, start=1)]


async def call_sandbox(code: str, dataframe_refs: list[dict], timeout_seconds: int = 30, *, saved_results: dict | None = None) -> dict:
    """Returns {"stdout": str, "error": str | None, "charts": dict,
    "row_counts": dict, "truncated": dict}."""
    async with httpx.AsyncClient(timeout=timeout_seconds + 15) as client:
        payload = {"code": code, "dataframe_refs": dataframe_refs, "timeout_seconds": timeout_seconds}
        if saved_results:
            payload["saved_results"] = saved_results
        resp = await client.post(
            f"{settings.sandbox_runner_url}/execute",
            json=payload,
            headers={"X-Sandbox-Token": settings.sandbox_token},
        )
        from app.domains.usage.services.token_tracker import record_unpriced_operation

        await record_unpriced_operation(
            operation="sandbox_execution",
            provider="sandbox_runner",
            model="sandbox-runner",
            resource_unit="execution",
        )
        resp.raise_for_status()
        return resp.json()


async def resolve_s3_upload_client() -> Any:
    """Returns a boto3 S3 client for the configured chat-upload connector,
    mirroring the resolution in chat/routers/uploads.py exactly (same
    UploadSettings -> Connector -> credentials chain). Opens its own
    short-lived DB session since graph-execution tool/inspect code doesn't
    have a request-scoped session threaded through LangGraph state.

    Uses tenant_scoped_session (not the raw session factory) because the
    UploadSettings/Connector lookups below have no explicit tenant_id filter
    and rely entirely on Postgres RLS to scope to the right tenant -- see
    tenant_scoped_session's docstring for why the raw factory silently skips
    that enforcement.

    Raises RuntimeError if uploads aren't configured -- the caller (the
    execute_code dispatch branch, or the schema-inspect step) is expected to
    catch this and surface a clean error rather than let it propagate as an
    unhandled exception mid-turn.
    """
    from app.db.session import tenant_scoped_session
    from app.domains.connectors.services.credentials import get_connector_credentials
    from app.models import Connector, UploadSettings

    async with tenant_scoped_session() as session:
        upload_settings = await session.scalar(select(UploadSettings))
        if upload_settings is None or not upload_settings.s3_bucket:
            raise RuntimeError("Upload S3 connector is not configured")

        connector = None
        if upload_settings.s3_connector_id:
            connector = await session.scalar(
                select(Connector).where(Connector.id == upload_settings.s3_connector_id)
            )
        if connector is None:
            connector = await session.scalar(select(Connector).where(Connector.connector_type == "s3"))
        if connector is None:
            raise RuntimeError("No S3 connector available for uploads")

        credentials = get_connector_credentials(connector)
        return get_s3_client(credentials)
