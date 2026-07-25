"""Unit tests for the shared S3 helper. Pure-function cache-key derivation
needs no mocking; presigned URL generation mocks boto3."""
from unittest.mock import MagicMock

from app.integrations.s3 import derive_parquet_cache_key, get_s3_client, presigned_get_url


def test_derive_parquet_cache_key_appends_suffix():
    assert derive_parquet_cache_key("conversations/abc/sales.xlsx") == "conversations/abc/sales.xlsx.parsed.parquet"


def test_derive_parquet_cache_key_is_deterministic():
    key = "a/b/c.csv"
    assert derive_parquet_cache_key(key) == derive_parquet_cache_key(key)


def test_get_s3_client_passes_endpoint_when_present():
    client = get_s3_client({"access_key": "k", "secret_key": "s", "region": "eu", "endpoint_url": "http://minio:9000"})
    assert client.meta.endpoint_url == "http://minio:9000"


def test_presigned_get_url_calls_boto_generate():
    mock_client = MagicMock()
    mock_client.generate_presigned_url.return_value = "http://signed"
    url = presigned_get_url(mock_client, "bucket", "key")
    assert url == "http://signed"
    mock_client.generate_presigned_url.assert_called_once_with(
        "get_object", Params={"Bucket": "bucket", "Key": "key"}, ExpiresIn=3600
    )
