"""Shared S3/MinIO client + presigned-URL helpers. Previously
uploads.py had its own private _get_s3_client; the sandbox-file flow
(app/domains/agents/services/sandbox_client.py) needs the identical
credential-handling, so it now lives here as the single implementation."""
from app.domains.connectors.secret_schemas import DEFAULT_S3_REGION


def get_s3_client(credentials: dict):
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


def derive_parquet_cache_key(s3_key: str) -> str:
    """The derived key where a spreadsheet's parsed dataframe is cached."""
    return f"{s3_key}.parsed.parquet"


def presigned_get_url(client, bucket: str, key: str, expires: int = 3600) -> str:
    return client.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": key}, ExpiresIn=expires)


def presigned_put_url(client, bucket: str, key: str, expires: int = 3600) -> str:
    return client.generate_presigned_url("put_object", Params={"Bucket": bucket, "Key": key}, ExpiresIn=expires)
