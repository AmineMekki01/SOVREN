"""Tenant-scoped S3 client resolution, shared by chat and platform purge tasks."""


async def build_s3_client(db):
    """The tenant's configured S3 client, or None if uploads were never set up.

    Shared by the expired-attachment purge and the full tenant purge -- both
    need to delete objects from wherever this tenant's uploads actually live.

    Mirrors the exact connector-resolution order `chat_upload.py` and
    `feedback.py` use to *write* these objects in the first place: an
    explicit `s3_connector_id` if set, else whatever "s3"-type connector the
    tenant has. Checking only `s3_connector_id` (as this used to) would
    silently skip real objects for any tenant relying on that fallback --
    the exact same tenant's uploads went through the same fallback to land
    in S3, so deleting them has to resolve the connector the same way.
    """
    from sqlalchemy import select

    from app.models import Connector, UploadSettings

    upload_settings = await db.scalar(select(UploadSettings))
    if not upload_settings:
        return None

    connector = None
    if upload_settings.s3_connector_id:
        connector = await db.scalar(
            select(Connector).where(Connector.id == upload_settings.s3_connector_id)
        )
    if connector is None:
        connector = await db.scalar(
            select(Connector).where(Connector.connector_type == "s3")
        )
    if not connector:
        return None

    from app.domains.connectors.secret_schemas import DEFAULT_S3_REGION
    from app.domains.connectors.services.credentials import get_connector_credentials

    credentials = get_connector_credentials(connector)

    import boto3

    kwargs = {
        "aws_access_key_id": credentials.get("access_key"),
        "aws_secret_access_key": credentials.get("secret_key"),
        "region_name": credentials.get("region") or DEFAULT_S3_REGION,
    }
    endpoint = credentials.get("endpoint_url")
    if endpoint:
        kwargs["endpoint_url"] = endpoint
    return boto3.client("s3", **kwargs)
