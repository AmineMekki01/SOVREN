"""Tests for the Jira ticket-create action endpoint's request validation."""

import pytest

pytestmark = pytest.mark.asyncio


async def test_create_jira_ticket_rejects_a_summary_over_255_chars(client, auth_headers):
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    res = await client.post(
        f"/api/chat/{convo['id']}/actions/jira-create",
        headers=auth_headers,
        json={"summary": "a" * 256, "description": "A normal description"},
    )
    assert res.status_code == 422


async def test_create_jira_ticket_rejects_a_description_over_10000_chars(client, auth_headers):
    convo = (await client.post("/api/conversations", headers=auth_headers)).json()

    res = await client.post(
        f"/api/chat/{convo['id']}/actions/jira-create",
        headers=auth_headers,
        json={"summary": "Normal summary", "description": "a" * 10_001},
    )
    assert res.status_code == 422
