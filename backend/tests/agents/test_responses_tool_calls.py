"""Real vendor conversion + ainvoke: never discard calls after commentary."""
import json
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import HumanMessage
from litellm.completion_extras.litellm_responses_transformation.transformation import LiteLLMResponsesTransformationHandler
from openai.types.responses import ResponseFunctionToolCall, ResponseOutputMessage

from app.domains.agents.runtime.llm import get_chat_model, _ResponsesCompatibleChatLiteLLM


def split_response():
    choices = LiteLLMResponsesTransformationHandler._convert_response_output_to_choices([
        ResponseOutputMessage(type='message', id='msg-progress', role='assistant', status='completed', content=[{
            'type': 'output_text', 'text': 'The message UI is in MessagesPanel.tsx. I’m reading those files now.', 'annotations': [],
        }]),
        ResponseFunctionToolCall(type='function_call', id='fc-read', call_id='call-read', name='coding_workspace', arguments=json.dumps({'operation': 'read', 'path': 'MessagesPanel.tsx'})),
        ResponseFunctionToolCall(type='function_call', id='fc-read-css', call_id='call-read-css', name='coding_workspace', arguments=json.dumps({'operation': 'read', 'path': 'App.css'})),
    ])
    return {'choices': [row.model_dump() for row in choices], 'usage': {'prompt_tokens': 100, 'completion_tokens': 25, 'total_tokens': 125}}


@pytest.mark.asyncio
async def test_real_adapter_ainvoke_preserves_commentary_and_every_function_call(monkeypatch):
    response = split_response()
    assert len(response['choices']) == 2  # exact installed bridge behavior
    monkeypatch.setattr(_ResponsesCompatibleChatLiteLLM, 'acompletion_with_retry', AsyncMock(return_value=response))
    message = await get_chat_model('gpt-5.6-luna', reasoning_effort='low').bind_tools([], tool_choice='required').ainvoke([HumanMessage(content='Improve the message UI')])
    assert 'reading those files' in message.content
    assert [call['id'] for call in message.tool_calls] == ['call-read', 'call-read-css']
    assert [call['args']['path'] for call in message.tool_calls] == ['MessagesPanel.tsx', 'App.css']
    assert message.usage_metadata['total_tokens'] == 125
    assert message.response_metadata['finish_reason'] == 'tool_calls'


def test_other_providers_and_explicit_multiple_candidates_are_not_combined():
    response = split_response()
    for model in (
        _ResponsesCompatibleChatLiteLLM(model='anthropic/claude-fable-5', api_key='synthetic'),
        _ResponsesCompatibleChatLiteLLM(model='openai/gpt-5.6-luna', api_key='synthetic', model_kwargs={'n': 2}),
    ):
        assert len(model._create_chat_result(response).generations) == 2
