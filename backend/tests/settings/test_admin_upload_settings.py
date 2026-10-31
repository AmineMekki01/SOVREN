"""Tests for admin upload settings API."""

import pytest


pytestmark = pytest.mark.asyncio


async def test_get_upload_settings_admin_only(client, auth_headers):
    res = await client.get("/api/admin/upload-settings", headers=auth_headers)
    assert res.status_code == 403


async def test_get_upload_settings_creates_default(client, admin_headers):
    res = await client.get("/api/admin/upload-settings", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()
    assert "enabled" in data
    assert "s3_bucket" in data


async def test_update_upload_settings(client, admin_headers):
    res = await client.put(
        "/api/admin/upload-settings",
        headers=admin_headers,
        json={"enabled": True, "s3_bucket": "test-bucket"},
    )
    assert res.status_code == 200
    assert res.json()["enabled"] is True
    assert res.json()["s3_bucket"] == "test-bucket"


async def test_update_partial(client, admin_headers):
    await client.put(
        "/api/admin/upload-settings",
        headers=admin_headers,
        json={"s3_bucket": "first-bucket"},
    )
    res = await client.put(
        "/api/admin/upload-settings",
        headers=admin_headers,
        json={"retention_days": 60},
    )
    assert res.status_code == 200
    assert res.json()["retention_days"] == 60
    assert res.json()["s3_bucket"] == "first-bucket"

async def test_disabling_uploads_requires_explicit_confirmation(client, admin_headers):
    enabled = await client.put(
        "/api/admin/upload-settings", headers=admin_headers,
        json={"enabled": True, "s3_bucket": "test-bucket"},
    )
    assert enabled.status_code == 200
    rejected = await client.put(
        "/api/admin/upload-settings", headers=admin_headers,
        json={"enabled": False},
    )
    assert rejected.status_code == 409
    confirmed = await client.put(
        "/api/admin/upload-settings", headers=admin_headers,
        json={"enabled": False, "confirm_disable": True},
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["enabled"] is False
