"""Stable, transport-neutral errors safe to expose to clients."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from enum import StrEnum

from fastapi import HTTPException, status


class ErrorCode(StrEnum):
    AUTHENTICATION_REQUIRED = "authentication_required"
    PERMISSION_DENIED = "permission_denied"
    TENANT_CONTEXT_MISSING = "tenant_context_missing"
    AGENT_UNAVAILABLE = "agent_unavailable"
    KNOWLEDGE_NO_MATCH = "knowledge_no_match"
    KNOWLEDGE_UNAVAILABLE = "knowledge_unavailable"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    CODING_DESKTOP_UNAVAILABLE = "coding_desktop_unavailable"
    CODING_EXECUTOR_UNAVAILABLE = "coding_executor_unavailable"
    CODING_DESKTOP_TIMED_OUT = "coding_desktop_timed_out"
    CREDIT_EXHAUSTED = "credit_exhausted"
    RUN_CANCELLED = "run_cancelled"
    RUN_TIMED_OUT = "run_timed_out"
    RUN_LIMIT_REACHED = "run_limit_reached"
    TOOL_APPROVAL_REQUIRED = "tool_approval_required"
    TOOL_FAILED = "tool_failed"
    INVALID_REQUEST = "invalid_request"
    INTERNAL_ERROR = "internal_error"


@dataclass(frozen=True, slots=True)
class ErrorDefinition:
    detail: str
    status_code: int
    retryable: bool = False


ERROR_DEFINITIONS: dict[ErrorCode, ErrorDefinition] = {
    ErrorCode.AUTHENTICATION_REQUIRED: ErrorDefinition(
        "Authentication is required.", status.HTTP_401_UNAUTHORIZED
    ),
    ErrorCode.PERMISSION_DENIED: ErrorDefinition(
        "You do not have permission to perform this action.", status.HTTP_403_FORBIDDEN
    ),
    ErrorCode.TENANT_CONTEXT_MISSING: ErrorDefinition(
        "Your organization context is missing.", status.HTTP_403_FORBIDDEN
    ),
    ErrorCode.AGENT_UNAVAILABLE: ErrorDefinition(
        "The requested agent is unavailable.", status.HTTP_503_SERVICE_UNAVAILABLE, True
    ),
    ErrorCode.KNOWLEDGE_NO_MATCH: ErrorDefinition(
        "No relevant knowledge was found.", status.HTTP_404_NOT_FOUND
    ),
    ErrorCode.KNOWLEDGE_UNAVAILABLE: ErrorDefinition(
        "The knowledge service is temporarily unavailable.", status.HTTP_503_SERVICE_UNAVAILABLE, True
    ),
    ErrorCode.PROVIDER_UNAVAILABLE: ErrorDefinition(
        "The AI service is temporarily unavailable. Please try again.",
        status.HTTP_503_SERVICE_UNAVAILABLE,
        True,
    ),
    ErrorCode.CODING_DESKTOP_UNAVAILABLE: ErrorDefinition(
        "Sovren Desktop did not pick up the request. Keep it open on the computer where this folder was connected, finish any active local operation, then retry.",
        status.HTTP_503_SERVICE_UNAVAILABLE, True,
    ),
    ErrorCode.CODING_EXECUTOR_UNAVAILABLE: ErrorDefinition(
        "The coding workspace service is unavailable. Existing workspace changes are retained; retry when the service is available.",
        status.HTTP_503_SERVICE_UNAVAILABLE, True,
    ),
    ErrorCode.CODING_DESKTOP_TIMED_OUT: ErrorDefinition(
        "Sovren Desktop did not report a result in time, so the outcome is unknown. Check desktop approvals and inspect local files before retrying.",
        status.HTTP_504_GATEWAY_TIMEOUT, True,
    ),
    ErrorCode.CREDIT_EXHAUSTED: ErrorDefinition(
        "Your organization has no remaining credits.", status.HTTP_402_PAYMENT_REQUIRED
    ),
    ErrorCode.RUN_CANCELLED: ErrorDefinition(
        "The run was cancelled.", status.HTTP_409_CONFLICT
    ),
    ErrorCode.RUN_TIMED_OUT: ErrorDefinition(
        "The AI service took too long to respond. Please try again.",
        status.HTTP_504_GATEWAY_TIMEOUT,
        True,
    ),
    ErrorCode.RUN_LIMIT_REACHED: ErrorDefinition(
        "The run reached its execution limit before completion. Available partial results have been preserved.",
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        True,
    ),
    ErrorCode.TOOL_APPROVAL_REQUIRED: ErrorDefinition(
        "This tool requires approval before it can run.", status.HTTP_409_CONFLICT
    ),
    ErrorCode.TOOL_FAILED: ErrorDefinition(
        "A tool could not complete the request.", status.HTTP_502_BAD_GATEWAY, True
    ),
    ErrorCode.INVALID_REQUEST: ErrorDefinition(
        "The request is invalid.", status.HTTP_400_BAD_REQUEST
    ),
    ErrorCode.INTERNAL_ERROR: ErrorDefinition(
        "Something went wrong. Please try again.", status.HTTP_500_INTERNAL_SERVER_ERROR, True
    ),
}


@dataclass(frozen=True, slots=True)
class PublicError:
    """A safe error representation shared by REST, SSE, WS, MCP and jobs."""

    code: ErrorCode
    detail: str
    retryable: bool
    status_code: int

    def payload(self) -> dict[str, str | bool]:
        return {
            "detail": self.detail,
            "code": self.code.value,
            "retryable": self.retryable,
        }


class AppError(Exception):
    """An expected application failure with client-safe presentation data."""

    def __init__(
        self,
        code: ErrorCode,
        *,
        detail: str | None = None,
        retryable: bool | None = None,
        status_code: int | None = None,
    ) -> None:
        definition = ERROR_DEFINITIONS[code]
        self.public = PublicError(
            code=code,
            detail=detail or definition.detail,
            retryable=definition.retryable if retryable is None else retryable,
            status_code=status_code or definition.status_code,
        )
        super().__init__(self.public.detail)


class CodedHTTPException(HTTPException):
    """An HTTPException whose HTTP response uses an authored error code.

    ``detail`` stays available to in-process callers (agent tools read it);
    the client response only ever carries ``public_detail`` or the code's
    authored message, never upstream text.
    """

    def __init__(self, code: ErrorCode, detail: str, *, public_detail: str | None = None,
                 retryable: bool | None = None) -> None:
        super().__init__(ERROR_DEFINITIONS[code].status_code, detail)
        self.public = public_error(code, detail=public_detail, retryable=retryable)


def public_error(
    code: ErrorCode,
    *,
    detail: str | None = None,
    retryable: bool | None = None,
    status_code: int | None = None,
) -> PublicError:
    definition = ERROR_DEFINITIONS[code]
    return PublicError(
        code=code,
        detail=detail or definition.detail,
        retryable=definition.retryable if retryable is None else retryable,
        status_code=status_code or definition.status_code,
    )


def classify_exception(exc: BaseException) -> PublicError:
    """Classify an exception without ever exposing its text to the client."""
    if isinstance(exc, (AppError, CodedHTTPException)):
        return exc.public
    if isinstance(exc, asyncio.CancelledError):
        return public_error(ErrorCode.RUN_CANCELLED)
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return public_error(ErrorCode.RUN_TIMED_OUT)

    exception_name = type(exc).__name__
    if exception_name == "GraphRecursionError":
        return public_error(ErrorCode.RUN_LIMIT_REACHED)
    if exception_name == "AuthenticationError":
        return public_error(
            ErrorCode.PROVIDER_UNAVAILABLE,
            detail="The AI service is not configured correctly. Please contact an administrator.",
            retryable=False,
        )
    if exception_name in {
        "RateLimitError",
        "ServiceUnavailableError",
        "APIConnectionError",
    }:
        return public_error(ErrorCode.PROVIDER_UNAVAILABLE)
    if exception_name == "Timeout":
        return public_error(ErrorCode.RUN_TIMED_OUT)

    if isinstance(exc, HTTPException):
        code = _code_for_http_status(exc.status_code)
        definition = ERROR_DEFINITIONS[code]
        detail = exc.detail if exc.status_code < 500 and isinstance(exc.detail, str) else definition.detail
        return public_error(code, detail=detail, status_code=exc.status_code)

    return public_error(ErrorCode.INTERNAL_ERROR)


def _code_for_http_status(status_code: int) -> ErrorCode:
    if status_code == status.HTTP_401_UNAUTHORIZED:
        return ErrorCode.AUTHENTICATION_REQUIRED
    if status_code == status.HTTP_403_FORBIDDEN:
        return ErrorCode.PERMISSION_DENIED
    if status_code == status.HTTP_402_PAYMENT_REQUIRED:
        return ErrorCode.CREDIT_EXHAUSTED
    if status_code in {status.HTTP_408_REQUEST_TIMEOUT, status.HTTP_504_GATEWAY_TIMEOUT}:
        return ErrorCode.RUN_TIMED_OUT
    if status_code in {status.HTTP_502_BAD_GATEWAY, status.HTTP_503_SERVICE_UNAVAILABLE}:
        return ErrorCode.PROVIDER_UNAVAILABLE
    if 400 <= status_code < 500:
        return ErrorCode.INVALID_REQUEST
    return ErrorCode.INTERNAL_ERROR
