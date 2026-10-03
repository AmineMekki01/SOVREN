"""Detects agent configs that no longer comply with a tenant's current
sovereignty profile.

An agent's model is fixed at publish time; a tenant's profile can change
afterward without anyone touching that agent again. Live calls always
self-heal via resolve_agent_model (app/domains/agents/llm.py); this module
is for surfacing that drift to an admin, both as a one-time notification
when the profile changes (notify_sovereignty_drift) and as a persistent
per-agent badge computed on every read (agent_sovereignty_status), so the
admin looking at one specific agent later, not just at the moment of the
switch, can still see it's running on a fallback.
"""
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.agents.runtime.catalogue import get_entry, is_model_allowed
from app.domains.notifications.services.dispatch import notify_tenant_admins
from app.models import AgentSettings

_RESEARCH_MODEL_FIELDS = (
    "clarification_model", "research_model", "compression_model", "final_report_model",
)


def _agent_model_ids(agent: AgentSettings) -> list[str]:
    ids = [agent.llm_model] if agent.llm_model else []
    if agent.research_config:
        ids.extend(agent.research_config.get(f) for f in _RESEARCH_MODEL_FIELDS)
    if agent.legal_config and agent.legal_config.get("review_model"):
        ids.append(agent.legal_config["review_model"])
    return [i for i in ids if i]


async def find_noncompliant_agents(db: AsyncSession, profile: str, include_sovereign: bool) -> list[str]:
    """Slugs of published agents with at least one configured model id that
    isn't permitted under `profile`."""
    agents = (await db.scalars(select(AgentSettings).where(AgentSettings.is_published.is_(True)))).all()
    return [
        a.slug for a in agents
        if any(not is_model_allowed(m, profile, include_sovereign) for m in _agent_model_ids(a))
    ]


async def notify_sovereignty_drift(tenant_id: uuid.UUID, slugs: list[str]) -> None:
    """No-op if nothing drifted. Otherwise one aggregated admin notification
    rather than one per agent, since a profile change can affect several at
    once."""
    if not slugs:
        return
    body = (
        f"{len(slugs)} published agent(s) are running on a model outside your tenant's "
        f"current sovereignty profile: {', '.join(slugs)}. They're automatically falling "
        "back to a compliant model for now -- review and republish when ready."
    )
    await notify_tenant_admins(
        tenant_id, type="sovereignty_drift",
        title="Agent models no longer match your sovereignty profile",
        body=body,
    )


def agent_sovereignty_status(agent: AgentSettings, profile: str, include_sovereign: bool) -> str | None:
    """One agent's badge state against `profile`, or None if every
    configured model is compliant (no badge needed).

    "frontier_only": the agent's primary model belongs to Frontier but the
    tenant's current profile is EU-Sovereign -- an actual guarantee breach,
    silently running on a runtime fallback right now.

    "sovereign_only": the primary model belongs to EU-Sovereign but the
    tenant's current profile is Frontier, not a breach (EU-Sovereign
    satisfies an equal-or-stricter bar), just a missed upgrade.

    Only the primary llm_model drives the badge (not the research/legal
    sub-models find_noncompliant_agents also checks) -- those don't have
    their own UI surface to badge against yet.
    """
    model_id = agent.llm_model
    if not model_id or is_model_allowed(model_id, profile, include_sovereign):
        return None
    entry = get_entry(model_id)
    if entry is None:
        return None
    return "frontier_only" if entry.profile == "frontier_eu_resident" else "sovereign_only"
