"""Per-turn citation registry.

Citations are structured data: one registry maps each stable source identity
(document id, URL, attachment id) to a single rank for the whole response.
That way a second retrieval can't hand "[1]" to a different document, and
attachment sources keep their ranks when retrieved sources join after them.
"""

import re

_CITE_RE = re.compile(r"\[(\d+)\]")
_SENTINEL = "⟦cite:{rank}⟧"


def rank_for(registry: dict[str, int], source_key: str) -> tuple[int, bool]:
    """Return a source's stable rank, registering it if unseen.

    Returns (rank, is_new) -- callers append a source entry only when new,
    so repeated hits on the same source reuse the rank without duplicating
    the presentation list.
    """
    rank = registry.get(source_key)
    if rank is None:
        rank = max(registry.values(), default=0) + 1
        registry[source_key] = rank
        return rank, True
    return rank, False


def apply_citation_registry(
    text: str, sources: list[dict], registry: dict[str, int]
) -> str:
    """Renumber a tool's locally-numbered citations to stable ranks.

    Tools like web_search emit text with [1..n] markers ranked per call.
    Each source is registered by stable identity and its marker rewritten.
    The rewrite is two-pass (marker -> sentinel -> new rank) so a local rank
    equal to another source's canonical rank can't be rewritten twice.
    """
    mapping: dict[int, int] = {}
    for s in sources:
        key = s.get("id") or s.get("title")
        if not key:
            continue
        old = s.get("rank")
        rank, _ = rank_for(registry, key)
        s["rank"] = rank
        if isinstance(old, int) and old != rank:
            mapping[old] = rank
    if not mapping:
        return text
    for old, new in mapping.items():
        text = text.replace(f"[{old}]", _SENTINEL.format(rank=new))
    for new in mapping.values():
        text = text.replace(_SENTINEL.format(rank=new), f"[{new}]")
    return text


def unmatched_citation_ranks(text: str, sources: list[dict]) -> list[int]:
    """Citation markers in text that resolve to no registered source.

    Used to flag generation errors -- the model citing a number it invented
    or lost track of. The marker stays literal in output; only registered
    ranks are ever rendered as links.
    """
    valid = {s.get("rank") for s in sources}
    return sorted({int(n) for n in _CITE_RE.findall(text or "")} - valid)
