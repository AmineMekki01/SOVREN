import pytest

from app.domains.agents.llm import get_chat_model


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


def test_temperature_is_passed_through():
    m = _unwrap(get_chat_model("glm-5.2", temperature=0.0))
    assert m.temperature == 0.0


def test_scaleway_models_are_registered_as_tool_capable():
    """LiteLLM's scaleway provider does not declare function-calling support,
    so bind_tools raises UnsupportedParamsError without our registration --
    even though the endpoint handles tools fine. Verified live."""
    import litellm

    from app.domains.agents.catalogue import CATALOGUE

    for entry in CATALOGUE:
        if entry.litellm_model.startswith("scaleway/"):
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
    assert bound._model_id == "scaleway/glm-5.2"
    assert bound.get_num_tokens("bonjour") > 0


def test_get_num_tokens_never_raises_on_an_unknown_tokenizer():
    """Token accounting must never break a chat turn."""
    from app.domains.agents.llm import _ConcurrencyLimitedChatModel, _api_semaphore

    wrapper = _ConcurrencyLimitedChatModel(object(), _api_semaphore, "nonsense/not-a-model")
    assert wrapper.get_num_tokens("x" * 400) > 0
