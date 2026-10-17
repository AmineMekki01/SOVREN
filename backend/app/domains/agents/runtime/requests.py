"""Shared request guard for specialist stages, including structured schemas."""

from dataclasses import replace
from inspect import iscoroutinefunction

from app.core.errors import AppError, ErrorCode
from app.domains.agents.graph.context import (
    HistoryBudgetError,
    RequestBudget,
    resolve_runtime_context_window,
)
from app.domains.agents.runtime.llm import output_token_kwargs


class _Counter:
    def __init__(self, model):
        self.model = model

    def get_num_tokens(self, text):
        counter = getattr(self.model, "get_num_tokens", None)
        count = counter(text) if callable(counter) and not iscoroutinefunction(counter) else None
        return count if isinstance(count, int) and count >= 0 else len(text.encode("utf-8"))


async def stage_request_options(model_id, model, messages, *, stage, tools=(), output_limit=None):
    mode = (
        "quick"
        if stage in {"clarification", "routing"}
        else "mid"
        if stage in {"brief", "compression", "supervisor"}
        else "deep"
    )
    window = await resolve_runtime_context_window(model_id)
    practical_windows = {
        "conversation_title": 8192, "query_expansion": 8192, "memory_merge_check": 8192, "memory_recall_detect": 8192,
        "reflection": 32768, "memory_consistency_check": 32768, "memory_extraction": 32768,
    }
    window = min(window, practical_windows.get(stage, window))
    budget = RequestBudget.for_model(
        model_id, window, mode, "legal" if stage == "legal_review" else "standard"
    )
    if output_limit is not None:
        if type(output_limit) is not int or output_limit <= 0:
            raise ValueError("Stage output limit must be a positive integer.")
        budget = replace(budget, output=min(budget.output, output_limit))
    try:
        budget.check(messages, list(tools), _Counter(model))
    except HistoryBudgetError as exc:
        raise AppError(
            ErrorCode.INVALID_REQUEST,
            detail=f"The {stage.replace('_', ' ')} request exceeds this model's context capacity. "
            "Required evidence was not discarded. Reduce the scope or split the documents and retry.",
            status_code=422,
        ) from exc
    return output_token_kwargs(model_id, budget.output)


def require_complete_response(response):
    metadata = getattr(response, "response_metadata", {}) or {}
    if metadata.get("finish_reason") in {"length", "max_tokens"}:
        raise AppError(
            ErrorCode.RUN_LIMIT_REACHED,
            detail="The model reached its output limit before completing this stage. Split the task into smaller sections and retry.",
            retryable=False,
        )
