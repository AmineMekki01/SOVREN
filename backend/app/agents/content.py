"""Flatten LangChain message content to plain text.

Reasoning models return `content` as a list of typed blocks rather than a
string. Verified live against scaleway/glm-5.2:

    [{'type': 'thinking', 'thinking': '...'}, {'type': 'text', 'text': 'Paris'}]
"""

from typing import Any

_TEXT_KEYS = ("text", "content")
_DROPPED_TYPES = frozenset({"thinking", "reasoning", "redacted_thinking"})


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
