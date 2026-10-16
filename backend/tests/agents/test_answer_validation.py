from unittest.mock import AsyncMock, MagicMock

from langchain_core.messages import AIMessage, HumanMessage

from app.domains.agents.graph import builder
from app.domains.agents.graph.answer_validation import chart_delivery_issues, requested_chart_count, validate_references
from app.domains.agents.runtime.registry import AgentSpec


def test_explicit_chart_count_and_negative_or_ambiguous_requests():
    assert requested_chart_count('Create four separate charts: sales, cost, margin, returns') == 4
    assert requested_chart_count('Show me 3 charts') == 3
    assert requested_chart_count('Do not create four charts') is None
    assert requested_chart_count('Create two charts then add three charts') is None
    assert chart_delivery_issues('Create four charts', 'done', {'one': {}}, visuals_requested=True)
    assert not chart_delivery_issues('Create four charts', 'done', {str(i): {} for i in range(4)}, visuals_requested=True)


def test_unknown_ids_are_detected_without_treating_code_as_citations():
    state = {'sources': [{'rank': 1}], 'pending_charts': {'real': {}}}
    assert not validate_references('Evidence [1]. ![Sales](chart:real) `![Example](chart:fake) [99]`', state)
    assert not validate_references('```md\n![Example](chart:fake) [99]\n```', state)
    issues = validate_references('Evidence [2]. ![Invented](chart:fake)', state)
    assert len(issues) == 2


async def test_reference_repair_is_bounded_and_never_displays_an_invented_chart(monkeypatch):
    model = MagicMock()
    model.get_num_tokens.side_effect = lambda text: len(text.encode())
    model.bind_tools.return_value = model
    model.ainvoke = AsyncMock(return_value=AIMessage(content='Profit 40 [99]. ![Profit](chart:invented)'))
    monkeypatch.setattr(builder, 'get_chat_model', lambda *a, **kw: model)
    spec = AgentSpec(slug='qa', name='QA', description='')
    graph = builder.build_graph(agent_registry={'qa': spec})
    result = await graph.ainvoke({'messages': [HumanMessage(content='Confirm the result')], 'forced_agent': 'qa', 'mode': 'quick'})
    assert model.ainvoke.await_count == 2
    assert 'Partial answer' in result['response_text']
    assert '(chart:invented)' not in result['response_text']
    assert not result['_answer_needs_repair']
