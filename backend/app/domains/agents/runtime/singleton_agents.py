"""Agent types capped at one live instance per tenant.

These agent_types each get their own dedicated runtime pipeline (or, for
data_analysis, special schema-injection behavior in the standard pipeline
see graph.py) rather than being one of many interchangeable ReAct agents.
Deploying a second one was previously possible with an arbitrary slug (the
frontend only ever *suggested* "<template_id>-1", it never enforced
uniqueness against agent_type), which is exactly what let a tenant end up
with a deep-research agent whose slug ("deep_research-1") didn't match what
the deep-research pipeline hardcoded when recording token usage
("deep_research"), silently breaking per-agent usage aggregation.

Each singleton agent_type maps to a fixed slug so there is never a second
instance and never a slug to get wrong.
"""

SINGLETON_AGENT_SLUGS: dict[str, str] = {
    "deep_research": "deep_research",
    "legal": "legal_contract",
    "data_analysis": "data_analyst",
}
