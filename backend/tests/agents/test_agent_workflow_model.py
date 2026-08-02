import uuid

import pytest


@pytest.mark.asyncio
async def test_new_workflow_defaults_to_unpublished_with_nullable_live_fields(session_factory):
    from app.models import AgentSettings, AgentWorkflow

    async with session_factory() as session:
        session.add(AgentSettings(slug="wf-model-agent", name="Agent", agent_type="standard"))
        await session.commit()

        row = AgentWorkflow(owner_agent_slug="wf-model-agent")
        session.add(row)
        await session.commit()
        await session.refresh(row)

        assert row.name is None
        assert row.definition is None
        assert row.draft_definition is None
        assert row.is_published is False
        assert row.published_at is None
        assert row.published_version_id is None
        assert row.last_run_at is None
        assert row.last_run_skipped_steps is None


@pytest.mark.asyncio
async def test_workflow_version_snapshot_links_to_its_workflow(session_factory):
    from app.models import AgentSettings, AgentWorkflow, AgentWorkflowVersion
    from app.core.tenant_context import get_current_tenant

    async with session_factory() as session:
        session.add(AgentSettings(slug="wf-version-agent", name="Agent", agent_type="standard"))
        await session.commit()

        row = AgentWorkflow(
            owner_agent_slug="wf-version-agent",
            name="Live",
            enabled=True,
            definition={"input_schema": [], "nodes": [], "edges": [], "output": ""},
            is_published=True,
        )
        session.add(row)
        await session.commit()
        await session.refresh(row)

        version = AgentWorkflowVersion(
            tenant_id=get_current_tenant(),
            agent_workflow_id=row.id,
            version_number=1,
            definition={"name": "Live", "description": None, "enabled": True, "definition": row.definition},
            created_by="admin@example.com",
        )
        session.add(version)
        await session.commit()
        await session.refresh(version)

        assert version.version_number == 1
        assert version.definition["name"] == "Live"
        assert version.agent_workflow_id == row.id
