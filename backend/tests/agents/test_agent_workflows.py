import pytest


_INPUT_NODE = {"id": "input", "type": "input", "input_config": {"fields": [{"name": "query"}]}}
_OUTPUT_NODE = {
    "id": "output", "type": "output",
    "output_config": {"source": "step_1.result"},
}

WORKFLOW_BODY = {
    "name": "Research then summarize",
    "description": "test workflow",
    "enabled": False,
    "definition": {
        "nodes": [
            _INPUT_NODE,
            {"id": "step_1", "agent_slug": "helper", "output_var": "result",
             "inputs": [{"name": "query", "source": "input.query"}],
             "outputs": [{"name": "result"}]},
            _OUTPUT_NODE,
        ],
        "edges": [{"id": "e1", "source": "step_1", "target": "output"}],
    },
}


@pytest.fixture
async def helper_agent(session_factory):
    from app.models import AgentSettings

    async with session_factory() as session:
        session.add(AgentSettings(slug="helper", name="Helper", agent_type="standard"))
        await session.commit()
    return "helper"


@pytest.fixture
async def owner_agent(session_factory):
    from app.models import AgentSettings

    async with session_factory() as session:
        session.add(AgentSettings(slug="owner-agent", name="Owner", agent_type="standard"))
        await session.commit()
    return "owner-agent"


async def _draft(client, admin_headers, slug, body=WORKFLOW_BODY, workflow_slug="main"):
    return await client.post(f"/api/admin/agents/{slug}/workflows/{workflow_slug}/draft", headers=admin_headers, json=body)


async def _publish(client, admin_headers, slug, notes=None, workflow_slug="main"):
    return await client.post(
        f"/api/admin/agents/{slug}/workflows/{workflow_slug}/publish", headers=admin_headers, json={"notes": notes},
    )


@pytest.mark.asyncio
async def test_get_workflow_404s_when_none_exists(client, admin_headers, owner_agent, helper_agent):
    r = await client.get(f"/api/admin/agents/{owner_agent}/workflows/main", headers=admin_headers)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_list_workflows_is_empty_for_a_fresh_agent(client, admin_headers, owner_agent):
    r = await client.get(f"/api/admin/agents/{owner_agent}/workflows", headers=admin_headers)
    assert r.status_code == 200
    assert r.json() == []


@pytest.mark.asyncio
async def test_an_agent_can_have_two_workflows(client, admin_headers, owner_agent, helper_agent):
    r1 = await client.post(
        f"/api/admin/agents/{owner_agent}/workflows/offboarding/draft",
        headers=admin_headers, json=WORKFLOW_BODY,
    )
    r2 = await client.post(
        f"/api/admin/agents/{owner_agent}/workflows/onboarding/draft",
        headers=admin_headers, json=WORKFLOW_BODY,
    )
    assert r1.status_code == 200
    assert r2.status_code == 200

    listing = await client.get(f"/api/admin/agents/{owner_agent}/workflows", headers=admin_headers)
    slugs = {row["slug"] for row in listing.json()}
    assert slugs == {"offboarding", "onboarding"}


@pytest.mark.asyncio
async def test_get_single_workflow_404s_when_missing(client, admin_headers, owner_agent):
    r = await client.get(f"/api/admin/agents/{owner_agent}/workflows/does-not-exist", headers=admin_headers)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_max_workflows_per_agent_is_enforced(client, admin_headers, owner_agent, helper_agent):
    from app.domains.agents.workflow_validation import MAX_WORKFLOWS_PER_AGENT

    for i in range(MAX_WORKFLOWS_PER_AGENT):
        r = await client.post(
            f"/api/admin/agents/{owner_agent}/workflows/wf-{i}/draft",
            headers=admin_headers, json=WORKFLOW_BODY,
        )
        assert r.status_code == 200

    r = await client.post(
        f"/api/admin/agents/{owner_agent}/workflows/one-too-many/draft",
        headers=admin_headers, json=WORKFLOW_BODY,
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_draft_save_does_not_touch_live_fields(client, admin_headers, owner_agent, helper_agent):
    r = await _draft(client, admin_headers, owner_agent)
    assert r.status_code == 200
    body = r.json()
    assert body["name"] is None  # not published yet
    assert body["definition"] is None
    assert body["draft_definition"]["name"] == "Research then summarize"
    assert body["is_published"] is False


@pytest.mark.asyncio
async def test_publish_applies_the_draft_and_creates_a_version(client, admin_headers, owner_agent, helper_agent):
    await _draft(client, admin_headers, owner_agent)
    r = await _publish(client, admin_headers, owner_agent, notes="first publish")
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "Research then summarize"
    assert body["is_published"] is True
    assert body["draft_definition"] is None

    versions = await client.get(f"/api/admin/agents/{owner_agent}/workflows/main/versions", headers=admin_headers)
    assert versions.status_code == 200
    assert len(versions.json()) == 1


@pytest.mark.asyncio
async def test_publish_with_no_draft_and_no_prior_live_definition_is_rejected(client, admin_headers, owner_agent):
    r = await _publish(client, admin_headers, owner_agent)
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_second_publish_archives_the_first_live_state(client, admin_headers, owner_agent, helper_agent):
    await _draft(client, admin_headers, owner_agent)
    await _publish(client, admin_headers, owner_agent)

    renamed = {**WORKFLOW_BODY, "name": "Renamed"}
    await _draft(client, admin_headers, owner_agent, renamed)
    r = await _publish(client, admin_headers, owner_agent)
    assert r.status_code == 200
    assert r.json()["name"] == "Renamed"

    versions = await client.get(f"/api/admin/agents/{owner_agent}/workflows/main/versions", headers=admin_headers)
    assert len(versions.json()) == 2


@pytest.mark.asyncio
async def test_discard_draft_clears_only_the_draft(client, admin_headers, owner_agent, helper_agent):
    await _draft(client, admin_headers, owner_agent)
    await _publish(client, admin_headers, owner_agent)

    renamed = {**WORKFLOW_BODY, "name": "Renamed"}
    await _draft(client, admin_headers, owner_agent, renamed)

    r = await client.post(f"/api/admin/agents/{owner_agent}/workflows/main/discard-draft", headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["draft_definition"] is None
    assert r.json()["name"] == "Research then summarize"  # unchanged live value


@pytest.mark.asyncio
async def test_restore_applies_target_snapshot_and_archives_current_state(client, admin_headers, owner_agent, helper_agent):
    await _draft(client, admin_headers, owner_agent)
    first_publish = await _publish(client, admin_headers, owner_agent)
    first_version_id = (await client.get(
        f"/api/admin/agents/{owner_agent}/workflows/main/versions", headers=admin_headers,
    )).json()[0]["id"]

    renamed = {**WORKFLOW_BODY, "name": "Renamed"}
    await _draft(client, admin_headers, owner_agent, renamed)
    await _publish(client, admin_headers, owner_agent)

    r = await client.post(
        f"/api/admin/agents/{owner_agent}/workflows/main/restore/{first_version_id}", headers=admin_headers,
    )
    assert r.status_code == 200
    assert r.json()["name"] == "Research then summarize"

    versions = await client.get(f"/api/admin/agents/{owner_agent}/workflows/main/versions", headers=admin_headers)
    assert len(versions.json()) == 3  # 2 publishes + 1 restore archive


@pytest.mark.asyncio
async def test_delete_workflow(client, admin_headers, owner_agent, helper_agent):
    await _draft(client, admin_headers, owner_agent)
    await _publish(client, admin_headers, owner_agent)
    r = await client.delete(f"/api/admin/agents/{owner_agent}/workflows/main", headers=admin_headers)
    assert r.status_code == 204

    r = await client.get(f"/api/admin/agents/{owner_agent}/workflows/main", headers=admin_headers)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_delete_nonexistent_workflow_is_404(client, admin_headers, owner_agent):
    r = await client.delete(f"/api/admin/agents/{owner_agent}/workflows/main", headers=admin_headers)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_rejects_edge_to_unknown_node(client, admin_headers, owner_agent, helper_agent):
    body = {**WORKFLOW_BODY, "definition": {**WORKFLOW_BODY["definition"], "edges": [{"id": "e1", "source": "step_1", "target": "ghost"}]}}
    r = await _draft(client, admin_headers, owner_agent, body)
    assert r.status_code == 422
    assert "ghost" in r.json()["detail"]


@pytest.mark.asyncio
async def test_rejects_unknown_agent_slug(client, admin_headers, owner_agent):
    body = {**WORKFLOW_BODY, "definition": {**WORKFLOW_BODY["definition"], "nodes": [
        _INPUT_NODE, {"id": "step_1", "agent_slug": "does-not-exist", "output_var": "result"}, _OUTPUT_NODE,
    ]}}
    r = await _draft(client, admin_headers, owner_agent, body)
    assert r.status_code == 422
    assert "does-not-exist" in r.json()["detail"]


@pytest.mark.asyncio
async def test_rejects_a_cycle(client, admin_headers, owner_agent, helper_agent):
    nodes = [
        _INPUT_NODE,
        {"id": "a", "agent_slug": "helper", "output_var": "out"},
        {"id": "b", "agent_slug": "helper", "output_var": "out"},
        _OUTPUT_NODE,
    ]
    edges = [{"id": "e1", "source": "a", "target": "b"}, {"id": "e2", "source": "b", "target": "a"}]
    body = {**WORKFLOW_BODY, "definition": {**WORKFLOW_BODY["definition"], "nodes": nodes, "edges": edges}}
    r = await _draft(client, admin_headers, owner_agent, body)
    assert r.status_code == 422
    assert "cycle" in r.json()["detail"]


@pytest.mark.asyncio
async def test_rejects_over_node_cap(client, admin_headers, owner_agent, helper_agent):
    from app.domains.agents.workflow_validation import MAX_WORKFLOW_NODES

    nodes = [_INPUT_NODE] + [
        {"id": f"n{i}", "agent_slug": "helper", "output_var": "out"} for i in range(MAX_WORKFLOW_NODES + 1)
    ] + [_OUTPUT_NODE]
    body = {**WORKFLOW_BODY, "definition": {**WORKFLOW_BODY["definition"], "nodes": nodes, "edges": []}}
    r = await _draft(client, admin_headers, owner_agent, body)
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_rejects_enabling_on_non_standard_agent_type(client, admin_headers, session_factory, helper_agent):
    from app.models import AgentSettings

    async with session_factory() as session:
        session.add(AgentSettings(slug="dr-agent", name="DR", agent_type="deep_research"))
        await session.commit()

    body = {**WORKFLOW_BODY, "enabled": True}
    r = await _draft(client, admin_headers, "dr-agent", body)
    assert r.status_code == 422
    assert "standard" in r.json()["detail"]


@pytest.mark.asyncio
async def test_rejects_agent_type_change_while_workflow_enabled(client, admin_headers, owner_agent, helper_agent):
    body = {**WORKFLOW_BODY, "enabled": True}
    await _draft(client, admin_headers, owner_agent, body)
    r = await _publish(client, admin_headers, owner_agent)
    assert r.status_code == 200

    r = await client.put(f"/api/admin/agents/{owner_agent}", headers=admin_headers, json={"agent_type": "deep_research"})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_unauthenticated_is_rejected(client, owner_agent):
    r = await client.get(f"/api/admin/agents/{owner_agent}/workflows/main")
    assert r.status_code in (401, 403)


@pytest.mark.asyncio
async def test_workflow_is_tenant_isolated(client, admin_headers, owner_agent, helper_agent, session_factory):
    """A workflow belonging to another tenant must be neither visible nor
    editable -- defense-in-depth on top of RLS."""
    import uuid

    from app.models import AgentSettings, Tenant

    other_tenant_id = uuid.uuid4()
    async with session_factory() as session:
        session.add(Tenant(id=other_tenant_id, slug="other-wf-tenant", name="Other"))
        session.add(AgentSettings(tenant_id=other_tenant_id, slug="other-owner", name="Other Owner", agent_type="standard"))
        await session.commit()

    r = await client.get("/api/admin/agents/other-owner/workflows/main", headers=admin_headers)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_versions_are_tenant_isolated(client, admin_headers, owner_agent, helper_agent, session_factory):
    import uuid

    from app.models import AgentSettings, AgentWorkflow, AgentWorkflowVersion, Tenant

    await _draft(client, admin_headers, owner_agent)
    await _publish(client, admin_headers, owner_agent)

    other_tenant_id = uuid.uuid4()
    async with session_factory() as session:
        session.add(Tenant(id=other_tenant_id, slug="other-wf-tenant-2", name="Other"))
        session.add(AgentSettings(tenant_id=other_tenant_id, slug="other-owner-2", name="Other Owner", agent_type="standard"))
        other_wf = AgentWorkflow(tenant_id=other_tenant_id, owner_agent_slug="other-owner-2", slug="main", name="Other", enabled=False, definition={"input_schema": [], "nodes": [], "edges": [], "output": ""}, is_published=True)
        session.add(other_wf)
        await session.commit()
        await session.refresh(other_wf)
        session.add(AgentWorkflowVersion(tenant_id=other_tenant_id, agent_workflow_id=other_wf.id, version_number=1, definition={"name": "Other", "description": None, "enabled": False, "definition": {}}))
        await session.commit()

    r = await client.get(f"/api/admin/agents/{owner_agent}/workflows/main/versions", headers=admin_headers)
    assert r.status_code == 200
    assert len(r.json()) == 1  # only this tenant's own workflow's version


TEST_RUN_WORKFLOW_BODY = {
    "definition": {
        "nodes": [
            _INPUT_NODE,
            {"id": "step_1", "agent_slug": "helper", "output_var": "result",
             "inputs": [{"name": "query", "source": "input.query"}],
             "outputs": [{"name": "result"}]},
            _OUTPUT_NODE,
        ],
        "edges": [{"id": "e1", "source": "step_1", "target": "output"}],
    },
    "input": {"query": "hello"},
}


@pytest.mark.asyncio
async def test_test_run_executes_the_posted_definition_without_saving_anything(
    client, admin_headers, owner_agent, helper_agent, monkeypatch,
):
    from unittest.mock import AsyncMock

    async def fake_execute_workflow(workflow_def, user_message, registry, settings_map, input_values=None):
        from app.domains.agents.graph import WorkflowExecutionResult

        return WorkflowExecutionResult(
            status="completed", output="hello back", step_trace=[
                {"node_id": "step_1", "label": "step_1", "status": "ok", "prompt": "hi",
                 "output": "hello back", "reason": None, "duration_ms": 5.0},
            ],
        )

    monkeypatch.setattr(
        "app.domains.agents.routers.workflows._execute_workflow", AsyncMock(side_effect=fake_execute_workflow),
    )
    monkeypatch.setattr(
        "app.domains.agents.routers.workflows.build_graph_config",
        AsyncMock(return_value=({}, {}, {})),
    )

    r = await client.post(
        f"/api/admin/agents/{owner_agent}/workflows/main/test-run", headers=admin_headers, json=TEST_RUN_WORKFLOW_BODY,
    )
    assert r.status_code == 200
    body = r.json()
    assert body["output"] == "hello back"
    assert body["steps"][0]["status"] == "ok"
    assert body["steps"][0]["prompt"] == "hi"

    # Nothing was saved -- no draft, no live definition.
    row = await client.get(f"/api/admin/agents/{owner_agent}/workflows/main", headers=admin_headers)
    assert row.status_code == 404


@pytest.mark.asyncio
async def test_test_run_validates_the_posted_definition(client, admin_headers, owner_agent):
    bad_body = {**TEST_RUN_WORKFLOW_BODY, "definition": {
        **TEST_RUN_WORKFLOW_BODY["definition"],
        "nodes": [_INPUT_NODE, {"id": "step_1", "agent_slug": "does-not-exist", "output_var": "result"}, _OUTPUT_NODE],
    }}
    r = await client.post(
        f"/api/admin/agents/{owner_agent}/workflows/main/test-run", headers=admin_headers, json=bad_body,
    )
    assert r.status_code == 422
    assert "does-not-exist" in r.json()["detail"]


@pytest.mark.asyncio
async def test_get_workflow_migrates_a_never_resaved_legacy_definition(client, admin_headers, owner_agent, helper_agent, session_factory):
    """Test that a legacy workflow definition is migrated to the new format"""
    from app.models import AgentWorkflow

    legacy_definition = {
        "input_schema": [{"name": "employee_id", "description": "the numeric id"}],
        "nodes": [
            {"id": "a", "agent_slug": "helper", "output_var": "out"},
            {"id": "b", "agent_slug": "helper", "output_var": "out"},
        ],
        "edges": [],
        "output": "HR: {{a.out}}\n\nIT: {{b.out}}",
    }
    async with session_factory() as session:
        session.add(AgentWorkflow(
            owner_agent_slug=owner_agent, slug="legacy", name="Legacy",
            enabled=True, is_published=True, definition=legacy_definition,
        ))
        await session.commit()

    r = await client.get(f"/api/admin/agents/{owner_agent}/workflows/legacy", headers=admin_headers)
    assert r.status_code == 200
    definition = r.json()["definition"]

    node_ids = {n["id"] for n in definition["nodes"]}
    assert node_ids == {"input", "a", "b", "output_compose", "output"}
    input_node = next(n for n in definition["nodes"] if n["id"] == "input")
    assert input_node["input_config"]["fields"] == [{"name": "employee_id", "description": "the numeric id"}]
    output_node = next(n for n in definition["nodes"] if n["id"] == "output")
    assert output_node["output_config"]["source"] == "output_compose.result"
    compose_node = next(n for n in definition["nodes"] if n["id"] == "output_compose")
    path = compose_node["transform_config"]["outputs"][0]["path"]
    assert "not_null(a.out" in path
    assert "not_null(b.out" in path


@pytest.mark.asyncio
async def test_test_run_does_not_touch_last_run_fields(client, admin_headers, owner_agent, helper_agent, monkeypatch):
    from unittest.mock import AsyncMock

    async def fake_execute_workflow(workflow_def, user_message, registry, settings_map, input_values=None):
        from app.domains.agents.graph import WorkflowExecutionResult

        return WorkflowExecutionResult(
            status="completed", output="ok", step_trace=[
                {"node_id": "step_1", "label": "step_1", "status": "ok", "prompt": "p", "output": "ok",
                 "reason": None, "duration_ms": 1.0},
            ],
        )

    monkeypatch.setattr(
        "app.domains.agents.routers.workflows._execute_workflow", AsyncMock(side_effect=fake_execute_workflow),
    )
    monkeypatch.setattr(
        "app.domains.agents.routers.workflows.build_graph_config",
        AsyncMock(return_value=({}, {}, {})),
    )

    await _draft(client, admin_headers, owner_agent)
    await _publish(client, admin_headers, owner_agent)

    await client.post(
        f"/api/admin/agents/{owner_agent}/workflows/main/test-run", headers=admin_headers, json=TEST_RUN_WORKFLOW_BODY,
    )

    row = (await client.get(f"/api/admin/agents/{owner_agent}/workflows/main", headers=admin_headers)).json()
    assert row["last_run_at"] is None


ASK_USER_WORKFLOW_DEFINITION = {
    "nodes": [
        {"id": "input", "type": "input", "input_config": {"fields": []}},
        {
            "id": "ask_office", "type": "ask_user", "output_var": "output",
            "ask_user_config": {"question": "Which office?", "answer_type": "text"},
        },
        {"id": "output", "type": "output", "output_config": {"source": "ask_office.output"}},
    ],
    "edges": [
        {"id": "e1", "source": "input", "target": "ask_office"},
        {"id": "e2", "source": "ask_office", "target": "output"},
    ],
}


@pytest.mark.asyncio
async def test_test_run_pauses_on_an_ask_user_node_and_continue_completes_it(
    client, admin_headers, owner_agent,
):
    r = await client.post(
        f"/api/admin/agents/{owner_agent}/workflows/main/test-run", headers=admin_headers,
        json={"definition": ASK_USER_WORKFLOW_DEFINITION, "input": {}},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "paused"
    assert body["pending_question"]["question"] == "Which office?"
    assert body["continuation_token"]

    r2 = await client.post(
        f"/api/admin/agents/{owner_agent}/workflows/main/test-run/continue", headers=admin_headers,
        json={
            "continuation_token": body["continuation_token"], "answer": "Paris",
            "definition": ASK_USER_WORKFLOW_DEFINITION,
        },
    )
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["status"] == "completed"
    assert body2["output"] == "Paris"


@pytest.mark.asyncio
async def test_test_run_continue_rejects_a_garbage_token(client, admin_headers, owner_agent):
    r = await client.post(
        f"/api/admin/agents/{owner_agent}/workflows/main/test-run/continue", headers=admin_headers,
        json={"continuation_token": "not-a-real-token", "answer": "Paris", "definition": ASK_USER_WORKFLOW_DEFINITION},
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_test_run_is_rate_limited(client, admin_headers, owner_agent, helper_agent, monkeypatch):
    from unittest.mock import AsyncMock

    from app.core.config import settings as app_settings

    monkeypatch.setattr(app_settings, "rate_limit_expensive", "2/minute")

    async def fake_execute_workflow(workflow_def, user_message, registry, settings_map, input_values=None):
        from app.domains.agents.graph import WorkflowExecutionResult

        return WorkflowExecutionResult(status="completed", output="hello back", step_trace=[])

    monkeypatch.setattr(
        "app.domains.agents.routers.workflows._execute_workflow", AsyncMock(side_effect=fake_execute_workflow),
    )
    monkeypatch.setattr(
        "app.domains.agents.routers.workflows.build_graph_config",
        AsyncMock(return_value=({}, {}, {})),
    )

    for _ in range(2):
        r = await client.post(
            f"/api/admin/agents/{owner_agent}/workflows/main/test-run", headers=admin_headers, json=TEST_RUN_WORKFLOW_BODY,
        )
        assert r.status_code == 200

    r = await client.post(
        f"/api/admin/agents/{owner_agent}/workflows/main/test-run", headers=admin_headers, json=TEST_RUN_WORKFLOW_BODY,
    )
    assert r.status_code == 429


@pytest.mark.asyncio
async def test_test_run_continue_is_rate_limited(client, admin_headers, owner_agent, monkeypatch):
    from app.core.config import settings as app_settings

    monkeypatch.setattr(app_settings, "rate_limit_expensive", "2/minute")

    for _ in range(2):
        r = await client.post(
            f"/api/admin/agents/{owner_agent}/workflows/main/test-run/continue", headers=admin_headers,
            json={
                "continuation_token": "not-a-real-token", "answer": "Paris",
                "definition": ASK_USER_WORKFLOW_DEFINITION,
            },
        )
        assert r.status_code == 422  # rate limiter runs before the token is decoded, but request still counts

    r = await client.post(
        f"/api/admin/agents/{owner_agent}/workflows/main/test-run/continue", headers=admin_headers,
        json={"continuation_token": "not-a-real-token", "answer": "Paris", "definition": ASK_USER_WORKFLOW_DEFINITION},
    )
    assert r.status_code == 429


@pytest.mark.asyncio
async def test_test_run_blocked_when_tenant_credits_exhausted(
    client, admin_headers, owner_agent, session_factory, monkeypatch,
):
    """Workflow test-runs make real, billed LLM calls -- same root gap as
    the deep-research WS bypass fixed earlier: a tenant with credits
    exhausted (overage disabled) must not be able to keep running these
    through the editor, admin-only surface or not."""
    from unittest.mock import AsyncMock, patch

    from app.models import TenantCreditPlan
    from tests.conftest import DEFAULT_TEST_TENANT

    monkeypatch.setattr("app.domains.usage.services.token_tracker.tenant_scoped_session", session_factory)

    async with session_factory() as session:
        session.add(TenantCreditPlan(tenant_id=DEFAULT_TEST_TENANT, monthly_credits=0, overage_enabled=False))
        await session.commit()

    with patch("app.domains.agents.routers.workflows._execute_workflow", AsyncMock()) as mock_execute:
        r = await client.post(
            f"/api/admin/agents/{owner_agent}/workflows/main/test-run", headers=admin_headers, json=TEST_RUN_WORKFLOW_BODY,
        )

    assert r.status_code == 402
    mock_execute.assert_not_called()


@pytest.mark.asyncio
async def test_test_run_continue_blocked_when_tenant_credits_exhausted(
    client, admin_headers, owner_agent, session_factory, monkeypatch,
):
    from unittest.mock import AsyncMock, patch

    from app.core.security import create_workflow_test_run_continuation_token
    from app.models import TenantCreditPlan
    from tests.conftest import DEFAULT_TEST_TENANT

    monkeypatch.setattr("app.domains.usage.services.token_tracker.tenant_scoped_session", session_factory)

    async with session_factory() as session:
        session.add(TenantCreditPlan(tenant_id=DEFAULT_TEST_TENANT, monthly_credits=0, overage_enabled=False))
        await session.commit()

    token = create_workflow_test_run_continuation_token(
        variables={}, skipped_node_ids=[], paused_at_node_id="ask_office",
    )

    with patch("app.domains.agents.routers.workflows.resume_workflow_run", AsyncMock()) as mock_resume:
        r = await client.post(
            f"/api/admin/agents/{owner_agent}/workflows/main/test-run/continue", headers=admin_headers,
            json={"continuation_token": token, "answer": "Paris", "definition": ASK_USER_WORKFLOW_DEFINITION},
        )

    assert r.status_code == 402
    mock_resume.assert_not_called()
