import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.domains.agents.runtime.llm import get_chat_model, resolve_agent_model, resolve_eval_judge_model, resolve_internal_model


def _unwrap(model):
    """get_chat_model returns a concurrency wrapper; reach the real client."""
    return getattr(model, "_model", model)


def test_frontier_openai_model_routes_with_provider_prefix():
    m = _unwrap(get_chat_model("gpt-5.6-sol"))
    assert m.model == "openai/gpt-5.6-sol"


def test_anthropic_uses_the_same_class_as_everything_else():
    """The whole point of LiteLLM: no per-provider branch, no second client."""
    a = _unwrap(get_chat_model("claude-opus-4-8"))
    o = _unwrap(get_chat_model("gpt-5.6-sol"))
    assert type(a) is type(o)
    assert a.model == "anthropic/claude-opus-4-8"


def test_scaleway_uses_the_native_provider_not_an_openai_shim():
    """Native 'scaleway/' gets provider-specific auth and handling. The generic
    'openai/' + api_base shim worked but bypassed all of that."""
    m = _unwrap(get_chat_model("glm-5.2"))
    assert m.model == "scaleway/glm-5.2"


def test_scaleway_routing_id_has_no_vendor_segment():
    """'scaleway/mistralai/mistral-small-...' is LiteLLM's COST-MAP key and
    404s if routed. Verified live against the Scaleway API."""
    m = _unwrap(get_chat_model("glm-5.2"))
    assert m.model == "scaleway/glm-5.2"
    assert m.model.count("/") == 1


def test_unknown_model_fails_closed():
    """An unlisted id previously fell through to OpenAI with the tenant's
    prompt attached -- a sovereignty leak. It must raise."""
    with pytest.raises(ValueError, match="not in the catalogue"):
        get_chat_model("some-unlisted-model")


def test_bind_tools_is_available():
    """deep_research.py binds tools in eight places; a model object without
    bind_tools would break the agent at runtime, not at import."""
    m = get_chat_model("glm-5.2")
    assert hasattr(m, "bind_tools")


def test_local_model_forwards_tool_and_structured_output_arguments_correctly():
    from app.domains.agents.runtime.llm import _TenantLocalChatModel

    class RecordingModel:
        def __init__(self):
            self.bound_tools = None
            self.structured_output = None

        def bind_tools(self, tools, **kwargs):
            self.bound_tools = (tools, kwargs)
            return self

        def with_structured_output(self, schema, **kwargs):
            self.structured_output = (schema, kwargs)
            return self

    tools = [object(), object()]
    schema = {"type": "object"}
    model = RecordingModel()
    proxy = (
        _TenantLocalChatModel("local:00000000-0000-0000-0000-000000000001", 0.3)
        .bind_tools(tools, tool_choice="auto")
        .with_structured_output(schema, include_raw=True)
    )

    assert proxy._apply_bindings(model) is model
    assert model.bound_tools == (tools, {"tool_choice": "auto"})
    assert model.structured_output == (schema, {"include_raw": True})


@pytest.mark.asyncio
async def test_customer_model_closes_its_pinned_http_client(monkeypatch):
    from app.domains.agents.runtime.llm import _TenantLocalChatModel

    class RecordingModel:
        async def ainvoke(self, messages, **kwargs):
            return "answer"

    class RecordingClient:
        def __init__(self):
            self.closed = False

        async def close(self):
            self.closed = True

    client = RecordingClient()
    proxy = _TenantLocalChatModel("local:00000000-0000-0000-0000-000000000001", 0.3)
    monkeypatch.setattr(proxy, "_build", AsyncMock(return_value=(RecordingModel(), client)))

    assert await proxy.ainvoke([]) == "answer"
    assert client.closed is True


@pytest.mark.asyncio
async def test_customer_model_runtime_uses_public_ip_pinning(monkeypatch):
    from app.core.public_https import PublicHTTPSAsyncTransport
    from app.domains.agents.runtime.llm import _TenantLocalChatModel

    tenant_id = uuid.uuid4()
    model_row = SimpleNamespace(external_model_id="customer-model", supports_tools=True)
    connection = SimpleNamespace(
        api_key_encrypted="encrypted",
        base_url="https://models.example.com/v1",
    )

    class Result:
        def first(self):
            return model_row, connection

    class Session:
        async def execute(self, query):
            return Result()

    class SessionContext:
        async def __aenter__(self):
            return Session()

        async def __aexit__(self, exc_type, exc, traceback):
            return None

    monkeypatch.setattr("app.core.tenant_context.get_current_tenant", lambda: tenant_id)
    monkeypatch.setattr("app.db.session.tenant_scoped_session", SessionContext)
    monkeypatch.setattr(
        "app.domains.connectors.services.credentials.decrypt_credentials",
        lambda encrypted: {"api_key": "secret"},
    )
    monkeypatch.setattr(
        "app.domains.settings.routers.llm_connections.validate_endpoint",
        AsyncMock(return_value="https://models.example.com/v1"),
    )

    proxy = _TenantLocalChatModel(f"local:{uuid.uuid4()}", 0.3)
    model, client = await proxy._build()
    try:
        assert isinstance(client._client._transport, PublicHTTPSAsyncTransport)
        assert client.max_retries == 0
        assert "client" not in model._model.model_kwargs
        assert model._model._secure_client is client
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_customer_chat_model_forces_calls_through_its_private_client():
    import httpx
    from langchain_core.messages import HumanMessage
    from openai import AsyncOpenAI

    from app.domains.agents.runtime.llm import _CustomerChatLiteLLM

    seen: list[str] = []

    async def handle(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(
            200,
            json={
                "id": "response-id",
                "object": "chat.completion",
                "created": 1,
                "model": "customer-model",
                "choices": [{
                    "index": 0,
                    "message": {"role": "assistant", "content": "secured"},
                    "finish_reason": "stop",
                }],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )

    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    client = AsyncOpenAI(
        api_key="secret",
        base_url="https://models.example.com/v1",
        http_client=http_client,
        max_retries=0,
    )
    model = _CustomerChatLiteLLM(
        secure_client=client,
        model="openai/customer-model",
        api_base="https://models.example.com/v1",
        api_key="secret",
    )
    try:
        response = await model.ainvoke([HumanMessage(content="hello")])
    finally:
        await client.close()

    assert response.content == "secured"
    assert seen == ["https://models.example.com/v1/chat/completions"]


def test_temperature_is_passed_through():
    m = _unwrap(get_chat_model("glm-5.2", temperature=0.0))
    assert m.temperature == 0.0


def test_scaleway_models_are_registered_as_tool_capable():
    """LiteLLM's scaleway provider does not declare function-calling support,
    so bind_tools raises UnsupportedParamsError without our registration --
    even though the endpoint handles tools fine. Verified live."""
    import litellm

    from app.domains.agents.runtime.catalogue import CATALOGUE

    for entry in CATALOGUE:
        if entry.litellm_model.startswith("scaleway/"):
            get_chat_model(entry.id)
            info = litellm.model_cost.get(entry.litellm_model)
            assert info is not None, f"{entry.litellm_model} not registered"
            assert info.get("supports_function_calling") is True, (
                f"{entry.litellm_model} would raise UnsupportedParamsError on bind_tools"
            )


def test_get_num_tokens_works_without_transformers():
    """Regression: ChatOpenAI implemented get_num_tokens via tiktoken, but
    ChatLiteLLM does not override it, so LangChain's base class fell back to a
    method that imports `transformers` -- a multi-GB dependency this backend
    does not carry. It raised ImportError mid-stream, killing the chat turn at
    graph.py:1035 rather than failing at startup."""
    m = get_chat_model("glm-5.2")
    n = m.get_num_tokens("Bonjour le monde, ceci est un test de comptage.")
    assert isinstance(n, int) and n > 0


def test_get_num_tokens_survives_tools_binding():
    """bind_tools returns a RunnableBinding with no `.model`, so the model id
    must be carried explicitly or token counting silently degrades."""
    from langchain_core.tools import tool

    @tool
    def probe(city: str) -> str:
        """Probe tool."""
        return city

    bound = get_chat_model("glm-5.2").bind_tools([probe])
    assert bound._model_id == "glm-5.2"
    assert bound.get_num_tokens("bonjour") > 0


def test_get_num_tokens_never_raises_on_an_unknown_tokenizer():
    """Token accounting must never break a chat turn."""
    from app.domains.agents.runtime.llm import _ConcurrencyLimitedChatModel, _api_semaphore

    wrapper = _ConcurrencyLimitedChatModel(object(), _api_semaphore, "nonsense/not-a-model")
    assert wrapper.get_num_tokens("x" * 400) > 0


@pytest.mark.asyncio
async def test_structured_calls_preserve_concurrency_limit():
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, MagicMock

    from app.domains.agents.runtime.llm import _ConcurrencyLimitedChatModel

    semaphore = asyncio.Semaphore(1)

    async def invoke(*args, **kwargs):
        assert semaphore.locked()
        return "parsed"

    inner = MagicMock()
    inner.with_structured_output.return_value = SimpleNamespace(ainvoke=AsyncMock(side_effect=invoke))
    bound = _ConcurrencyLimitedChatModel(inner, semaphore, "test").with_structured_output(dict, include_raw=True)
    assert await bound.ainvoke([]) == "parsed"
    assert not semaphore.locked()


@pytest.mark.asyncio
@pytest.mark.parametrize("model_id,limit_key", [
    ("scaleway/deepseek-v4-flash-0731", "max_tokens"),
    ("openai/gpt-5.6-luna", "max_completion_tokens"),
])
async def test_structured_schema_and_output_cap_reach_http_body_without_network(monkeypatch, model_id, limit_key):
    import asyncio
    import json

    import httpx
    from langchain_core.messages import HumanMessage
    from langchain_litellm import ChatLiteLLM
    from pydantic import BaseModel, Field
    from app.domains.agents.runtime.llm import _ConcurrencyLimitedChatModel

    class Answer(BaseModel):
        currency: str | None = Field(description="Null when currency is not supplied.")

    bodies = []

    async def send(self, request, *args, **kwargs):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, request=request, json={
            "id": "offline", "object": "chat.completion", "created": 1,
            "model": "deepseek-v4-flash-0731", "choices": [{
                "index": 0, "message": {"role": "assistant", "content": '{"currency": null}'},
                "finish_reason": "stop",
            }], "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14},
        })

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    raw = ChatLiteLLM(model=model_id, api_key="offline-test", max_retries=0)
    model = _ConcurrencyLimitedChatModel(raw, asyncio.Semaphore(1))
    response = await model.with_structured_output(Answer, include_raw=True).ainvoke(
        [HumanMessage(content="Currency is not specified.")], **{limit_key: 1234}
    )
    assert response["parsed"].currency is None
    assert len(bodies) == 1
    assert bodies[0].get("max_tokens", bodies[0].get("max_completion_tokens")) == 1234
    schema = bodies[0]["response_format"]
    assert schema["type"] == "json_schema" and schema["json_schema"]["strict"]
    definition = schema["json_schema"]["schema"]
    assert definition["required"] == ["currency"]
    assert definition["properties"]["currency"]["description"] == "Null when currency is not supplied."
    assert raw.max_tokens is None and "max_tokens" not in raw.model_kwargs


def test_openai_models_disable_reasoning_effort_so_tools_still_work():
    """OpenAI's classic /v1/chat/completions endpoint rejects function tools
    combined with reasoning_effort on some models (verified live against
    gpt-5.6-luna: 'Function tools with reasoning_effort are not supported...
    set reasoning_effort to none'). ChatLiteLLM's model_kwargs is a genuine
    passthrough into the completion() call, so this disables it there rather
    than needing OpenAI's separate /v1/responses API."""
    m = _unwrap(get_chat_model("gpt-5.6-luna"))
    assert m.model_kwargs.get("reasoning_effort") == "none"


def test_reasoning_effort_applies_to_the_gpt_5_6_family():
    """Verified live: litellm bridges gpt-5.6-luna to /v1/responses when both
    tools and a real reasoning_effort are set, transparently. See catalogue.py
    supports_reasoning_effort and graph.py's _MODE_REASONING_EFFORT."""
    m = _unwrap(get_chat_model("gpt-5.6-luna", reasoning_effort="high"))
    assert m.model_kwargs.get("reasoning_effort") == "high"


def test_reasoning_effort_is_ignored_for_openai_models_without_the_flag(monkeypatch):
    """A caller passing reasoning_effort for an OpenAI-family model that
    doesn't declare supports_reasoning_effort must not silently break that
    model's tool calling -- fall back to the safe "none" default instead.
    Every current OpenAI catalogue entry has the flag set, so this patches
    one to False to exercise the guard directly."""
    import app.domains.agents.runtime.llm as llm_module
    from app.domains.agents.runtime.catalogue import CATALOGUE, ModelEntry

    entry = next(e for e in CATALOGUE if e.litellm_model.startswith("openai/"))
    stripped = ModelEntry(
        **{**entry.__dict__, "supports_reasoning_effort": False}
    )
    monkeypatch.setattr(llm_module, "get_entry", lambda model_id: stripped)

    m = _unwrap(get_chat_model(entry.id, reasoning_effort="high"))
    assert m.model_kwargs.get("reasoning_effort") == "none"


def test_models_without_the_reasoning_flag_never_get_the_param():
    """glm-5.2 (Scaleway) doesn't declare supports_reasoning_effort, so the
    param must never be set for it, requested or not."""
    m = _unwrap(get_chat_model("glm-5.2"))
    assert "reasoning_effort" not in m.model_kwargs

    m2 = _unwrap(get_chat_model("glm-5.2", reasoning_effort="high"))
    assert "reasoning_effort" not in m2.model_kwargs


def test_claude_does_not_get_a_none_default_when_reasoning_not_requested():
    """Unlike OpenAI's reasoning models, Anthropic defaults to thinking off
    -- no explicit opt-out needed, so plain calls should carry no param."""
    a = _unwrap(get_chat_model("claude-opus-4-8"))
    assert "reasoning_effort" not in a.model_kwargs


def test_reasoning_effort_applies_to_claude_models():
    """litellm 1.92 bridges reasoning_effort to Anthropic's extended-thinking
    budget for every current Claude entry (verified against litellm's own
    model_cost map: all four declare supports_reasoning). Not verified live
    against a real Anthropic key in this environment."""
    a = _unwrap(get_chat_model("claude-opus-4-8", reasoning_effort="high"))
    assert a.model_kwargs.get("reasoning_effort") == "high"


def test_claude_forces_temperature_to_1_only_when_reasoning_is_engaged():
    """Anthropic's constraint is narrower than OpenAI's: temperature=1 is
    required only while extended thinking is actually on, not unconditionally."""
    plain = _unwrap(get_chat_model("claude-opus-4-8", temperature=0.4))
    assert plain.temperature == 0.4

    reasoning = _unwrap(get_chat_model("claude-opus-4-8", temperature=0.4, reasoning_effort="high"))
    assert reasoning.temperature == 1


def test_gpt_5_family_forces_temperature_to_1_regardless_of_the_caller():
    """Verified live: gpt-5.6-luna rejects any non-default temperature --
    'gpt-5 models or reasoning models Only support temperature=1'"""
    m = _unwrap(get_chat_model("gpt-5.6-luna"))
    assert m.temperature == 1

    m2 = _unwrap(get_chat_model("gpt-5.6-luna", temperature=0.7))
    assert m2.temperature == 1


def test_non_openai_models_keep_the_caller_requested_temperature():
    m = _unwrap(get_chat_model("glm-5.2", temperature=0.7))
    assert m.temperature == 0.7

    a = _unwrap(get_chat_model("claude-opus-4-8"))
    assert a.temperature == 0.3


class _NullSession:
    # `info` is all tenant_scoped_session touches; the scoping SQL itself is
    # emitted by a Session-level after_begin listener that never fires here.
    def __init__(self):
        self.info: dict = {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


def _patch_resolve_internal_model(
    monkeypatch, *, tenant_id, tenant_profile, platform_eu_sovereign, platform_frontier
):
    from app.core.tenant_settings_cache import PlatformRuntime, TenantRuntime

    monkeypatch.setattr(
        "app.core.tenant_context.get_current_tenant", lambda: tenant_id,
    )
    monkeypatch.setattr(
        "app.db.session.async_session_factory", lambda: _NullSession(),
    )
    monkeypatch.setattr(
        "app.core.tenant_settings_cache.get_platform_llm_runtime",
        AsyncMock(return_value=PlatformRuntime(
            internal_model_eu_sovereign=platform_eu_sovereign,
            internal_model_frontier=platform_frontier,
        )),
    )
    monkeypatch.setattr(
        "app.core.tenant_settings_cache.get_tenant_runtime",
        AsyncMock(return_value=TenantRuntime(sovereignty_profile=tenant_profile)),
    )


@pytest.mark.asyncio
async def test_resolve_internal_model_with_no_tenant_uses_eu_sovereign(monkeypatch):
    """No tenant in context (e.g. a background task) -- stay on the safe,
    strictest-jurisdiction default rather than guessing."""
    _patch_resolve_internal_model(
        monkeypatch, tenant_id=None, tenant_profile="eu_sovereign",
        platform_eu_sovereign="glm-5.2", platform_frontier="gpt-5.6-luna",
    )
    assert await resolve_internal_model() == "glm-5.2"


@pytest.mark.asyncio
async def test_resolve_internal_model_never_gives_a_eu_sovereign_tenant_the_frontier_model(monkeypatch):
    """The whole point of this feature: an eu_sovereign tenant's internal
    calls must never leak to a US-jurisdiction model, no matter what the
    platform admin configured for other tenants."""
    _patch_resolve_internal_model(
        monkeypatch, tenant_id=uuid.uuid4(), tenant_profile="eu_sovereign",
        platform_eu_sovereign="glm-5.2", platform_frontier="gpt-5.6-luna",
    )
    assert await resolve_internal_model() == "glm-5.2"


@pytest.mark.asyncio
async def test_resolve_internal_model_uses_frontier_for_a_frontier_tenant(monkeypatch):
    _patch_resolve_internal_model(
        monkeypatch, tenant_id=uuid.uuid4(), tenant_profile="frontier_eu_resident",
        platform_eu_sovereign="glm-5.2", platform_frontier="gpt-5.6-luna",
    )
    assert await resolve_internal_model() == "gpt-5.6-luna"


@pytest.mark.asyncio
async def test_resolve_internal_model_falls_back_when_no_frontier_model_configured(monkeypatch):
    """A frontier tenant is still safe on the eu_sovereign model if the
    platform admin never set a frontier one -- it's the stricter option, so
    falling back to it is never a compliance problem."""
    _patch_resolve_internal_model(
        monkeypatch, tenant_id=uuid.uuid4(), tenant_profile="frontier_eu_resident",
        platform_eu_sovereign="glm-5.2", platform_frontier=None,
    )
    assert await resolve_internal_model() == "glm-5.2"


@pytest.mark.asyncio
async def test_resolve_eval_judge_model_reads_its_own_field_pair_not_the_internal_one(monkeypatch):
    """Regression guard for the internal_model_*/eval_judge_model_* refactor:
    the two resolvers share _resolve_platform_model, so a field-name mixup
    would silently make eval judging follow the internal-model setting again
    -- exactly the bug this split was meant to fix."""
    from app.core.tenant_settings_cache import PlatformRuntime, TenantRuntime

    monkeypatch.setattr("app.core.tenant_context.get_current_tenant", lambda: None)
    monkeypatch.setattr("app.db.session.async_session_factory", lambda: _NullSession())
    monkeypatch.setattr(
        "app.core.tenant_settings_cache.get_platform_llm_runtime",
        AsyncMock(return_value=PlatformRuntime(
            internal_model_eu_sovereign="mistral-large-2512",
            internal_model_frontier="gpt-5.6-luna",
            eval_judge_model_eu_sovereign="mistral-small-2603",
            eval_judge_model_frontier="glm-5.2",
        )),
    )
    monkeypatch.setattr(
        "app.core.tenant_settings_cache.get_tenant_runtime",
        AsyncMock(return_value=TenantRuntime(sovereignty_profile="eu_sovereign")),
    )

    assert await resolve_internal_model() == "mistral-large-2512"
    assert await resolve_eval_judge_model() == "mistral-small-2603"


def _patch_resolve_agent_model(monkeypatch, *, tenant_id, tenant_profile, include_sovereign=False):
    from app.core.tenant_settings_cache import TenantRuntime

    monkeypatch.setattr("app.core.tenant_context.get_current_tenant", lambda: tenant_id)
    monkeypatch.setattr("app.db.session.async_session_factory", lambda: _NullSession())
    monkeypatch.setattr(
        "app.core.tenant_settings_cache.get_tenant_runtime",
        AsyncMock(return_value=TenantRuntime(
            sovereignty_profile=tenant_profile, include_sovereign_models=include_sovereign,
        )),
    )


@pytest.mark.asyncio
async def test_resolve_agent_model_keeps_a_compliant_model(monkeypatch):
    _patch_resolve_agent_model(monkeypatch, tenant_id=uuid.uuid4(), tenant_profile="eu_sovereign")
    assert await resolve_agent_model("glm-5.2") == "glm-5.2"


@pytest.mark.asyncio
async def test_resolve_agent_model_falls_back_when_stranded_outside_the_current_profile(monkeypatch):
    """The exact bug this was built for: an agent published while the tenant
    was on frontier keeps its frontier model id forever unless something
    checks it live against whatever profile is active *now*."""
    from app.domains.agents.runtime.catalogue import cheapest_model_id

    _patch_resolve_agent_model(monkeypatch, tenant_id=uuid.uuid4(), tenant_profile="eu_sovereign")
    resolved = await resolve_agent_model("gpt-5.6-sol")  # frontier-only model
    assert resolved != "gpt-5.6-sol"
    assert resolved == cheapest_model_id("eu_sovereign")


@pytest.mark.asyncio
async def test_resolve_agent_model_respects_include_sovereign_opt_in(monkeypatch):
    _patch_resolve_agent_model(
        monkeypatch, tenant_id=uuid.uuid4(), tenant_profile="frontier_eu_resident", include_sovereign=True,
    )
    assert await resolve_agent_model("glm-5.2") == "glm-5.2"


@pytest.mark.asyncio
async def test_resolve_agent_model_keeps_an_enabled_tenant_local_model(monkeypatch):
    class _LocalSession(_NullSession):
        async def scalar(self, query):
            return uuid.uuid4()

    _patch_resolve_agent_model(monkeypatch, tenant_id=uuid.uuid4(), tenant_profile="frontier_eu_resident")
    monkeypatch.setattr("app.db.session.tenant_scoped_session", _LocalSession)
    local_model_id = f"local:{uuid.uuid4()}"

    resolved = await resolve_agent_model(local_model_id)
    assert resolved == local_model_id


@pytest.mark.asyncio
async def test_resolve_agent_model_falls_back_when_tenant_local_model_is_disabled(monkeypatch):
    from app.domains.agents.runtime.catalogue import cheapest_model_id

    class _LocalSession(_NullSession):
        async def scalar(self, query):
            return None

    _patch_resolve_agent_model(monkeypatch, tenant_id=uuid.uuid4(), tenant_profile="frontier_eu_resident")
    monkeypatch.setattr("app.db.session.tenant_scoped_session", _LocalSession)
    local_model_id = f"local:{uuid.uuid4()}"

    assert await resolve_agent_model(local_model_id) == cheapest_model_id("frontier_eu_resident")


@pytest.mark.asyncio
async def test_resolve_agent_model_with_no_tenant_in_context_is_unchanged(monkeypatch):
    """Background/non-request contexts have no tenant to check against --
    leave the model as configured rather than guessing."""
    _patch_resolve_agent_model(monkeypatch, tenant_id=None, tenant_profile="eu_sovereign")
    assert await resolve_agent_model("gpt-5.6-sol") == "gpt-5.6-sol"
