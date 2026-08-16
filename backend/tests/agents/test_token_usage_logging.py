"""A bug in token-usage recording silently undercounts billing with no
alerting if it logs at debug -- these two call sites must surface at warning
or above (see app.domains.agents.graph)."""

from types import SimpleNamespace

from app.domains.agents.graph import (
    _extract_and_record_tokens,
    _record_usage_from_context,
    reset_workflow_usage_context,
    set_workflow_usage_context,
)


def test_extract_and_record_tokens_failure_logs_at_warning_not_debug(caplog):
    response = SimpleNamespace(usage_metadata={"input_tokens": 5, "output_tokens": 3})

    with caplog.at_level("WARNING", logger="app.domains.agents.graph"):
        _extract_and_record_tokens(response, "chat", "gpt-4", None)

    assert any(
        record.levelname == "WARNING" and "Could not extract/record token usage" in record.message
        for record in caplog.records
    )


def test_record_usage_from_context_failure_logs_at_warning_not_debug(caplog):
    token = set_workflow_usage_context(user_id="u1", conversation_id="c1", agent_slug="chat")
    try:
        response = SimpleNamespace(usage_metadata=42)

        with caplog.at_level("WARNING", logger="app.domains.agents.graph"):
            _record_usage_from_context(response, "gpt-4")
    finally:
        reset_workflow_usage_context(token)

    assert any(
        record.levelname == "WARNING" and "Could not extract/record token usage for internal call" in record.message
        for record in caplog.records
    )
