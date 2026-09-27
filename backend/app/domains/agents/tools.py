"""Tools available to agents."""

import json
import logging
import re
from typing import Annotated

from langchain_core.tools import InjectedToolArg, tool

from app.domains.knowledge.rag import RetrievedChunk, get_rag_service

logger = logging.getLogger(__name__)

_UNTRUSTED_CONTENT_TEMPLATE = '<retrieved_content source="{source}">\n{content}\n</retrieved_content>'

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all|any|the)?\s*(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(all|any|the)?\s*(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"\bsystem\s+prompt\b", re.IGNORECASE),
    re.compile(r"\bnew\s+instructions?\s*:", re.IGNORECASE),
    re.compile(r"\byou\s+are\s+now\s+(a|an)\b", re.IGNORECASE),
    re.compile(r"forget\s+(everything|all)\s+(you\s+(were|have\s+been)\s+told|previous)", re.IGNORECASE),
]

def _wrap_untrusted(content: str, source: str) -> str:
    """Delimit tool-retrieved content so the model can tell it apart from its
    own instructions. This is the structural half of the guard -- see also
    the system-prompt framing added in graph.py's make_agent_node, and
    detect_prompt_injection() below for the detection half. Only ever wraps
    real retrieved content, never our own status strings ("no results
    found", error messages) -- those aren't untrusted external data."""
    return _UNTRUSTED_CONTENT_TEMPLATE.format(source=source, content=content)


def detect_prompt_injection(text: str) -> str | None:
    """Heuristic scan for prompt-injection attempts inside untrusted tool
    output (web search results, retrieved documents).

    Detection only, not prevention: a match gets flagged (a Langfuse score,
    see graph.py's make_tools_node) for a human to review, never stripped or
    blocked -- a false positive here must never silently break a legitimate
    answer. Returns an opaque pattern label, or None -- never the matched
    text, which is verbatim tool-retrieved content that would leak into logs
    and unmasked Langfuse score comments.
    """
    for i, pattern in enumerate(_INJECTION_PATTERNS):
        if pattern.search(text):
            return f"injection_pattern_{i}"
    return None


async def _retrieve_and_format(
    query: str,
    source_ids: list[str],
    top_k: int = 5,
) -> tuple[str, list[dict]]:
    """Retrieve chunks and return both formatted text and structured sources.

    Args:
        query: The search query
        source_ids: Server-resolved knowledge-source IDs to filter by. An
            empty list is deny-by-default and never reaches Qdrant.
        top_k: Number of chunks to retrieve

    Returns:
        Tuple of (formatted_text, source_metadata_list)
    """
    if not source_ids:
        return "No knowledge sources are configured for this agent.", []

    rag = get_rag_service()
    chunks: list[RetrievedChunk] = await rag.retrieve(query, source_ids=source_ids, top_k=top_k)

    if not chunks:
        return "No relevant documents found in the knowledge base.", []

    lines = []
    sources = []
    citation_numbers: dict[str, int] = {}
    for c in chunks:
        source_key = c.source_id or c.source_title
        citation_number = citation_numbers.setdefault(source_key, len(citation_numbers) + 1)
        lines.append(
            f"[{citation_number}] {c.source_title}\nScore: {c.score:.3f}\n{c.text}"
        )
        if citation_number == len(sources) + 1:
            sources.append({
                "rank": citation_number,
                "title": c.source_title,
                "id": c.source_id,
                "url": c.source_url,
                "download_url": f"/api/knowledge/documents/{c.source_id}/download",
            })
    formatted = "\n\n---\n\n".join(lines)
    return _wrap_untrusted(formatted, "knowledge_base"), sources


@tool
async def retrieve(
    query: Annotated[str, "The search query"],
) -> str:
    """
    Search the company knowledge base for relevant documents.
    
    Use this when the user asks about company policies, procedures, HR topics,
    IT runbooks, or any internal document. Returns top relevant passages with
    source titles and citation numbers.
    
    Args:
        query: The search query

    Returns:
        Top relevant passages with source titles and citation numbers
    """
    # The model-facing schema intentionally has no ``sources`` argument. The
    # graph executor calls _retrieve_and_format with its server-side policy;
    # this fallback is deny-by-default if the tool is ever invoked directly.
    text, srcs = await _retrieve_and_format(query, source_ids=[])
    return json.dumps({"text": text, "sources": srcs})


@tool
async def web_search(
    query: Annotated[str, "The web search query"],
    max_results: Annotated[int, InjectedToolArg] = 5,
) -> str:
    """
    Search the public web for real-time information.

    Use this for current events, external facts, market data, or anything not
    covered by the internal knowledge base. Returns a summary of top results.

    Args:
        query: The web search query

    Returns:
        Summary of top web search results
    """
    from app.core.config import settings

    if not settings.linkup_api_key:
        return json.dumps({"text": "Web search is not configured (missing LINKUP_API_KEY).", "sources": [], "billable": False})

    max_results = max(1, min(max_results or 5, 20))

    try:
        from linkup import LinkupClient

        client = LinkupClient(api_key=settings.linkup_api_key)
        response = await client.async_search(
            query=query,
            depth="standard",
            output_type="searchResults",
            max_results=max_results,
        )

        results = response.results
        if not results:
            return json.dumps({"text": "No results found on the web.", "sources": [], "billable": True})

        lines = []
        sources = []
        for i, r in enumerate(results, start=1):
            title = r.name or "Untitled"
            url = r.url
            content = getattr(r, "content", "") or ""
            lines.append(f"[{i}] {title}\n{url}\n{content[:600]}")
            sources.append({"rank": i, "title": title, "url": url, "id": url})
        formatted = "\n\n---\n\n".join(lines)
        return json.dumps({"text": _wrap_untrusted(formatted, "web_search"), "sources": sources, "billable": True})
    except Exception as exc:
        logger.exception("Linkup search failed")
        return json.dumps({"text": f"Web search error: {exc}", "sources": [], "billable": False})


@tool
async def read_skill(
    skill_name: Annotated[str, "The name of the skill to read"],
) -> str:
    """
    Read a skill's full instructions. Call this when a user's request matches
    a skill you know about, to get the step-by-step procedure you should follow.
    Returns the complete skill content as markdown.
    """
    return f"Skill '{skill_name}' not found. Available skills are listed in your system prompt."
