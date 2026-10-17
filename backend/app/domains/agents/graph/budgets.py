"""Per-agent-type loop budgets for the standard ReAct loop.

A single turn is bounded twice: how many agent LLM calls it may take
(steps) and how many execute_code calls it may run. Those bounds used to be
constants buried in the graph, which worked when every agent did a handful
of calls. The data analyst's job is inherently many code calls (profile,
audit, analyze, chart, verify), so budgets are declared here per agent type
and tightened by mode, keeping type-specific limits out of graph.py.

Dedicated pipelines (deep_research, legal) bound themselves and never
consult this table.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class LoopBudget:
    """Turn-level work allowance.

    steps: agent LLM calls before the turn is cut (compared as
        ``step_count > steps``, the existing semantic).
    execute_calls: execute_code calls allowed across the whole turn.
    """

    steps: int
    execute_calls: int


QUICK_BUDGET = LoopBudget(steps=5, execute_calls=6)
MID_BUDGET = LoopBudget(steps=8, execute_calls=10)
DEEP_BUDGET = LoopBudget(steps=12, execute_calls=12)
DATA_ANALYSIS_DEEP_BUDGET = LoopBudget(steps=20, execute_calls=20)


def loop_budget(agent_type: str | None, effective_mode: str | None) -> LoopBudget:
    """Return the turn's loop budget for this agent type under this mode.

    ``effective_mode`` is resolved before the agent node runs, so "auto"
    callers already carry the concrete mode here.
    """
    if agent_type == "coding":
        # Coding tasks have their own allowance; mode controls model effort,
        # not whether a repository task can finish after a handful of calls.
        from app.core.config import settings
        return LoopBudget(steps=settings.coding_max_rounds, execute_calls=0)
    if effective_mode == "quick":
        return QUICK_BUDGET
    if effective_mode == "deep":
        if agent_type == "data_analysis":
            return DATA_ANALYSIS_DEEP_BUDGET
        return DEEP_BUDGET
    return MID_BUDGET


def graph_recursion_limit(effective_mode: str | None) -> int:
    """Allow budgeted agent/tool rounds plus routing, memory and finalization.

    LangGraph counts graph supersteps, not model calls. Use the largest
    routable agent budget, since a general entry can select a data analyst.
    The additional 20 steps cover three supervisor returns, memory wrappers,
    reflection, a memory revision and a controlled terminal node.
    """
    steps = max(loop_budget(kind, effective_mode).steps for kind in ("standard", "data_analysis", "coding"))
    return 2 * (steps + 1) + 20
