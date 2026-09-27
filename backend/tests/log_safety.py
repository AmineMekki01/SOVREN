"""Log-safety assertions shared by the privacy tests.

Each test feeds a CANARY_* fixture through a content-bearing path (a user
prompt, tool result, memory row, credential, or presigned URL) and asserts
none of it reached a captured log record -- neither in the message nor in a
rendered exception traceback.
"""

import logging
import re
import traceback

PROMPT_CANARY = "CANARY user prompt about the layoffs plan"
COMPLETION_CANARY = "CANARY completion summarizing Q3 salaries"
RETRIEVED_CANARY = "CANARY retrieved paragraph about Project Taurus"
MEMORY_CANARY = "CANARY memory noting the user prefers French"
SECRET_CANARY = "CANARY-secret-9f8e7d6c5b4a"
SIGNED_URL_CANARY = "https://files.example/att.pdf?X-Amz-Signature=CANARYdeadbeef"

CANARIES = (
    PROMPT_CANARY,
    COMPLETION_CANARY,
    RETRIEVED_CANARY,
    MEMORY_CANARY,
    SECRET_CANARY,
    SIGNED_URL_CANARY,
)

# Structural leaks rejected even without a known fixture: a URL still carrying
# a query string/fragment, or a credential header with a token-shaped value.
# '[' is excluded so an already-scrubbed URL passes.
_URL_WITH_QUERY_RE = re.compile(r"https?://[^\s\[\](){}\"'<>]+[?#][^\s\[\](){}\"'<>]+")
_CRED_VALUE_RE = re.compile(
    r"(?i)\b(?:authorization|x-api-key|x-auth-token|proxy-authorization)\s*[:=]\s*"
    r"(?:bearer\s+|basic\s+|token\s+)?[A-Za-z0-9._~+/=-]{8,}"
)


def rendered(record: logging.LogRecord) -> str:
    """The text a handler would emit: message plus rendered traceback."""
    text = record.getMessage()
    if record.exc_info:
        text += "\n" + "".join(traceback.format_exception(*record.exc_info))
    if record.stack_info:
        text += "\n" + str(record.stack_info)
    return text


def assert_no_sensitive_content(caplog, *needles: str) -> None:
    """Fail if a captured record leaks a known fixture or a credential shape.

    CANARIES are always checked; pass extra `needles` for test-specific
    content (e.g. a unique prompt string fed to the code under test).
    """
    forbidden = [n for n in (*CANARIES, *needles) if n]
    leaked = []
    for record in caplog.records:
        text = rendered(record)
        reasons = [f"fixture {n!r}" for n in forbidden if n in text]
        if _URL_WITH_QUERY_RE.search(text):
            reasons.append("URL carrying a query string")
        if _CRED_VALUE_RE.search(text):
            reasons.append("credential header value")
        if reasons:
            leaked.append(f"{record.name}:{record.levelname} ({', '.join(reasons)}): {text}")
    assert not leaked, "Sensitive content reached logs:\n" + "\n\n".join(leaked)
