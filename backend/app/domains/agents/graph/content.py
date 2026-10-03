"""Flatten LangChain message content to plain text.

Reasoning models return `content` as a list of typed blocks rather than a
string. Verified live against scaleway/glm-5.2:

    [{'type': 'thinking', 'thinking': '...'}, {'type': 'text', 'text': 'Paris'}]
"""

import re
from typing import Any

_TEXT_KEYS = ("text", "content")
_DROPPED_TYPES = frozenset({"thinking", "reasoning", "redacted_thinking"})

_JSON_FENCE_RE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?```$", re.DOTALL)


def strip_json_fence(text: str) -> str:
    """Strip a wrapping ```json ... ``` (or bare ``` ... ```) code fence some
    models add around JSON output despite being told to return JSON only --
    observed live with mistral-large-2512, which reliably fences every
    "Return ONLY JSON" response. Silently corrupts every caller that does
    json.loads(text) directly: the leading backticks make it invalid JSON,
    and a caller catching that under a broad except (as every "return ONLY
    JSON" prompt in this codebase does, to fail soft rather than 500) never
    sees an error -- it just always gets the empty/default fallback.
    Returns the text unchanged if there's no fence, so it's safe to call
    unconditionally before json.loads().
    """
    match = _JSON_FENCE_RE.match(text.strip())
    return match.group(1).strip() if match else text


def as_text(content: Any) -> str:
    """Return the human-readable text of a message content value."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return str(content)

    parts: list[str] = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
            continue
        if not isinstance(block, dict):
            continue
        if block.get("type") in _DROPPED_TYPES:
            continue
        for key in _TEXT_KEYS:
            value = block.get(key)
            if isinstance(value, str):
                parts.append(value)
                break
    return "".join(parts)
