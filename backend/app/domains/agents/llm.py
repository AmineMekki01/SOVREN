import asyncio
from collections.abc import AsyncIterator
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_litellm import ChatLiteLLM

from app.domains.agents.catalogue import CATALOGUE, get_entry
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


def get_chat_model(model: str, temperature: float = 0.3) -> BaseChatModel:
    """
    Get a chat model instance, routed by LiteLLM.

    Args:
        model: A catalogue model id
        temperature: The temperature for the model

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

    raw = ChatLiteLLM(
        model=entry.litellm_model,
        temperature=temperature,
        api_key=getattr(settings, entry.api_key_setting, "") or None,
        request_timeout=settings.llm_timeout,
        max_retries=settings.llm_max_retries,
    )
    return _ConcurrencyLimitedChatModel(raw, _api_semaphore, entry.litellm_model)
