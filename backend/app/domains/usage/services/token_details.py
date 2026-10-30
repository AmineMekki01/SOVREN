"""Normalize provider usage into inclusive totals and optional cache details."""

from collections.abc import Mapping

from pydantic import BaseModel

_MAX_TOKENS = 2_147_483_647


def _count(value):
    if value is None:
        return None
    if type(value) is not int or not 0 <= value <= _MAX_TOKENS:
        raise ValueError("Provider token counts must be non-negative integers.")
    return value


def token_details(usage: Mapping | BaseModel) -> dict:
    """Return persistence arguments for LangChain, OpenAI, Mistral or Anthropic usage.

    LangChain and OpenAI totals include cached input. Native Anthropic input
    excludes both cache reads and writes. Missing detail stays unknown, not zero.
    Invalid counters raise ValueError rather than creating a false cache discount.
    """
    if isinstance(usage, BaseModel):
        usage = usage.model_dump()
    if not isinstance(usage, Mapping):
        raise ValueError("Provider usage must be an object.")
    inputs = _count(usage.get("prompt_tokens", usage.get("input_tokens", 0))) or 0
    outputs = _count(usage.get("completion_tokens", usage.get("output_tokens", 0))) or 0
    details = usage.get("input_token_details") or {}
    prompt = usage.get("prompt_tokens_details") or usage.get("input_tokens_details") or {}
    output = usage.get("output_token_details") or usage.get("completion_tokens_details") or usage.get("output_tokens_details") or {}
    if not all(isinstance(value, Mapping) for value in (details, prompt, output)):
        raise ValueError("Provider token details must be objects.")
    read = _count(details.get("cache_read", usage.get("cache_read_input_tokens", prompt.get("cached_tokens"))))
    write = _count(details.get("cache_creation", usage.get("cache_creation_input_tokens", prompt.get("cache_write_tokens", prompt.get("cache_creation_tokens")))))
    reasoning = _count(output.get("reasoning", output.get("reasoning_tokens")))
    creation = usage.get("cache_creation") or prompt.get("cache_write_tokens_details") or prompt.get("cache_creation_token_details") or prompt.get("cache_creation") or {}
    if not isinstance(creation, Mapping):
        raise ValueError("Provider cache creation details must be an object.")
    by_ttl = {ttl: _count(creation[key]) for ttl, key in (
        ("5m", "ephemeral_5m_input_tokens"), ("1h", "ephemeral_1h_input_tokens"),
        ("30m", "ttl_30m_tokens"), ("12h", "ttl_12h_tokens"),
    ) if key in creation and creation[key] is not None}
    if by_ttl and write is None:
        write = sum(by_ttl.values())
    if "prompt_tokens" not in usage and "input_token_details" not in usage and (
        "cache_read_input_tokens" in usage or "cache_creation_input_tokens" in usage
    ):
        inputs += (read or 0) + (write or 0)
    if (read or 0) + (write or 0) > inputs or inputs > _MAX_TOKENS:
        raise ValueError("Cached input exceeds the inclusive input total.")
    if by_ttl and sum(by_ttl.values()) != write:
        raise ValueError("Cache write lifetimes do not reconcile with total writes.")
    if reasoning is not None and reasoning > outputs:
        raise ValueError("Reasoning tokens exceed the output total.")
    result = {"input_tokens": inputs, "output_tokens": outputs}
    result.update({key: value for key, value in {
        "cache_read_tokens": read, "cache_write_tokens": write,
        "reasoning_tokens": reasoning, "cache_write_tokens_by_ttl": by_ttl or None,
    }.items() if value is not None})
    return result
