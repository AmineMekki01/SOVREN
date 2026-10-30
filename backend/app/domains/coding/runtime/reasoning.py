"""Provider-specific reasoning-level selection.

A reasoning level is not a workflow mode. The catalogue declares which levels a
model supports; adapters map the selected level to the provider's wire value.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

REASONING_LEVELS = ("low", "medium", "high", "xhigh", "max")


@dataclass(frozen=True)
class ReasoningCapabilities:
    supported: tuple[str, ...] = ()
    default: str | None = None
    provider_map: Mapping[str, str] = field(default_factory=dict)


def capabilities(
    *,
    supports_effort: bool,
    configured: tuple[str, ...] | list[str] | None = None,
    default: str | None = None,
    provider_map: Mapping[str, str] | None = None,
) -> ReasoningCapabilities:
    """Build a bounded capability set; unknown/duplicate levels are ignored."""
    if not supports_effort:
        return ReasoningCapabilities()
    levels = tuple(dict.fromkeys(
        level for level in (configured or REASONING_LEVELS) if level in REASONING_LEVELS
    ))
    return ReasoningCapabilities(
        supported=levels,
        default=default if default in levels else None,
        provider_map=dict(provider_map or {}),
    )


def select_level(requested: str | None, caps: ReasoningCapabilities) -> str | None:
    """Return an explicitly supported level, else the model default, else None."""
    if requested in caps.supported:
        return requested
    return caps.default


def provider_value(level: str | None, caps: ReasoningCapabilities) -> str | None:
    """Map a level to the wire value, never inventing unsupported `max`."""
    if level is None:
        return None
    if level in caps.provider_map:
        return caps.provider_map[level]
    return level if level in {"low", "medium", "high"} else None
