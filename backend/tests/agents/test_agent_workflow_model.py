import pytest


@pytest.mark.asyncio
async def test_new_workflow_defaults_to_unpublished_with_nullable_live_fields(session_factory):
    from app.models import AgentWorkflow

    async with session_factory() as session:
        row = AgentWorkflow(slug="main")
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
    from app.models import AgentWorkflow, AgentWorkflowVersion
    from app.core.tenant_context import get_current_tenant

    async with session_factory() as session:
        row = AgentWorkflow(
            slug="main",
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


@pytest.mark.asyncio
async def test_a_workflow_can_be_assigned_to_several_agents(session_factory):
    from app.models import AgentSettings, AgentWorkflow

    async with session_factory() as session:
        session.add(AgentSettings(slug="multi-agent-a", name="A", agent_type="standard"))
        session.add(AgentSettings(slug="multi-agent-b", name="B", agent_type="standard"))
        session.add(AgentWorkflow(slug="shared", assigned_agent_slugs=["multi-agent-a", "multi-agent-b"]))
        await session.commit()

    async with session_factory() as session:
        from sqlalchemy import select
        row = (await session.scalars(select(AgentWorkflow).where(AgentWorkflow.slug == "shared"))).one()
        assert set(row.assigned_agent_slugs) == {"multi-agent-a", "multi-agent-b"}


@pytest.mark.asyncio
async def test_duplicate_slug_in_tenant_is_rejected(session_factory):
    from sqlalchemy.exc import IntegrityError
    from app.models import AgentWorkflow

    async with session_factory() as session:
        session.add(AgentWorkflow(slug="offboarding"))
        await session.commit()

    async with session_factory() as session:
        session.add(AgentWorkflow(slug="offboarding"))
        with pytest.raises(IntegrityError):
            await session.commit()
