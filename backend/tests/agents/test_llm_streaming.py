"""astream() must actually stream.

ChatLiteLLM declares `streaming: bool = False` as an explicitly-set pydantic
field, which langchain_core's `_streaming_disabled` treats as a hard opt-out --
it wins over the `stream=True` that astream() passes itself. astream() then
silently degrades to one blocking ainvoke, so a long generation (the deep
research final report) ran to completion against the non-streaming request
timeout and died at 60s instead of arriving token by token.
"""
from app.domains.agents.runtime.llm import get_chat_model


def test_astream_is_not_silently_downgraded_to_a_blocking_call():
    wrapper = get_chat_model("gpt-5.6-luna", temperature=0.3)
    assert wrapper._model.streaming is False, "premise: litellm ships this False"
    assert wrapper._model._should_stream(async_api=True, stream=True) is False

    streaming = wrapper._streaming_model()
    assert streaming._should_stream(async_api=True, stream=True) is True


def test_the_shared_instance_keeps_streaming_off():
    """Only astream gets the flipped copy. ainvoke, bind_tools and
    with_structured_output keep the original, so tool and structured-output
    calls are unaffected."""
    wrapper = get_chat_model("gpt-5.6-luna", temperature=0.3)

    wrapper._streaming_model()

    assert wrapper._model.streaming is False


def test_a_tool_bound_model_streams_too():
    """bind_tools wraps the model in a RunnableBinding that proxies the read of
    `streaming` but not the write, so flipping it on the binding is a silent
    no-op and the blocking fallback comes straight back."""
    wrapper = get_chat_model("gpt-5.6-luna", temperature=0.3)
    bound = wrapper.bind_tools([])

    assert bound._model._should_stream(async_api=True, stream=True) is False
    assert bound._streaming_model()._should_stream(async_api=True, stream=True) is True


def test_streamed_chunks_add_up_into_one_message_with_usage():
    """The final report accumulates chunks with `+` rather than rebuilding an
    AIMessage from text, which is what keeps usage_metadata alive -- without it
    the report call bills nothing."""
    from langchain_core.messages import AIMessageChunk
    from langchain_core.messages.ai import UsageMetadata

    chunks = [
        AIMessageChunk(content="Hello "),
        AIMessageChunk(
            content="world",
            usage_metadata=UsageMetadata(input_tokens=10, output_tokens=2, total_tokens=12),
        ),
    ]

    full = None
    for chunk in chunks:
        full = chunk if full is None else full + chunk

    assert full.content == "Hello world"
    assert full.usage_metadata["input_tokens"] == 10
    assert full.usage_metadata["output_tokens"] == 2
