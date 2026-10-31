"""Conversation diagnostics never expose another owner's usage or staff margin."""
import pytest

from app.models import TokenUsage, User

pytestmark = pytest.mark.asyncio


async def test_usage_counts_unknown_separately_and_restricts_provider_cost(client, auth_headers, other_headers, coding_env, session_factory):
    user, cid, _, agent, _ = coding_env
    async with session_factory() as db:
        db.add_all([
            TokenUsage(user_id=user.id, conversation_id=cid, agent_slug=agent.slug, model='fixture', input_tokens=10000, output_tokens=100,
                       total_tokens=10100, cache_read_tokens=9000, cache_write_tokens=1000, reasoning_tokens=40,
                       cost_status='priced', estimated_cost_usd=.01, billed_cost_eur=.02),
            TokenUsage(user_id=user.id, conversation_id=cid, agent_slug=agent.slug, model='fixture', input_tokens=2000, output_tokens=50,
                       total_tokens=2050, cost_status='unpriced', estimated_cost_usd=None),
        ])
        await db.commit()
    endpoint = f'/api/coding/conversations/{cid}/usage'
    assert (await client.get(endpoint, headers=other_headers)).status_code == 404
    response = await client.get(endpoint, headers=auth_headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data['summary']['cache_share_pct'] == 90
    assert data['summary']['reported_calls'] == 1 and data['summary']['unreported_calls'] == 1
    assert len(data['recent_calls']) == 2
    for field in ('provider_cost_usd', 'billed_cost_eur', 'credits', 'unpriced_calls'):
        assert field not in data['summary'] and field not in data['by_model'][0]
    for field in ('provider_cost_usd', 'billed_cost_eur', 'cost_status', 'cost_source'):
        assert field not in data['recent_calls'][0]
    async with session_factory() as db:
        actor = await db.get(User, user.id)
        actor.is_platform_staff = True
        await db.commit()
    staff = (await client.get(endpoint, headers=auth_headers)).json()
    assert staff['summary']['provider_cost_usd'] == .01


async def test_empty_usage_is_unknown_instead_of_zero_hit_rate(client, auth_headers, coding_env):
    _, cid, _, _, _ = coding_env
    data = (await client.get(f'/api/coding/conversations/{cid}/usage', headers=auth_headers)).json()
    assert data['summary']['calls'] == 0
    assert data['summary']['cache_share_pct'] is None and 'credits' not in data['summary']
