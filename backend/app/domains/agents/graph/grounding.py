"""Shared grounding instructions and a runtime-owned output inventory.

This steers generation; it is not a semantic verifier. Evidence still needs
to be read through authorized tools and semantic quality measured separately.
"""

import json
import re

GROUNDING_RULES = """## Answer grounding
- Follow the latest explicit user correction and current project decisions within the agent's policies and permissions. An older answer, summary, user profile or remembered employer must not undo a later correction.
- Separate the requested entity from source applicability. A policy for one company does not establish another company's rules. If applicable evidence is missing, say what is unknown and retrieve or clarify when possible.
- Use applicable source passages and computed outputs for organization-specific policy and numeric business claims. Source titles, file names, memory excerpts and earlier assistant statements alone do not verify a claim. Cite only sources actually used. Markdown citations use [rank]; a structured source_id field uses the exact stable source/result ID, never the citation number. Follow the schema's exact enum values when it defines them.
- Do not guess currency, units, dates, approvals or calculation treatment from language, locale, examples, company names or typical practice. When absent, label them unknown; for a structured response use null for unsupported or irrelevant fields.
- Preserve the user's approved reporting basis. Procedural skills and suggested cleaning cannot authorize changing prices, deleting transactions, or treating a proposed correction scenario as the reported result. Reported and proposed corrected figures must be labelled separately. Surface conflicting instructions or uncertain treatment before presenting a definitive result.
- Reuse saved computations only after reading their exact values and calculation basis through the available tools. A saved-result manifest is an index, not evidence of its numbers or correctness.
- A chart exists only when the runtime or a successful tool result supplies its chart ID. Reuse that exact ID. If a requested chart is unavailable, create it with permitted tools or explain the missing deliverable; never claim it was generated.
"""

SKILL_BASIS_NOTE = (
    "Procedure guidance below does not approve a data treatment. Current explicit user/project "
    "decisions govern the reporting basis within agent policies and permissions. Keep reported "
    "figures separate from proposed cleaning/correction scenarios; do not infer currency or units "
    "from examples in this skill.\n\n"
)

_CHART_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")


def grounding_context(state, *, uploads_allowed=True):
    # Metadata only, assembled from runtime state, never model-generated IDs.
    charts = (
        sorted(
            id
            for id in (state.get("pending_charts") or {})
            if isinstance(id, str) and _CHART_ID.fullmatch(id)
        )
        if uploads_allowed
        else []
    )
    ranks = sorted(
        {
            source["rank"]
            for source in state.get("sources") or []
            if type(source.get("rank")) is int and source["rank"] > 0
        }
    )
    registered = [
        {"rank": source["rank"], "source_id": source["id"]}
        for source in state.get("sources") or []
        if type(source.get("rank")) is int
        and source["rank"] > 0
        and isinstance(source.get("id"), str)
        and len(source["id"]) <= 512
    ]
    inventory = {
        "renderable_chart_ids": charts,
        "registered_citation_ranks": ranks,
        "source_index": registered[:100],
        "source_index_complete": len(registered) == len(state.get("sources") or [])
        and len(registered) <= 100,
    }
    return (
        "\n\n"
        + GROUNDING_RULES
        + (
            "\nRuntime output inventory (an index, not source evidence):\n"
            + json.dumps(inventory, ensure_ascii=False)
        )
    )
