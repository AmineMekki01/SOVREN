"""Tests for app.core.security's invite-token helpers."""

import uuid

import jwt
import pytest

from app.core.security import (
    create_access_token,
    create_invite_token,
    create_workflow_test_run_continuation_token,
    decode_invite_token,
    decode_workflow_test_run_continuation_token,
)


def test_create_and_decode_invite_token_roundtrips():
    user_id = uuid.uuid4()
    token = create_invite_token(user_id)
    payload = decode_invite_token(token)
    assert payload["sub"] == str(user_id)


def test_invite_token_rejects_a_login_token():
    """A normal login token must never be accepted as an invite token"""
    user_id = uuid.uuid4()
    login_token = create_access_token(user_id, "user", uuid.uuid4())

    with pytest.raises(jwt.InvalidTokenError):
        decode_invite_token(login_token)


def test_decode_invite_token_rejects_garbage():
    with pytest.raises(jwt.InvalidTokenError):
        decode_invite_token("not-a-real-token")


def test_create_and_decode_workflow_test_run_continuation_token_roundtrips():
    token = create_workflow_test_run_continuation_token(
        variables={"input": {}, "fetch": {"output": "ok"}},
        skipped_node_ids=["b"],
        paused_at_node_id="ask_office",
    )
    payload = decode_workflow_test_run_continuation_token(token)
    assert payload["variables"] == {"input": {}, "fetch": {"output": "ok"}}
    assert payload["skipped_node_ids"] == ["b"]
    assert payload["paused_at_node_id"] == "ask_office"


def test_workflow_test_run_continuation_token_rejects_a_login_token():
    user_id = uuid.uuid4()
    login_token = create_access_token(user_id, "user", uuid.uuid4())

    with pytest.raises(jwt.InvalidTokenError):
        decode_workflow_test_run_continuation_token(login_token)


def test_decode_workflow_test_run_continuation_token_rejects_garbage():
    with pytest.raises(jwt.InvalidTokenError):
        decode_workflow_test_run_continuation_token("not-a-real-token")
