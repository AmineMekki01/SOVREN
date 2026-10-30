import asyncio
import logging
from collections.abc import AsyncIterator
from contextvars import ContextVar
from typing import Any
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from langchain_core.language_models import BaseChatModel
from langchain_litellm import ChatLiteLLM
from openai import AsyncOpenAI
from pydantic import PrivateAttr

from app.clients.model_discovery import PROVIDER_ENDPOINTS
from app.core.config import settings
from app.core.errors import AppError, ErrorCode
from app.core.public_https import PublicHTTPSAsyncTransport
from app.domains.agents.runtime.catalogue import FRONTIER, cheapest_model_id, get_entry, is_model_allowed
from app.domains.agents.runtime.prompt_cache import cache_request

logger = logging.getLogger(__name__)
_stream_native_usage = ContextVar("stream_native_usage", default=None)


class _ResponsesCompatibleChatLiteLLM(ChatLiteLLM):
    """Keep public commentary and tool calls in the same assistant turn.

    LiteLLM's Responses bridge emits output messages as choices, then appends
    one more choice containing function calls. These are parts of ONE response,
    not alternate candidates. BaseChatModel.ainvoke selects generation zero,
    silently dropping the later calls unless they are combined here.
    """

    async def acompletion_with_retry(self, run_manager=None, **kwargs):
        response = await super().acompletion_with_retry(run_manager=run_manager, **kwargs)
        if not kwargs.get("stream"):
            return response

        async def stream():
            async for chunk in response:
                usage = chunk.get("usage")
                if usage:
                    _stream_native_usage.set(usage.model_dump() if hasattr(usage, "model_dump") else usage)
                yield chunk
        return stream()

    async def _astream(self, *args, **kwargs):
        token = _stream_native_usage.set(None)
        try:
            async for chunk in super()._astream(*args, **kwargs):
                if chunk.message.usage_metadata and _stream_native_usage.get():
                    chunk.message.response_metadata["usage"] = _stream_native_usage.get()
                yield chunk
        finally:
            _stream_native_usage.reset(token)

    def _create_chat_result(self, response):
        result = super()._create_chat_result(response)
        usage = response.get("usage")
        if usage:
            raw = usage.model_dump() if hasattr(usage, "model_dump") else usage
            for generation in result.generations:
                generation.message.response_metadata["usage"] = raw
        generations = result.generations
        # Our catalogue OpenAI models use the Responses bridge with n=1.
        # Leave genuine multi-candidate and non-OpenAI results untouched.
        if (not str(self.model).startswith("openai/") or self.model_kwargs.get("n", 1) != 1
                or len(generations) < 2):
            return result
        from langchain_core.messages import AIMessage
        from langchain_core.outputs import ChatGeneration
        if not all(isinstance(gen.message, AIMessage) for gen in generations):
            return result
        tool_generations = [gen for gen in generations if gen.message.tool_calls or gen.message.invalid_tool_calls]
        if len(tool_generations) != 1 or tool_generations[0] is not generations[-1]:
            return result
        if any(gen.message.tool_calls or gen.message.invalid_tool_calls
               or (gen.generation_info or {}).get("finish_reason") != "stop" for gen in generations[:-1]):
            return result
        parts = []
        additional = {}
        reasoning_items = []
        for gen in generations:
            content = gen.message.content
            if isinstance(content, str):
                if content:
                    parts.append(content)
            else:
                parts.extend(content)
            additional.update(gen.message.additional_kwargs)
            reasoning_items.extend(gen.message.additional_kwargs.get("reasoning_items") or [])
        if reasoning_items:
            additional["reasoning_items"] = reasoning_items
        tool_message = tool_generations[0].message
        # Usage belongs to the response once; never sum identical usage from
        # the bridge's synthetic choices. Reasoning remains metadata.
        merged = tool_message.model_copy(update={
            "content": "\n\n".join(parts) if all(isinstance(part, str) for part in parts) else parts,
            "additional_kwargs": additional,
        })
        logger.info("Combined Responses commentary and tool calls: parts=%d calls=%d", len(generations), len(merged.tool_calls))
        return result.model_copy(update={"generations": [ChatGeneration(
            message=merged, generation_info={**(tool_generations[0].generation_info or {}), "finish_reason": "tool_calls"},
        )]})


class _CustomerChatLiteLLM(ChatLiteLLM):
    """Keep the secured client out of serializable model parameters and traces."""

    _secure_client: AsyncOpenAI = PrivateAttr()

    def __init__(self, *, secure_client: AsyncOpenAI, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._secure_client = secure_client

    async def acompletion_with_retry(self, run_manager: Any = None, **kwargs: Any) -> Any:
        return await super().acompletion_with_retry(
            run_manager=run_manager,
            client=self._secure_client,
            **kwargs,
        )


class _TenantLocalChatModel:
    """Lazy model proxy whose endpoint and credential are resolved under RLS."""

    def __init__(self, model_id: str, temperature: float, tools: Any = None, structured: tuple | None = None):
        self._model_id = model_id
        self._temperature = temperature
        self._tools = tools
        self._structured = structured

    def bind_tools(self, tools: Any, **kwargs: Any) -> "_TenantLocalChatModel":
        return _TenantLocalChatModel(self._model_id, self._temperature, (tools, kwargs), self._structured)

    def with_structured_output(self, schema: Any, **kwargs: Any) -> "_TenantLocalChatModel":
        return _TenantLocalChatModel(self._model_id, self._temperature, self._tools, (schema, kwargs))

    def get_num_tokens(self, text: str) -> int:
        # No tokenizer contract is available for arbitrary customer models.
        return len(text.encode("utf-8"))

    def _apply_bindings(self, model: Any) -> Any:
        if self._tools:
            tools, tool_options = self._tools
            model = model.bind_tools(tools, **tool_options)
        if self._structured:
            schema, schema_options = self._structured
            model = model.with_structured_output(schema, **schema_options)
        return model

    async def _build(self) -> tuple[Any, AsyncOpenAI]:
        from sqlalchemy import select

        from app.core.tenant_context import get_current_tenant
        from app.db.session import tenant_scoped_session
        from app.domains.connectors.services.credentials import decrypt_credentials
        from app.domains.settings.routers.llm_connections import parse_local_model_key, validate_endpoint
        from app.models import LLMConnection, LLMConnectionModel

        model_uuid = parse_local_model_key(self._model_id)
        tenant_id = get_current_tenant()
        if tenant_id is None:
            raise AppError(ErrorCode.TENANT_CONTEXT_MISSING)
        if model_uuid is None:
            raise AppError(ErrorCode.AGENT_UNAVAILABLE)
        async with tenant_scoped_session() as session:
            result = await session.execute(
                select(LLMConnectionModel, LLMConnection)
                .join(LLMConnection, LLMConnection.id == LLMConnectionModel.connection_id)
                .where(LLMConnectionModel.id == model_uuid,
                       LLMConnectionModel.tenant_id == tenant_id,
                       LLMConnectionModel.enabled.is_(True),
                       LLMConnection.enabled.is_(True))
            )
            row = result.first()
            if row is None:
                raise AppError(ErrorCode.AGENT_UNAVAILABLE)
            model_row, connection = row
            encrypted_key = connection.api_key_encrypted
            base_url = connection.base_url
            external_model_id = model_row.external_model_id
            supports_tools = model_row.supports_tools
        if not encrypted_key:
            raise AppError(
                ErrorCode.PROVIDER_UNAVAILABLE,
                detail="The AI service is not configured correctly. Please contact an administrator.",
                retryable=False,
            )
        if self._tools and not supports_tools:
            raise AppError(
                ErrorCode.AGENT_UNAVAILABLE,
                detail="This agent requires a model that supports tools.",
                retryable=False,
            )
        try:
            base_url = await validate_endpoint(base_url)
        except HTTPException as exc:
            raise AppError(
                ErrorCode.PROVIDER_UNAVAILABLE,
                detail="The configured AI endpoint is unavailable. Please contact an administrator.",
                retryable=False,
            ) from exc
        api_key = decrypt_credentials(encrypted_key).get("api_key", "")
        if not api_key:
            raise AppError(
                ErrorCode.PROVIDER_UNAVAILABLE,
                detail="The AI service is not configured correctly. Please contact an administrator.",
                retryable=False,
            )
        hostname = urlsplit(base_url).hostname
        if hostname is None:
            raise AppError(
                ErrorCode.PROVIDER_UNAVAILABLE,
                detail="The configured AI endpoint is unavailable. Please contact an administrator.",
                retryable=False,
            )
        http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.llm_timeout, connect=min(settings.llm_timeout, 10)),
            follow_redirects=False,
            transport=PublicHTTPSAsyncTransport(hostname),
        )
        openai_client = AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            http_client=http_client,
            max_retries=0,
        )
        model = _CustomerChatLiteLLM(
            secure_client=openai_client,
            model=f"openai/{external_model_id}",
            api_base=base_url,
            api_key=api_key,
            temperature=self._temperature,
            request_timeout=settings.llm_timeout,
            max_retries=settings.llm_max_retries,
        )
        model = _ConcurrencyLimitedChatModel(model, _api_semaphore, self._model_id)
        return self._apply_bindings(model), openai_client

    async def ainvoke(self, messages: Any, **kwargs: Any) -> Any:
        model, client = await self._build()
        try:
            return await model.ainvoke(messages, **kwargs)
        finally:
            await client.close()

    async def astream(self, messages: Any, **kwargs: Any) -> AsyncIterator[Any]:
        model, client = await self._build()
        try:
            async for chunk in model.astream(messages, **kwargs):
                yield chunk
        finally:
            await client.close()

def _register_catalogue_model(entry) -> None:
    """Publish reviewed capabilities to the installed adapter for newly added IDs."""
    import litellm

    provider = entry.litellm_model.split("/", 1)[0]
    aliases = {entry.litellm_model, entry.litellm_model.replace("openai/responses/", "openai/")}
    overrides = {
        alias: {
            "litellm_provider": provider,
            # This SDK honors the explicit Responses prefix only when mode is unset.
            "mode": None if alias.startswith("openai/responses/") else "chat",
            "supports_function_calling": entry.supports_tools,
            "supports_vision": entry.supports_images,
            "supports_reasoning": entry.supports_reasoning_effort,
            "max_input_tokens": entry.context_window,
            "max_output_tokens": entry.max_output_tokens,
            "input_cost_per_token": (entry.cost_per_1k_in or 0) / 1000,
            "output_cost_per_token": (entry.cost_per_1k_out or 0) / 1000,
        }
        for alias in aliases
    }
    litellm.register_model(overrides)


_api_semaphore = asyncio.Semaphore(settings.llm_api_concurrency)


class _ConcurrencyLimitedChatModel:
    """Wraps a chat model and gates concurrent calls via a semaphore."""

    def __init__(
        self,
        model: BaseChatModel,
        semaphore: asyncio.Semaphore,
        model_id: str | None = None,
        structured: tuple | None = None,
        managed: bool = False,
    ) -> None:
        self._model = model
        self._semaphore = semaphore
        self._model_id = model_id or getattr(model, "model", "")
        self._structured = structured
        self._managed = managed

    def __getattr__(self, name: str) -> Any:
        return getattr(self._model, name)

    def get_num_tokens(self, text: str) -> int:
        """Count tokens for `text` using the provider's own tokenizer."""
        import litellm

        try:
            entry = get_entry(self._model_id) if self._managed else None
            return litellm.token_counter(model=entry.litellm_model if entry else self._model_id, text=text)
        except Exception:
            return len(text.encode("utf-8"))

    async def ainvoke(self, messages: Any, **kwargs: Any) -> Any:
        async with self._semaphore:
            if self._managed:
                from app.domains.platform.services.catalogue_store import assert_model_runnable
                await assert_model_runnable(self._model_id)
                inner = getattr(self._model, "bound", self._model)
                messages, kwargs = cache_request(get_entry(self._model_id), messages, kwargs, getattr(inner, "model_kwargs", {}))
            if self._structured:
                model, kwargs = self._structured_model(kwargs)
                return await model.ainvoke(messages, **kwargs)
            return await self._model.ainvoke(messages, **kwargs)

    def _structured_model(self, kwargs: dict) -> tuple[Any, dict]:
        # include_raw builds a RunnableParallel which drops invocation kwargs.
        # Bind output caps and provider cache options before constructing it.
        # Keep config/callback arguments on the invocation itself.
        kwargs = dict(kwargs)
        limits = {key: kwargs.pop(key) for key in ("max_tokens", "max_completion_tokens", "extra_body") if key in kwargs}
        model = self._model
        if limits:
            model = model.model_copy(update={"model_kwargs": {**model.model_kwargs, **limits}})
        schema, options = self._structured
        return model.with_structured_output(schema, **options), kwargs

    def _streaming_model(self) -> Any:
        """ChatLiteLLM ships `streaming: bool = False` as an explicitly-set
        pydantic field, and langchain_core reads any explicitly-set False there
        as a hard opt-out (`_streaming_disabled`), overriding even the
        `stream=True` that astream() passes itself. astream() then silently
        falls back to a single blocking ainvoke, so a long generation runs to
        completion against the non-streaming request timeout instead of
        arriving token by token. Flipping the flag on a copy restores real
        streaming without touching the instance that ainvoke, bind_tools and
        with_structured_output use.
        """
        model = self._model
        inner = getattr(model, "bound", model)
        if getattr(inner, "streaming", None) is not False:
            return model
        streaming_inner = inner.model_copy(update={"streaming": True})
        if inner is model:
            return streaming_inner
        return model.model_copy(update={"bound": streaming_inner})

    async def astream(self, messages: Any, **kwargs: Any) -> AsyncIterator[Any]:
        async with self._semaphore:
            if self._managed:
                from app.domains.platform.services.catalogue_store import assert_model_runnable
                await assert_model_runnable(self._model_id)
                inner = getattr(self._model, "bound", self._model)
                messages, kwargs = cache_request(get_entry(self._model_id), messages, kwargs, getattr(inner, "model_kwargs", {}))
            if self._structured:
                model, kwargs = self._structured_model(kwargs)
            else:
                model = self._streaming_model()
            async for chunk in model.astream(messages, **kwargs):
                yield chunk

    def bind_tools(self, tools: Any, **kwargs: Any) -> "_ConcurrencyLimitedChatModel":
        entry = get_entry(self._model_id)
        if tools and entry is not None and not entry.supports_tools:
            raise ValueError("The selected model is not approved for tool calling.")
        return _ConcurrencyLimitedChatModel(
            self._model.bind_tools(tools, **kwargs),
            self._semaphore,
            self._model_id,
            managed=self._managed,
        )

    def with_structured_output(self, schema: Any, **kwargs: Any) -> "_ConcurrencyLimitedChatModel":
        return _ConcurrencyLimitedChatModel(
            self._model,
            self._semaphore,
            self._model_id,
            structured=(schema, kwargs),
            managed=self._managed,
        )


def output_token_kwargs(model: str, limit: int) -> dict[str, int]:
    """LiteLLM bridges max_tokens for Anthropic/Mistral/Scaleway/local APIs.

    Catalogue OpenAI reasoning models use max_completion_tokens, which also
    includes reasoning. Do not send both parameters or silently drop limits.
    """
    entry = get_entry(model)
    key = "max_completion_tokens" if entry and entry.litellm_model.startswith("openai/") else "max_tokens"
    return {key: limit}


def get_chat_model(
    model: str, temperature: float = 0.3, reasoning_effort: str | None = None
) -> BaseChatModel:
    """
    Get a chat model instance, routed by LiteLLM.

    Args:
        model: A catalogue model id
        temperature: The temperature for the model
        reasoning_effort: Optional effort for entries reviewed with
            supports_reasoning_effort=True. Ignored for other entries.
            Mistral accepts low, medium or high through explicit request-body
            forwarding because the installed adapter predates its newer models.

    Returns:
        A concurrency-limited ChatLiteLLM instance

    Raises:
        ValueError: If the model is unavailable or its Mistral effort is invalid.
    """
    if model.startswith("local:"):
        return _TenantLocalChatModel(model, temperature)  # type: ignore[return-value]
    entry = get_entry(model)
    if entry is None:
        raise ValueError(
            f"Model '{model}' is not in the catalogue database. Ask Sovren staff to configure it."
        )
    if entry.status not in {"active", "deprecated"}:
        raise ValueError(f"Model '{model}' is {entry.status}; ask Sovren staff to select an active model.")
    from app.domains.agents.runtime.usage_compat import install_responses_usage_compatibility
    install_responses_usage_compatibility()
    _register_catalogue_model(entry)

    is_openai = entry.litellm_model.startswith("openai/")
    reasoning_engaged = bool(entry.supports_reasoning_effort and reasoning_effort)

    model_kwargs: dict[str, Any] = {}
    effective_temperature = temperature
    if reasoning_engaged:
        model_kwargs["reasoning_effort"] = reasoning_effort
    elif is_openai and entry.default_reasoning_effort != "omit":
        model_kwargs["reasoning_effort"] = entry.default_reasoning_effort
    if is_openai and "reasoning_effort" in model_kwargs:
        # SDK model-name heuristics lag new releases. Only forward this reviewed parameter.
        model_kwargs["allowed_openai_params"] = ["reasoning_effort"]
    is_mistral = entry.litellm_model.startswith("mistral/")
    if is_mistral and "reasoning_effort" in model_kwargs:
        effort = model_kwargs.pop("reasoning_effort")
        if effort not in {"low", "medium", "high"}:
            raise ValueError("Mistral reasoning effort must be low, medium or high.")
        # The installed adapter recognizes effort only for older Magistral IDs.
        model_kwargs["extra_body"] = {"reasoning_effort": effort}

    if is_openai:
        effective_temperature = 1
    elif reasoning_engaged:
        effective_temperature = 1

    raw = _ResponsesCompatibleChatLiteLLM(
        model=entry.litellm_model,
        temperature=effective_temperature,
        api_key=getattr(settings, entry.api_key_setting, "") or None,
        **({"api_base": PROVIDER_ENDPOINTS["mistral"]["url"].removesuffix("/models")} if is_mistral else {}),
        request_timeout=settings.llm_timeout,
        max_retries=settings.llm_max_retries,
        model_kwargs=model_kwargs,
    )
    # Keep lifecycle/accounting bound to the stable catalogue ID, not a long external name.
    return _ConcurrencyLimitedChatModel(raw, _api_semaphore, entry.id, managed=True)


async def _resolve_platform_model(eu_sovereign_field: str, frontier_field: str) -> str:
    """Resolve the platform-configured model for the current tenant."""
    from app.core.tenant_context import get_current_tenant
    from app.core.tenant_settings_cache import get_platform_llm_runtime, get_tenant_runtime
    from app.db.session import tenant_scoped_session

    tenant_id = get_current_tenant()
    async with tenant_scoped_session() as session:
        platform_runtime = await get_platform_llm_runtime(session)
        frontier_model = getattr(platform_runtime, frontier_field)
        if tenant_id is not None and frontier_model:
            tenant_runtime = await get_tenant_runtime(session, tenant_id)
            if tenant_runtime.sovereignty_profile == FRONTIER:
                return frontier_model
        return getattr(platform_runtime, eu_sovereign_field)


async def resolve_internal_model() -> str:
    """Which model powers the internal/infra LLM calls (RAG query expansion,
    agent-routing, orchestrator delegation, memory-conflict checks, deep-mode
    reflection) for the tenant of the current request.
    """
    return await _resolve_platform_model("internal_model_eu_sovereign", "internal_model_frontier")


async def resolve_eval_judge_model() -> str:
    """Which model judges agent evaluation runs, for the tenant of the
    current request.
    """
    return await _resolve_platform_model("eval_judge_model_eu_sovereign", "eval_judge_model_frontier")


async def resolve_vision_model() -> str:
    """Which model powers vision-language calls (image description in
    document ingestion) for the tenant of the current request. Separate
    from resolve_internal_model because vision requires a vision-capable
    model, which not all internal models support.
    """
    return await _resolve_platform_model("vision_model_eu_sovereign", "vision_model_frontier")


async def resolve_agent_model(model_id: str) -> str:
    """`model_id` if it's still permitted under the tenant's *current*
    sovereignty profile, otherwise the cheapest compliant model instead.

    An agent's configured model is fixed at publish time; a tenant's profile
    can change afterward without anyone touching that agent again. Checked
    live on every call (not baked into the compiled graph) so a stale
    published model can never actually breach the tenant's current
    guarantee, and it self-heals the moment the profile changes back.
    """
    from app.core.tenant_context import get_current_tenant
    from app.core.tenant_settings_cache import get_tenant_runtime
    from app.db.session import tenant_scoped_session
    from app.domains.settings.routers.llm_connections import parse_local_model_key
    from app.models import LLMConnection, LLMConnectionModel
    from sqlalchemy import select

    tenant_id = get_current_tenant()
    if tenant_id is None:
        return model_id

    local_model_id = parse_local_model_key(model_id)
    async with tenant_scoped_session() as session:
        entry = get_entry(model_id)
        if entry is not None and entry.status not in {"active", "deprecated"}:
            raise HTTPException(422, "The configured model is pending or retired. Select an active model.")
        runtime = await get_tenant_runtime(session, tenant_id)
        if local_model_id is not None:
            local_model = await session.scalar(
                select(LLMConnectionModel.id)
                .join(LLMConnection, LLMConnection.id == LLMConnectionModel.connection_id)
                .where(
                    LLMConnectionModel.id == local_model_id,
                    LLMConnectionModel.tenant_id == tenant_id,
                    LLMConnectionModel.enabled.is_(True),
                    LLMConnection.enabled.is_(True),
                )
            )
            if local_model is not None:
                return model_id

    if local_model_id is None and is_model_allowed(model_id, runtime.sovereignty_profile, runtime.include_sovereign_models):
        return model_id

    fallback = cheapest_model_id(runtime.sovereignty_profile)
    logger.warning(
        "Model %r not permitted under tenant %s's current sovereignty profile %r; "
        "falling back to %r for this call",
        model_id, tenant_id, runtime.sovereignty_profile, fallback,
    )
    return fallback
