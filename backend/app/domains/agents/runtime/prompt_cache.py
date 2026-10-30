"""Provider-native cache hints without sharing tenant or conversation identities."""

import hashlib

from app.core.execution_context import current_context


def cache_request(entry, messages, options, model_options):
    """Copy request options and cacheable messages, never mutating stored history.

    Only managed routes call this helper. Keys contain no prompt data or secrets.
    Disposable live context is excluded from explicit Anthropic breakpoints.
    Standard ephemeral retention is used; extended retention is never enabled.
    """
    options = dict(options)
    provider = entry.litellm_model.split("/", 1)[0]
    ctx = current_context()
    if provider in {"openai", "mistral"} and ctx and ctx.tenant_id and ctx.conversation_id:
        identity = "\0".join(("sovren-cache-v1", str(ctx.tenant_id), str(ctx.conversation_id), entry.litellm_model))
        key = hashlib.sha256(identity.encode()).hexdigest()
        # Bypass stale SDK model-name parameter lists, including Responses.
        options["extra_body"] = {
            **(model_options.get("extra_body") or {}), **(options.get("extra_body") or {}),
            "prompt_cache_key": key,
        }
    if provider != "anthropic" or not isinstance(messages, list):
        return messages, options
    eligible = [i for i, message in enumerate(messages)
                if not (getattr(message, "additional_kwargs", {}) or {}).get("sovren_live_context")]
    if not eligible:
        return messages, options
    system = next((i for i in eligible if getattr(messages[i], "type", None) == "system"), None)
    marked = {eligible[-1]}
    if system is not None:
        marked.add(system)
    messages = list(messages)
    for i in marked:
        message = messages[i]
        if isinstance(message.content, str):
            if not message.content:
                continue
            content = [{"type": "text", "text": message.content}]
        elif isinstance(message.content, list):
            content = [dict(part) if isinstance(part, dict) else part for part in message.content]
        else:
            continue
        # Thinking blocks have provider signatures and must remain untouched.
        last = next((j for j in range(len(content) - 1, -1, -1)
                     if isinstance(content[j], dict) and content[j].get("type") == "text"), None)
        if last is not None:
            content[last] = {**content[last], "cache_control": {"type": "ephemeral"}}
            messages[i] = message.model_copy(update={"content": content})
    return messages, options
