"""Deterministic artifact checks, not a claim-level semantic verifier."""
import re

from app.domains.agents.citations import unmatched_citation_ranks

_CHART = re.compile(r"!?\[([^\]]*)\]\(chart:([^)\s]+)\)")
_NUMBERS = {word: i for i, word in enumerate(('zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten'))}
_COUNT = re.compile(
    r"\b(?:create|generate|make|produce|add|show|include|provide|draw)\s+(?:me\s+)?"
    r"(?:(?:exactly|at\s+least)\s+)?(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)\s+"
    r"(?:separate\s+)?(?:charts?|graphs?|plots?|figures?)\b", re.IGNORECASE,
)


def prose(text):
    # Code examples and literal Markdown syntax are not rendered citations.
    text = re.sub(r"```[\s\S]*?(?:```|$)|~~~[\s\S]*?(?:~~~|$)", "", text)
    return re.sub(r"`[^`\n]*`", "", text)


def requested_chart_count(request):
    counts = []
    for match in _COUNT.finditer(request or ""):
        prefix = request[max(0, match.start()-24):match.start()].casefold()
        if re.search(r"\b(?:not|don't|never|without)\s+(?:\w+\s+){0,2}$", prefix):
            continue
        value = match[1].casefold()
        counts.append(int(value) if value.isdigit() else _NUMBERS[value])
    # Ambiguous multiple count instructions need the model's interpretation;
    # do not turn a regex guess into a hard deliverable requirement.
    return counts[0] if len(counts) == 1 else None


def validate_references(text, state):
    visible = prose(text)
    charts = state.get('pending_charts') or {}
    unknown = sorted({id for _, id in _CHART.findall(visible) if id not in charts})
    citations = unmatched_citation_ranks(visible, state.get('sources') or [])
    issues = []
    if unknown:
        issues.append('Unknown chart IDs: ' + ', '.join(unknown))
    if citations:
        issues.append('Unregistered citation ranks: ' + ', '.join(map(str, citations)))
    return issues


def chart_delivery_issues(request, text, charts, *, visuals_requested):
    if not visuals_requested:
        return []
    minimum = requested_chart_count(request) or 1
    if len(charts or {}) < minimum:
        return [f'Requested at least {minimum} chart(s); only {len(charts or {})} artifact(s) exist.']
    # The chat finalizer appends generated artifacts omitted from Markdown.
    # Missing placement alone must not trigger another expensive analysis.
    return []


def mark_unverified_references(text, charts):
    # Preserve fenced/inline code literally. Only actual unknown chart links
    # are replaced; the caveat does not pretend their surrounding claims passed.
    pieces = re.split(r"(```[\s\S]*?(?:```|$)|~~~[\s\S]*?(?:~~~|$)|`[^`\n]*`)", text)
    for i in range(0, len(pieces), 2):
        pieces[i] = _CHART.sub(lambda m: m[0] if m[2] in charts else f'{m[1]} (chart unavailable)', pieces[i])
    return ''.join(pieces).rstrip() + (
        '\n\n**Partial answer:** Some source or chart references could not be validated. '
        'The affected claims and deliverables remain unverified.'
    )
