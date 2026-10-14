"""Policies for the separate review of a reply against remembered context."""

from typing import Literal

MemoryVerificationPolicy = Literal["always", "skip_quick", "deep_only"]


def should_verify_memory(policy: str, mode: str | None) -> bool:
    if policy == "skip_quick" and mode == "quick":
        return False
    if policy == "deep_only" and mode in ("quick", "mid"):
        return False
    # Missing modes and unrecognized legacy settings retain verification.
    return True
