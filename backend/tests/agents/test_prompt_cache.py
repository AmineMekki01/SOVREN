"""Provider cache hints remain scoped, deterministic and non-mutating."""

from dataclasses import replace

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

from app.core.execution_context import ExecutionContext, reset_execution_context, set_execution_context
from app.domains.agents.runtime.catalogue import ModelEntry
from app.domains.agents.runtime.prompt_cache import cache_request


ENTRY = ModelEntry(id="fixture", litellm_model="mistral/fixture", profile="eu_sovereign",
                   jurisdiction="EU", context_window=128000, label="Fixture", api_key_setting="")


def _options(provider, tenant="tenant-a", conversation="conversation-a"):
    token = set_execution_context(ExecutionContext(tenant_id=tenant, conversation_id=conversation))
    try:
        return cache_request(replace(ENTRY, litellm_model=f"{provider}/fixture"), [], {}, {
            "extra_body": {"reasoning_effort": "high"},
        })[1]
    finally:
        reset_execution_context(token)


def test_cache_keys_are_stable_scoped_and_preserve_mistral_options():
    options = _options("mistral")
    assert options == _options("mistral")
    assert options != _options("mistral", tenant="tenant-b")
    assert options != _options("mistral", conversation="conversation-b")
    assert options["extra_body"]["reasoning_effort"] == "high"
    assert len(options["extra_body"]["prompt_cache_key"]) == 64
    assert "tenant-a" not in str(options)
    assert "prompt_cache_key" in _options("openai")["extra_body"]
    assert _options("scaleway") == {}


def test_anthropic_marks_history_not_disposable_live_context():
    live = SystemMessage(content="Current evidence", additional_kwargs={"sovren_live_context": True})
    messages = [SystemMessage(content="Stable policy"), HumanMessage(content="Question"),
                ToolMessage(content="Read result", tool_call_id="fixture"), live]
    updated, options = cache_request(replace(ENTRY, litellm_model="anthropic/fixture"), messages, {}, {})
    assert options == {}
    assert isinstance(messages[0].content, str) and isinstance(messages[2].content, str)
    assert updated[0].content[-1]["cache_control"] == {"type": "ephemeral"}
    assert updated[2].content[-1]["cache_control"] == {"type": "ephemeral"}
    assert updated[-1] is live


def test_anthropic_does_not_change_signed_thinking_blocks():
    thinking = {"type": "thinking", "thinking": "fixture", "signature": "fixture"}
    message = SystemMessage(content=[{"type": "text", "text": "Policy"}, thinking])
    updated, _ = cache_request(replace(ENTRY, litellm_model="anthropic/fixture"), [message], {}, {})
    assert updated[0].content[-1] == thinking
    assert "cache_control" not in thinking
