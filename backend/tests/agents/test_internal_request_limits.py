from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.domains.agents.graph import builder, memory_nodes
from app.domains.agents.services import memory
from app.domains.agents.specialties import deep_research
from app.core.errors import AppError, ErrorCode


@pytest.fixture
def model(monkeypatch):
    model = SimpleNamespace(
        get_num_tokens=lambda text: len(text.encode()),
        ainvoke=AsyncMock(return_value=AIMessage(content='SATISFACTORY')),
    )
    for module in (builder, memory_nodes, memory):
        monkeypatch.setattr(module, 'get_chat_model', lambda *a, **kw: model)
        monkeypatch.setattr(module, 'resolve_internal_model', AsyncMock(return_value='gpt-5.6-luna'))
    return model


async def test_optional_rewrite_falls_back_without_sending_oversized_context(model):
    query = 'Which business travel policy applies?'
    assert await builder._expand_query(query, memory_context='evidence ' * 10000) == query
    model.ainvoke.assert_not_awaited()


async def test_memory_consistency_includes_a_contradiction_after_the_old_cutoff(model):
    model.ainvoke.return_value = AIMessage(content='{"conflict": true, "reason": "Wrong approved basis at the end"}')
    reply = 'intro ' * 300 + ' Use corrected prices despite the user forbidding it.'
    conflict, _ = await memory_nodes._check_response_consistency('Keep reported prices', reply, 'Keep reported prices', '')
    assert conflict
    prompt = model.ainvoke.call_args.args[0][0].content
    assert reply in prompt
    assert model.ainvoke.call_args.kwargs['max_completion_tokens'] <= 2048


async def test_truncated_memory_extraction_is_not_stored(model):
    model.ainvoke.return_value = AIMessage(content='{"memories": [{"content": "wrong"}]}', response_metadata={'finish_reason': 'length'})
    assert await memory.extract_memories('current', 'answer', []) == {'memories': [], 'resolved_commitment_ids': []}


async def test_reflection_uses_tool_passages_not_only_titles_and_rejects_unknown_verdict(model):
    model.ainvoke.return_value = AIMessage(content='probably fine')
    node = builder.make_reflect_node()
    result = await node({
        'messages': [HumanMessage(content='What is the Tbibi allowance?'), ToolMessage(content='Applies to Northwind only: 900 EUR', tool_call_id='read', name='retrieve'), AIMessage(content='Tbibi allowance is 900 EUR [1].')],
        'sources': [{'id': 'northwind', 'rank': 1, 'title': 'Policy'}],
    })
    assert result['_needs_rethink']
    prompt = model.ainvoke.call_args.args[0][0].content
    assert 'Northwind only: 900 EUR' in prompt
    assert 'titles' in prompt and 'alone do not verify' in prompt


async def test_research_runtime_guard_cannot_be_deserialized_and_blocks_next_stage(monkeypatch):
    assert deep_research.DeepResearchConfig.from_dict({'access_guard': 'fake'}).access_guard is None
    guard = AsyncMock(side_effect=AppError(ErrorCode.PERMISSION_DENIED))
    config = deep_research.DeepResearchConfig(access_guard=guard)
    model = SimpleNamespace(bind_tools=lambda tools: model, ainvoke=AsyncMock())
    monkeypatch.setattr(deep_research, '_stage_model', AsyncMock(return_value=('gpt-5.6-luna', model)))
    with pytest.raises(AppError):
        await deep_research.researcher({'researcher_messages': []}, config)
    model.ainvoke.assert_not_awaited()
