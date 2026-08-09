import asyncio
from collections.abc import AsyncIterator
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_litellm import ChatLiteLLM

from app.domains.agents.catalogue import CATALOGUE, FRONTIER, get_entry
from app.core.config import settings

def _register_scaleway_tool_support() -> None:
    """Tell LiteLLM that Scaleway models accept `tools`."""
    import litellm

    overrides = {
        entry.litellm_model: {
            "litellm_provider": "scaleway",
            "mode": "chat",
            "supports_function_calling": True,
            "max_input_tokens": entry.context_window,
        }
        for entry in CATALOGUE
        if entry.litellm_model.startswith("scaleway/")
    }
    if overrides:
        litellm.register_model(overrides)


_register_scaleway_tool_support()



_api_semaphore = asyncio.Semaphore(settings.llm_api_concurrency)


class _ConcurrencyLimitedChatModel:
    """Wraps a chat model and gates concurrent calls via a semaphore."""

    def __init__(
        self,
        model: BaseChatModel,
        semaphore: asyncio.Semaphore,
        model_id: str | None = None,
    ) -> None:
        self._model = model
        self._semaphore = semaphore
        self._model_id = model_id or getattr(model, "model", "")

    def __getattr__(self, name: str) -> Any:
        return getattr(self._model, name)

    def get_num_tokens(self, text: str) -> int:
        """Count tokens for `text` using the provider's own tokenizer."""
        import litellm

        try:
            return litellm.token_counter(model=self._model_id, text=text)
        except Exception:
            return len(text) // 4

    async def ainvoke(self, messages: Any, **kwargs: Any) -> Any:
        async with self._semaphore:
            return await self._model.ainvoke(messages, **kwargs)

    async def astream(self, messages: Any, **kwargs: Any) -> AsyncIterator[Any]:
        async with self._semaphore:
            async for chunk in self._model.astream(messages, **kwargs):
                yield chunk

    def bind_tools(self, tools: Any, **kwargs: Any) -> "_ConcurrencyLimitedChatModel":
        return _ConcurrencyLimitedChatModel(
            self._model.bind_tools(tools, **kwargs),
            self._semaphore,
            self._model_id,
        )


def get_chat_model(
    model: str, temperature: float = 0.3, reasoning_effort: str | None = None
) -> BaseChatModel:
    """
    Get a chat model instance, routed by LiteLLM.

    Args:
        model: A catalogue model id
        temperature: The temperature for the model
        reasoning_effort: "low" | "medium" | "high" to make the model reason
            harder before answering. Only takes effect for catalogue entries
            with `supports_reasoning_effort=True` -- litellm bridges those to
            OpenAI's /v1/responses endpoint transparently (see catalogue.py).
            Ignored for every other model, silently, so callers that don't
            care about reasoning depth (internal/infra calls, other
            providers) don't need to know which models support this.

    Returns:
        A concurrency-limited ChatLiteLLM instance

    Raises:
        ValueError: If the model is not in the catalogue
    """
    entry = get_entry(model)
    if entry is None:
        raise ValueError(
            f"Model '{model}' is not in the catalogue. Add it to "
            f"app/agents/catalogue.py with an explicit provider and jurisdiction."
        )

    model_kwargs: dict[str, Any] = {}
    if entry.litellm_model.startswith("openai/"):
        if reasoning_effort and entry.supports_reasoning_effort:
            model_kwargs["reasoning_effort"] = reasoning_effort
        else:
            # OpenAI's classic /v1/chat/completions endpoint rejects function
            # tools combined with reasoning on some models in this family.
            # "none" keeps this model on that classic endpoint. For entries
            # with supports_reasoning_effort=True, passing an actual effort
            # level above routes through litellm's /v1/responses bridge
            # instead (verified live -- see catalogue.py).
            model_kwargs["reasoning_effort"] = "none"

    raw = ChatLiteLLM(
        model=entry.litellm_model,
        temperature=temperature,
        api_key=getattr(settings, entry.api_key_setting, "") or None,
        request_timeout=settings.llm_timeout,
        max_retries=settings.llm_max_retries,
        model_kwargs=model_kwargs,
    )
    return _ConcurrencyLimitedChatModel(raw, _api_semaphore, entry.litellm_model)


async def resolve_internal_model() -> str:
    """Which model powers the internal/infra LLM calls (RAG query expansion,
    agent-routing, orchestrator delegation, memory-conflict checks, deep-mode
    reflection) for the tenant of the current request.

    Platform-staff-configurable (see PlatformLLMSettings) so these calls can
    be redirected away from a rate-limited provider without a code deploy.
    Always safe for a eu_sovereign tenant: the eu_sovereign model is the
    stricter jurisdiction, so it is the fallback in every case where using
    the frontier model isn't explicitly known to be permitted. Only a tenant
    whose own sovereignty_profile is FRONTIER ever gets the frontier model,
    and only once a platform admin has actually configured one.
    """
    from app.core.tenant_context import get_current_tenant
    from app.core.tenant_settings_cache import get_platform_llm_runtime, get_tenant_runtime
    from app.db.session import async_session_factory

    tenant_id = get_current_tenant()
    async with async_session_factory() as session:
        platform_runtime = await get_platform_llm_runtime(session)
        if tenant_id is not None and platform_runtime.internal_model_frontier:
            tenant_runtime = await get_tenant_runtime(session, tenant_id)
            if tenant_runtime.sovereignty_profile == FRONTIER:
                return platform_runtime.internal_model_frontier
        return platform_runtime.internal_model_eu_sovereign
