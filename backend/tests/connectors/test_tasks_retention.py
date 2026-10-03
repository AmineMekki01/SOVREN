"""Tests for the S3-connector resolution shared by both retention purges."""
from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.asyncio


async def testbuild_s3_client_uses_explicit_connector(session_factory, monkeypatch):
    from app.models import Connector, Secret, UploadSettings
    from app.domains.connectors.services.s3_client import build_s3_client

    async with session_factory() as session:
        secret = Secret(
            slug="s3-test", name="S3 test", secret_type="s3",
            credentials_encrypted="unused-in-this-test",
        )
        session.add(secret)
        await session.flush()
        connector = Connector(
            slug="s3-uploads", name="S3 uploads", connector_type="s3", secret_id=secret.id,
        )
        session.add(connector)
        await session.flush()
        session.add(UploadSettings(s3_connector_id=connector.id, s3_bucket="test-bucket"))
        await session.commit()

        mock_s3 = MagicMock()
        monkeypatch.setattr("app.domains.connectors.services.credentials.get_connector_credentials", lambda c: {
            "access_key": "x", "secret_key": "y", "region": "eu-west-3", "endpoint_url": None,
        })
        monkeypatch.setattr("boto3.client", lambda *a, **kw: mock_s3)

        client = await build_s3_client(session)
        assert client is mock_s3


async def testbuild_s3_client_falls_back_to_any_s3_connector(session_factory, monkeypatch):
    """Regression test: chat_upload.py and feedback.py both fall back to any
    connector of type 's3' when UploadSettings.s3_connector_id isn't set --
    build_s3_client must resolve the connector the same way, or it silently
    skips deleting objects that were genuinely written to that tenant's
    bucket via this exact fallback."""
    from app.models import Connector, Secret, UploadSettings
    from app.domains.connectors.services.s3_client import build_s3_client

    async with session_factory() as session:
        secret = Secret(
            slug="s3-test", name="S3 test", secret_type="s3",
            credentials_encrypted="unused-in-this-test",
        )
        session.add(secret)
        await session.flush()
        connector = Connector(
            slug="s3-fallback", name="S3 fallback", connector_type="s3", secret_id=secret.id,
        )
        session.add(connector)
        await session.flush()
        # No s3_connector_id set -- this is the fallback path.
        session.add(UploadSettings(s3_bucket="test-bucket"))
        await session.commit()

        mock_s3 = MagicMock()
        monkeypatch.setattr("app.domains.connectors.services.credentials.get_connector_credentials", lambda c: {
            "access_key": "x", "secret_key": "y", "region": "eu-west-3", "endpoint_url": None,
        })
        monkeypatch.setattr("boto3.client", lambda *a, **kw: mock_s3)

        client = await build_s3_client(session)
        assert client is mock_s3


async def testbuild_s3_client_returns_none_with_no_connector(session_factory):
    from app.models import UploadSettings
    from app.domains.connectors.services.s3_client import build_s3_client

    async with session_factory() as session:
        session.add(UploadSettings(s3_bucket=""))
        await session.commit()

        client = await build_s3_client(session)
        assert client is None
