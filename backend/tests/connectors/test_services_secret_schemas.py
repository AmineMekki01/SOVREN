"""Tests for the typed secret field registry (app.domains.connectors.secret_schemas)."""

from app.domains.connectors.secret_schemas import non_sensitive_fields, validate_credentials, validate_s3_region


def test_validate_credentials_missing_required_field():
    missing = validate_credentials("jira", {"base_url": "https://x.atlassian.net"})
    assert set(missing) == {"email", "api_token"}


def test_validate_credentials_all_present():
    missing = validate_credentials(
        "jira", {"base_url": "https://x.atlassian.net", "email": "a@b.com", "api_token": "tok"}
    )
    assert missing == []


def test_validate_credentials_optional_field_not_required():
    missing = validate_credentials("s3", {"access_key": "a", "secret_key": "b"})
    assert missing == []


def test_validate_credentials_custom_type_has_no_schema():
    assert validate_credentials("custom", {"anything": "goes"}) == []


def test_non_sensitive_fields_filters_out_sensitive_keys():
    creds = {"base_url": "https://x.atlassian.net", "email": "a@b.com", "api_token": "super-secret"}
    revealed = non_sensitive_fields("jira", creds)
    assert revealed == {"base_url": "https://x.atlassian.net", "email": "a@b.com"}
    assert "api_token" not in revealed


def test_non_sensitive_fields_custom_type_reveals_nothing():
    assert non_sensitive_fields("custom", {"anything": "goes"}) == {}


def test_validate_s3_region_accepts_an_eu_region():
    assert validate_s3_region("s3", {"region": "eu-west-3"}) is None


def test_validate_s3_region_rejects_a_non_eu_region():
    """Uploaded chat attachments must not silently land outside the EU --
    a real-AWS S3 secret pointed at a US region breaks that guarantee."""
    error = validate_s3_region("s3", {"region": "us-east-1"})
    assert error is not None
    assert "us-east-1" in error


def test_validate_s3_region_rejects_a_missing_region():
    """No region + no endpoint_url used to silently default to us-east-1
    downstream -- that default must never be reachable again."""
    error = validate_s3_region("s3", {})
    assert error is not None


def test_validate_s3_region_skips_check_when_endpoint_url_is_set():
    """An explicit endpoint_url means a different S3-compatible provider
    (OVH, Scaleway, MinIO...) is in play; its residency is the admin's own
    choice of URL, not something an AWS-region allowlist can judge."""
    assert validate_s3_region("s3", {"endpoint_url": "https://s3.gra.io.cloud.ovh.net"}) is None


def test_validate_s3_region_skips_non_s3_secret_types():
    assert validate_s3_region("jira", {}) is None
