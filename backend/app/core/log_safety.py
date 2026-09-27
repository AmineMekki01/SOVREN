"""Shared log-safety policy.

Application logs must never carry prompts, completions, retrieved or memory
content, tool output, SQL data, credentials, or signed URLs. Call sites emit
counts, lengths, IDs and error categories instead; the emit formatters are
the last line of defense: every emitted line is scrubbed of URL query
strings/fragments and credential values, including the rendered exception
traceback (HTTP-client errors otherwise leak request URLs carrying signed
params).

The policy holds in every environment and is independent of the tenant's
tracing mode -- masked/off protects Langfuse, this protects Loki.
"""

import logging
import re

# URL query strings are where presigned params and API keys hide; the path
# alone stays useful for debugging.
_URL_QUERY_RE = re.compile(
    r"\b(https?://[^\s\)\]\[{}\"'<>`\\]+?)[?#][^\s\)\]\[{}\"'<>`\\]*",
    re.IGNORECASE,
)
# An optional scheme word is consumed with the value, otherwise
# "Authorization: Bearer <jwt>" would only redact "Bearer" and leak the token.
_CRED_HEADER_RE = re.compile(
    r"\b(authorization|proxy-authorization|x-api-key|x-auth-token|cookie|set-cookie)"
    r"(\s*[:=]\s*)(?:[\"']?(?:bearer|basic|token)\s+)?[\"']?[^\s\"';,]+",
    re.IGNORECASE,
)
# The case-sensitive lookahead requires a digit/uppercase/symbol, so prose
# like "bearer authentication" (all-lowercase words) isn't redacted.
_BEARER_RE = re.compile(
    r"\b(bearer|basic)\s+(?=(?-i:[A-Za-z0-9._~+/=:\-]*[0-9A-Z._~+/=:\-]))"
    r"[A-Za-z0-9._~+/=:\-]{8,}",
    re.IGNORECASE,
)
# Anchored on a word boundary so counters like input_tokens=123 survive.
_SECRET_PARAM_RE = re.compile(
    r"\b(sig|signature|token|access_token|api[-_]?key|client_secret|password|secret"
    r"|x-amz-signature|x-amz-credential|x-amz-security-token)=[^\s&\"']+",
    re.IGNORECASE,
)
# High-entropy token shapes: internal API keys, provider keys, JWTs.
_TOKEN_SHAPE_RE = re.compile(
    r"\b(sovren_sk_[A-Za-z0-9]+|sk-[A-Za-z0-9_-]{16,}"
    r"|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)\b"
)

_PATTERNS = (_URL_QUERY_RE, _CRED_HEADER_RE, _BEARER_RE, _SECRET_PARAM_RE, _TOKEN_SHAPE_RE)


def scrub_log_text(text: str) -> str:
    """Redact credential values and URL query strings from log output."""
    if not text:
        return text
    text = _URL_QUERY_RE.sub(r"\1[?redacted]", text)
    text = _TOKEN_SHAPE_RE.sub("[redacted]", text)
    text = _CRED_HEADER_RE.sub(r"\1\2[redacted]", text)
    text = _BEARER_RE.sub(r"\1 [redacted]", text)
    text = _SECRET_PARAM_RE.sub(r"\1=[redacted]", text)
    return text


def redact_url(url: str) -> str:
    """Strip query string/fragment from a URL before it reaches a log line."""
    if not url:
        return url
    return _URL_QUERY_RE.sub(r"\1[?redacted]", url)


class SanitizingFormatter(logging.Formatter):
    """Formatter that scrubs the rendered line (message + traceback)."""

    def format(self, record: logging.LogRecord) -> str:
        return scrub_log_text(super().format(record))
