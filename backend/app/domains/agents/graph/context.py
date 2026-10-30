"""Adaptive token budget management.
"""

from dataclasses import dataclass
import json
from typing import Literal

from langchain_core.messages import BaseMessage
from langchain_core.utils.function_calling import convert_to_openai_tool
from langchain_litellm.chat_models.litellm import _convert_message_to_dict

from app.domains.agents.runtime.catalogue import MODEL_CONTEXT_WINDOWS, get_entry

__all__ = ["MODEL_CONTEXT_WINDOWS", "resolve_context_window"]


def resolve_context_window(model_name: str) -> int:
    """
    Look up a model's context window by exact id.

    An unknown model raises: guessing a window is how truncation bugs reach
    production, and every model we can run is in the catalogue.

    Args:
        model_name: The name of the model to look up.

    Returns:
        The context window size for the model.

    Raises:
        ValueError: If the model is not in the catalogue.
    """
    if model_name.startswith("local:"):
        return 32_768
    entry = get_entry(model_name)
    if entry is not None:
        return entry.context_window
    raise ValueError(f"Unknown model '{model_name}' — no context window configured")


async def resolve_runtime_context_window(model_name: str) -> int:
    """Resolve the tenant-configured window for a customer-hosted model."""
    if not model_name.startswith("local:"):
        return resolve_context_window(model_name)

    import uuid

    from sqlalchemy import select

    from app.core.tenant_context import get_current_tenant
    from app.db.session import tenant_scoped_session
    from app.models import LLMConnection, LLMConnectionModel

    tenant_id = get_current_tenant()
    try:
        model_id = uuid.UUID(model_name.removeprefix("local:"))
    except ValueError as exc:
        raise ValueError(f"Unknown model '{model_name}' — invalid customer model id") from exc
    if tenant_id is None:
        raise ValueError("Customer-hosted models require an active tenant context")
    async with tenant_scoped_session() as session:
        result = await session.execute(
            select(LLMConnectionModel.context_window)
            .join(LLMConnection, LLMConnection.id == LLMConnectionModel.connection_id)
            .where(
                LLMConnectionModel.id == model_id,
                LLMConnectionModel.tenant_id == tenant_id,
                LLMConnectionModel.enabled.is_(True),
                LLMConnection.enabled.is_(True),
            )
        )
        context_window = result.scalar_one_or_none()
    if context_window is None:
        raise ValueError("The selected customer-hosted model is disabled or unavailable")
    return context_window


@dataclass(frozen=True)
class BudgetProfile:
    """
    A reusable allocation strategy.
    
    This class defines how to allocate the context window for different parts of the agent.
    """

    max_retrieval_ratio: float = 0.25
    response_reserve_ratio: float = 0.15
    max_system_ratio: float = 0.05
    max_history_ratio: float = 0.55
    min_history_tokens: int = 800
    retrieval_enabled: bool = True
    subgraph_depth: Literal["single", "multi"] = "single"

    def effective_limits(self, context_window: int) -> dict[str, int]:
        """
        Convert ratios to absolute token ceilings for a given model.
        
        Args:
            context_window: The total context window size for the model.
            
        Returns:
            A dictionary containing the effective limits for each component.
        """
        return {
            "retrieval": int(context_window * self.max_retrieval_ratio),
            "response": int(context_window * self.response_reserve_ratio),
            "system": int(context_window * self.max_system_ratio),
            "history": int(context_window * self.max_history_ratio),
            "window": context_window,
        }

    def history_budget_after(
        self,
        context_window: int,
        system_tokens: int,
        retrieval_tokens: int,
    ) -> int:
        """
        Compute how many tokens are left for history after we know
        the real sizes of system prompt and retrieved context.
        
        Args:
            context_window: The total context window size for the model.
            system_tokens: The number of tokens in the system prompt.
            retrieval_tokens: The number of tokens in the retrieved context.
            
        Returns:
            The number of tokens available for history.
        """
        limits = self.effective_limits(context_window)
        remaining = (
            context_window
            - system_tokens
            - retrieval_tokens
            - limits["response"]
        )
        if remaining <= 0:
            return 0
        floor = min(self.min_history_tokens, remaining)
        return max(min(remaining, limits["history"]), floor)


# presets for the UI modes
PROFILE_AUTO = BudgetProfile()
PROFILE_QUICK = BudgetProfile(
    max_retrieval_ratio=0.10,
    response_reserve_ratio=0.10,
    max_history_ratio=0.30,
    min_history_tokens=400,
    retrieval_enabled=True,
    subgraph_depth="single",
)
PROFILE_MID = BudgetProfile(
    max_retrieval_ratio=0.20,
    response_reserve_ratio=0.15,
    max_history_ratio=0.50,
    min_history_tokens=600,
    retrieval_enabled=True,
    subgraph_depth="single",
)
PROFILE_DEEP = BudgetProfile(
    max_retrieval_ratio=0.30,
    response_reserve_ratio=0.20,
    max_history_ratio=0.40,
    min_history_tokens=1_200,
    retrieval_enabled=True,
    subgraph_depth="multi",
)

MODE_PROFILES: dict[str, BudgetProfile] = {
    "auto": PROFILE_AUTO,
    "quick": PROFILE_QUICK,
    "mid": PROFILE_MID,
    "deep": PROFILE_DEEP,
}


_DEEP_SIGNALS: dict[str, float] = {
    "root cause": 3.0,
    "deep dive": 2.5,
    "trade-off": 2.0,
    "tradeoff": 2.0,
    "pros and cons": 2.0,
    "compare and contrast": 2.0,
    "architecture": 1.5,
    "design pattern": 1.5,
    "analyze": 1.5,
    "analysis": 1.5,
    "evaluate": 1.5,
    "assess": 1.5,
    "investigate": 1.5,
    "research": 1.5,
    "strategy": 1.5,
    "plan": 1.0,
    "recommend": 1.5,
    "suggest": 1.0,
    "best approach": 1.5,
    "optimal": 1.5,
    "alternative": 1.0,
    "impact": 1.0,
    "implications": 1.5,
    "complex": 1.0,
    "complicated": 1.0,
    "review": 1.0,
    "audit": 1.5,
    "debug": 1.5,
    "refactor": 1.5,
    "performance": 1.0,
    "optimization": 1.5,
    "why": 1.0,
    "cause": 1.0,
    "how does": 1.0,
    "how to": 0.5,
    "explain": 1.0,
    "elaborate": 1.5,
    "difference between": 1.5,
    "vs": 0.5,
    "versus": 0.5,
}

_QUICK_SIGNALS: dict[str, float] = {
    "quick": 1.5,
    "brief": 1.5,
    "short": 1.0,
    "fast": 1.0,
    "summary": 1.0,
    "tl;dr": 2.0,
    "what is": 1.0,
    "what's": 1.0,
    "who": 0.5,
    "when": 0.5,
    "where": 0.5,
    "which": 0.5,
    "hello": 2.0,
    "hi": 2.0,
    "hey": 2.0,
    "thanks": 1.0,
    "thank you": 1.0,
    "ok": 1.0,
    "yes": 1.0,
    "no": 1.0,
    "goodbye": 1.0,
    "bye": 1.0,
}

_INTERROGATIVE_DEEP = {"why", "how", "what if", "explain", "elaborate", "describe in detail"}
_INTERROGATIVE_QUICK = {"who", "when", "where", "what is", "what's", "which", "is there", "are there"}

_CONJUNCTIONS = (" and ", " but ", " or ", " however ", " therefore ", " because ", " although ", " whereas ", " while ", " moreover ", " furthermore ")
_CONDITIONALS = (" if ", " unless ", " assuming ", " provided that ", " given that ")


def auto_select_mode(query: str) -> str:
    """
    Advanced heuristic to select quick/mid/deep mode from a user query.

    Uses weighted lexical signals, question-type classification, syntactic
    complexity metrics, and code/technical markers. No LLM call - purely
    rule-based scoring with continuous thresholds.
    """
    q = query.lower().strip()
    words = q.split()
    word_count = len(words)

    deep_score = sum(w for kw, w in _DEEP_SIGNALS.items() if kw in q)
    quick_score = sum(w for kw, w in _QUICK_SIGNALS.items() if kw in q)

    question_deep = sum(1 for stem in _INTERROGATIVE_DEEP if q.startswith(stem) or f" {stem} " in q)
    question_quick = sum(1 for stem in _INTERROGATIVE_QUICK if q.startswith(stem) or f" {stem} " in q)

    conjunction_count = sum(q.count(c) for c in _CONJUNCTIONS)
    conditional_count = sum(q.count(c) for c in _CONDITIONALS)
    clause_markers = q.count(",") + q.count(";") + q.count(":")

    question_marks = q.count("?")
    sentence_count = q.count(".") + q.count("!") + q.count(";") + 1
    has_multi_part = question_marks >= 2 or sentence_count >= 3

    has_code = "`" in q or "```" in q
    tech_terms = {"implement", "debug", "refactor", "algorithm", "database", "api", "endpoint", "microservice", "container", "kubernetes", "docker"}
    tech_score = sum(1 for term in tech_terms if term in q)

    complexity = (
        deep_score * 2.0
        - quick_score * 1.5
        + question_deep * 1.5
        - question_quick * 0.5
        + conjunction_count * 0.8
        + conditional_count * 1.2
        + clause_markers * 0.3
        + (3.0 if has_multi_part else 0.0)
        + (2.5 if has_code else 0.0)
        + tech_score * 1.0
    )

    if word_count <= 6:
        complexity -= 2.5
    elif word_count <= 12:
        complexity -= 1.0
    elif word_count > 50:
        complexity += 3.0
    elif word_count > 30:
        complexity += 1.5

    if quick_score >= 2.5 and word_count < 20 and not has_multi_part:
        return "quick"
    if deep_score >= 4.0 or (has_code and word_count > 15) or (has_multi_part and word_count > 30):
        return "deep"

    if complexity <= 1.5:
        return "quick"
    if complexity <= 4.5:
        return "mid"
    return "deep"


def get_mode_profile(mode: str | None) -> BudgetProfile:
    return MODE_PROFILES.get(mode or "auto", PROFILE_AUTO)


def resolve_effective_mode(mode: str | None, user_message: str) -> str:
    """Resolve the requested mode to the single effective mode for the turn.

    Explicit modes pass through unchanged; "auto" (or an unknown value)
    resolves to quick/mid/deep exactly once, so reasoning effort, prompt
    suffix, budget profile, and reflection all key off the same value.
    """
    if mode in MODE_PROFILES and mode != "auto":
        return mode
    return auto_select_mode(user_message or "")


def clamp_retrieval_context(raw_context: str, retrieval_budget: int) -> str:
    """Clamp retrieved context to a character budget derived from token budget."""
    if not raw_context:
        return ""
    char_budget = retrieval_budget * 4
    if len(raw_context) <= char_budget:
        return raw_context

    lines = raw_context.split("\n\n---\n\n")
    kept: list[str] = []
    kept_chars = 0
    for line in lines:
        if kept_chars + len(line) > char_budget:
            break
        kept.append(line)
        kept_chars += len(line)
    return "\n\n---\n\n".join(kept) + "\n\n[Additional sources omitted]"


class HistoryBudgetError(ValueError):
    """The active request cannot be sent safely within its history budget."""


def _message_tokens(message: BaseMessage, llm) -> int:
    # Use the adapter's wire serializer, including tool arguments, legacy
    # calls and provider reasoning fields. Counting content alone misses these.
    payload = json.dumps(_convert_message_to_dict(message), ensure_ascii=False, default=str)
    return llm.get_num_tokens(payload) + 8


def request_tokens(messages: list[BaseMessage], tools: list, llm) -> int:
    """Conservative wire-format estimate using the effective model's tokenizer.

    Provider framing is not exactly reproducible offline. JSON scaffolding,
    per-message overhead and the separate safety allowance err toward room.
    Never fetch images or remote data while estimating a request.
    """
    schema = [convert_to_openai_tool(tool) for tool in tools]
    return sum(_message_tokens(message, llm) for message in messages) + (
        llm.get_num_tokens(json.dumps(schema, ensure_ascii=False, default=str)) + 16 if schema else 0
    ) + 3


@dataclass(frozen=True)
class RequestBudget:
    """One allowance shared by history selection and the final request guard."""

    window: int
    output: int
    safety: int

    @classmethod
    def for_model(cls, model: str, window: int, mode: str, agent_type: str):
        entry = get_entry(model)
        # Reasoning and visible answer tokens share the provider output limit.
        reasoning = bool(entry and (entry.supports_reasoning_effort or entry.emits_reasoning))
        target = {"quick": 4096, "mid": 8192, "deep": 16384}.get(mode, 8192)
        if agent_type in {"data_analysis", "legal"}:
            target *= 2
        if reasoning:
            target *= 2
        reserve = get_mode_profile(mode).effective_limits(window)["response"]
        output = max(1, min(target, reserve, entry.max_output_tokens if entry and entry.max_output_tokens else target))
        return cls(window, output, min(4096, max(256, window // 100)))

    def history_allowance(
        self, system: BaseMessage, tools: list, llm, profile: BudgetProfile, *,
        extra_messages: list[BaseMessage] | tuple[BaseMessage, ...] = (),
    ) -> tuple[int, int]:
        """Reserve every live message and tool schema before admitting history."""
        overhead = request_tokens([system, *extra_messages], tools, llm) + self.safety
        active = max(0, self.window - self.output - overhead)
        preferred = profile.history_budget_after(self.window, overhead, 0)
        return min(preferred, active), active

    def check(self, messages: list[BaseMessage], tools: list, llm) -> int:
        used = request_tokens(messages, tools, llm)
        if used + self.output + self.safety > self.window:
            raise HistoryBudgetError(
                "The complete request exceeds this model's context capacity. "
                "Shorten the request or read smaller file sections before retrying. "
                "Existing charts may be partial results."
            )
        return used


def _valid_tool_exchanges(messages: list[BaseMessage]) -> bool:
    pending: set[str] = set()
    for message in messages:
        kind = getattr(message, "type", None)
        if kind == "tool":
            call_id = getattr(message, "tool_call_id", None)
            if call_id not in pending:
                return False
            pending.remove(call_id)
        else:
            if pending:
                return False
            calls = getattr(message, "tool_calls", None) or []
            ids = [call.get("id") for call in calls]
            if any(not call_id for call_id in ids) or len(set(ids)) != len(ids):
                return False
            pending.update(ids)
    return not pending


def trim_history(
    history: list[BaseMessage],
    history_budget: int,
    llm,
    *,
    active_budget: int | None = None,
) -> list[BaseMessage]:
    """Keep a contiguous tail of complete turns, pinning the active request.

    Never separate a model tool call from its results or silently discard the
    current question. An active turn that cannot fit is a controlled failure;
    the caller must avoid a provider request and explain the limit.
    """
    if not history:
        return []
    starts = [i for i, message in enumerate(history) if message.type == "human"]
    if not starts:
        raise HistoryBudgetError("The current question is missing from the conversation context.")
    active = history[starts[-1]:]
    if not _valid_tool_exchanges(active):
        raise HistoryBudgetError("The current tool exchange is incomplete. Retry the request before continuing.")
    used = sum(_message_tokens(message, llm) for message in active)
    # The current task may use remaining capacity beyond the preferred
    # history allowance. Never sacrifice a valid active request just to hit
    # a cheap-history target; older turns still obey the smaller allowance.
    capacity = history_budget if active_budget is None else active_budget
    if used > capacity:
        raise HistoryBudgetError(
            "This request and its tool results exceed the available context budget. "
            "The answer could not be completed. Shorten the request or use smaller file sections; "
            "any existing charts are partial results."
        )
    kept_start = starts[-1]
    for index in range(len(starts) - 2, -1, -1):
        turn = history[starts[index]:starts[index + 1]]
        if not _valid_tool_exchanges(turn):
            break  # retain a contiguous suffix for summary prefix accounting
        tokens = sum(_message_tokens(message, llm) for message in turn)
        if used + tokens > history_budget:
            break
        used += tokens
        kept_start = starts[index]
    return history[kept_start:]
