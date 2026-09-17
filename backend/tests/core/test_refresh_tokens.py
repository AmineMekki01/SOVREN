import uuid

import jwt
import pytest

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_access_token,
    decode_refresh_token,
)


def test_refresh_token_round_trips_with_its_version():
    uid = uuid.uuid4()
    token = create_refresh_token(uid, "session-1", 3)
    payload = decode_refresh_token(token)
    assert payload["sub"] == str(uid)
    assert payload["sid"] == "session-1"
    assert payload["version"] == 3
    assert payload["typ"] == "refresh"


def test_an_access_token_is_rejected_as_a_refresh_token():
    token = create_access_token(uuid.uuid4(), "admin", uuid.uuid4())
    with pytest.raises(jwt.PyJWTError):
        decode_refresh_token(token)


def test_a_refresh_token_is_rejected_as_an_access_token():
    """decode_access_token must not accept a refresh token, or the long-lived
    credential would authenticate every endpoint."""
    token = create_refresh_token(uuid.uuid4(), "session-2", 0)
    with pytest.raises(jwt.PyJWTError):
        decode_access_token(token)


def test_refresh_token_carries_no_role_or_tenant():
    """It is only good for minting an access token. Authorization claims are
    re-read from the database at refresh time, so a role change takes effect
    on the next refresh rather than 7 days later."""
    payload = decode_refresh_token(create_refresh_token(uuid.uuid4(), "session-3", 0))
    assert "role" not in payload
    assert "tenant_id" not in payload
