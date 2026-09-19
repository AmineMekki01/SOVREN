"""Server-side policy for an agent's knowledge-source access.

The model is deliberately not an input to this decision.  Today policy is
the agent's configured sources; the ``actor`` argument is retained so user
and group ACLs can later be intersected here without changing tool callers.
"""

from collections.abc import Mapping
from typing import Any


def resolve_allowed_source_ids(actor: Any | None, agent: Mapping[str, Any] | Any) -> list[str]:
    """Return the effective, configured knowledge-source IDs for an agent.

    A missing, malformed, or empty setting is always deny-by-default.  Runtime
    configuration resolves legacy source slugs to tenant-scoped UUIDs before
    this seam is called; this function intentionally preserves only those
    already-resolved configured values.
    """
    # Reserved for the future ACL intersection (actor groups, source grants).
    # Keeping it in this API prevents a later authorization change from having
    # to touch every retrieval execution path.
    del actor

    raw_sources = (
        agent.get("connected_sources")
        if isinstance(agent, Mapping)
        else getattr(agent, "connected_sources", None)
    )
    if not isinstance(raw_sources, (list, tuple, set)):
        return []

    allowed: list[str] = []
    seen: set[str] = set()
    for source_id in raw_sources:
        if not isinstance(source_id, str):
            continue
        source_id = source_id.strip()
        if source_id and source_id not in seen:
            allowed.append(source_id)
            seen.add(source_id)
    return allowed
