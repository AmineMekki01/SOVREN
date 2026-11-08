import asyncio

import pytest
from fastapi import HTTPException

from app.core.errors import ERROR_DEFINITIONS, AppError, ErrorCode, classify_exception


REQUIRED_CODES = {
    "authentication_required",
    "permission_denied",
    "tenant_context_missing",
    "agent_unavailable",
    "knowledge_no_match",
    "knowledge_unavailable",
    "provider_unavailable",
    "coding_desktop_unavailable",
    "coding_executor_unavailable",
    "coding_desktop_timed_out",
    "credit_exhausted",
    "run_cancelled",
    "run_timed_out",
    "run_limit_reached",
    "tool_approval_required",
    "tool_failed",
    "invalid_request",
    "internal_error",
}


def test_error_taxonomy_contains_every_required_stable_code():
    assert {code.value for code in ErrorCode} == REQUIRED_CODES
    assert set(ERROR_DEFINITIONS) == set(ErrorCode)


def test_unknown_exception_is_safe_and_retryable_without_leaking_text():
    error = classify_exception(
        RuntimeError("postgresql://admin:secret@db/private?token=credential")
    )

    assert error.payload() == {
        "detail": "Something went wrong. Please try again.",
        "code": "internal_error",
        "retryable": True,
    }
    assert "secret" not in error.detail


def test_graph_limit_has_a_specific_safe_error():
    from langgraph.errors import GraphRecursionError

    error = classify_exception(GraphRecursionError("private graph state"))
    assert error.code is ErrorCode.RUN_LIMIT_REACHED
    assert error.retryable is True
    assert "private" not in error.detail


def test_explicit_app_error_preserves_only_authored_public_detail():
    error = classify_exception(
        AppError(
            ErrorCode.AGENT_UNAVAILABLE,
            detail="This agent needs administrator configuration.",
            retryable=False,
        )
    )

    assert error.code is ErrorCode.AGENT_UNAVAILABLE
    assert error.retryable is False
    assert error.detail == "This agent needs administrator configuration."


def test_cancelled_and_timed_out_runs_have_distinct_terminal_codes():
    cancelled = classify_exception(asyncio.CancelledError())
    timed_out = classify_exception(asyncio.TimeoutError())

    assert cancelled.code is ErrorCode.RUN_CANCELLED
    assert cancelled.retryable is False
    assert timed_out.code is ErrorCode.RUN_TIMED_OUT
    assert timed_out.retryable is True


def test_http_5xx_detail_is_replaced_but_safe_4xx_detail_is_preserved():
    server_error = classify_exception(
        HTTPException(status_code=503, detail="https://provider?api_key=secret")
    )
    request_error = classify_exception(
        HTTPException(status_code=422, detail="Choose one of the offered values.")
    )

    assert server_error.code is ErrorCode.PROVIDER_UNAVAILABLE
    assert "provider" not in server_error.detail.lower()
    assert request_error.code is ErrorCode.INVALID_REQUEST
    assert request_error.detail == "Choose one of the offered values."


@pytest.mark.asyncio
async def test_rest_authentication_error_has_machine_code_and_retryability(client):
    response = await client.get("/api/conversations")

    assert response.status_code == 401
    assert response.json()["code"] == "authentication_required"
    assert response.json()["retryable"] is False


@pytest.mark.asyncio
async def test_rest_validation_error_has_contract_and_structured_issues(client):
    response = await client.post("/api/auth/login", json={"email": 42})

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "invalid_request"
    assert body["retryable"] is False
    assert body["detail"] == "The request is invalid."
    assert body["issues"]
