"""Preserve native Responses cache writes across the installed LiteLLM bridge.

The bridge copies a fixed list of usage fields before LangChain sees them. This
small, idempotent compatibility hook retains only billing counters; it never
changes provider requests, content, retention or prices. Remove when the upstream
adapter preserves these fields (covered by real transport fixtures).
"""
from collections.abc import Mapping

from pydantic import BaseModel


def install_responses_usage_compatibility():
    from litellm.responses.utils import ResponseAPILoggingUtils

    original = ResponseAPILoggingUtils._transform_response_api_usage_to_chat_usage
    if getattr(original, "_sovren_usage_compat", False):
        return

    def preserve(usage):
        result = original(usage)
        raw = usage.model_dump() if isinstance(usage, BaseModel) else usage
        if not isinstance(raw, Mapping):
            return result
        details = raw.get("input_tokens_details") or {}
        if not isinstance(details, Mapping):
            return result
        if details.get("cache_write_tokens") is not None:
            result.prompt_tokens_details = result.prompt_tokens_details or {}
            prompt = result.prompt_tokens_details
            if isinstance(prompt, dict):
                prompt["cache_creation_tokens"] = details["cache_write_tokens"]
            else:
                prompt.cache_creation_tokens = details["cache_write_tokens"]
        if details.get("cache_write_tokens_details") is not None:
            result.cache_creation = details["cache_write_tokens_details"]
            # The streaming bridge reconstructs Usage from its declared prompt
            # details, dropping top-level provider extras. Keep the native TTL
            # names in that preserved object as well.
            prompt = result.prompt_tokens_details
            if isinstance(prompt, dict):
                prompt["cache_write_tokens_details"] = details["cache_write_tokens_details"]
            elif prompt is not None:
                prompt.cache_write_tokens_details = details["cache_write_tokens_details"]
        return result

    preserve._sovren_usage_compat = True
    ResponseAPILoggingUtils._transform_response_api_usage_to_chat_usage = staticmethod(preserve)
