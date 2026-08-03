import uuid

import pytest


@pytest.mark.asyncio
async def test_new_workflow_defaults_to_unpublished_with_nullable_live_fields(session_factory):
    from app.models import AgentSettings, AgentWorkflow

    async with session_factory() as session:
        session.add(AgentSettings(slug="wf-model-agent", name="Agent", agent_type="standard"))
        await session.commit()

        row = AgentWorkflow(owner_agent_slug="wf-model-agent", slug="main")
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
async def test_agent_can_have_two_workflows_with_different_slugs(session_factory):
    from app.models import AgentSettings, AgentWorkflow

    async with session_factory() as session:
        session.add(AgentSettings(slug="multi-agent", name="Multi", agent_type="standard"))
        session.add(AgentWorkflow(owner_agent_slug="multi-agent", slug="offboarding"))
        session.add(AgentWorkflow(owner_agent_slug="multi-agent", slug="onboarding"))
        await session.commit()

    async with session_factory() as session:
        from sqlalchemy import select
        rows = (await session.scalars(
            select(AgentWorkflow).where(AgentWorkflow.owner_agent_slug == "multi-agent")
        )).all()
        assert {r.slug for r in rows} == {"offboarding", "onboarding"}


@pytest.mark.asyncio
async def test_duplicate_slug_on_same_agent_is_rejected(session_factory):
    from sqlalchemy.exc import IntegrityError
    from app.models import AgentSettings, AgentWorkflow

    async with session_factory() as session:
        session.add(AgentSettings(slug="dup-agent", name="Dup", agent_type="standard"))
        session.add(AgentWorkflow(owner_agent_slug="dup-agent", slug="offboarding"))
        await session.commit()

    async with session_factory() as session:
        session.add(AgentWorkflow(owner_agent_slug="dup-agent", slug="offboarding"))
        with pytest.raises(IntegrityError):
            await session.commit()
