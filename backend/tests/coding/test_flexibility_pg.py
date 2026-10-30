"""Real database races and platform/tenant privilege boundaries."""
import asyncio
import uuid
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from app.domains.coding import service
from app.domains.coding.git_provider import binding_hash
from app.domains.coding.ownership import handoff
from app.models import AgentSettings, CodingWorkspace, Conversation, PersonalCodingRepository, Tenant, User

pytestmark = [pytest.mark.asyncio, pytest.mark.pg]


async def seed(factory):
    tenant, user, repo, first, second = [uuid.uuid4() for _ in range(5)]
    async with factory() as db:
        db.add(Tenant(id=tenant, slug='race-' + tenant.hex, name='Race fixture'))
        await db.flush()
        db.add(User(id=user, tenant_id=tenant, email='race@example.test', password_hash='fixture'))
        db.add(AgentSettings(tenant_id=tenant, slug='race-coder', name='Race', tools=['coding_workspace'],
                             agent_type='coding', is_published=True, visibility='all'))
        await db.flush()
        connection = PersonalCodingRepository(id=repo, tenant_id=tenant, user_id=user, name='Fixture',
                     config={'provider': 'github', 'repository': 'fixture/repo', 'default_branch': 'main'}, credentials_encrypted='fixture')
        db.add(connection)
        db.add_all([Conversation(id=id, tenant_id=tenant, user_id=user, entry_agent='race-coder') for id in (first, second)])
        await db.commit()
        return tenant, user, connection, first, second


def workspace(tenant, user, repo, conversation, kind='server'):
    return CodingWorkspace(id=uuid.uuid4(), tenant_id=tenant, user_id=user, personal_repository_id=repo.id,
           conversation_id=conversation, agent_slug='race-coder', repository='fixture/repo', base_branch='main',
           base_commit='a' * 40, working_branch='sovren/fixture', binding_hash=binding_hash(repo), status='ready', execution_kind=kind)


async def test_two_handoffs_cannot_both_claim_the_same_workspace(pg_session_factory, monkeypatch):
    tenant, user, repo, first, _ = await seed(pg_session_factory)
    row = workspace(tenant, user, repo, first)
    async with pg_session_factory() as db:
        db.add(row)
        await db.commit()
    monkeypatch.setattr(service, 'executor', AsyncMock(return_value={'jobs': []}))
    async def move():
        async with pg_session_factory() as db:
            actor = await db.get(User, user)
            return await handoff(db, actor, first, row.id, 1)
    results = await asyncio.gather(move(), move(), return_exceptions=True)
    assert sum(isinstance(result, dict) for result in results) == 1
    assert sum(isinstance(result, HTTPException) for result in results) == 1
    async with pg_session_factory() as db:
        current = await db.get(CodingWorkspace, row.id)
        assert current.ownership_generation == 2 and current.conversation_id != first


async def test_unique_local_writer_survives_concurrent_inserts(pg_session_factory):
    tenant, user, repo, first, second = await seed(pg_session_factory)
    async def claim(conversation):
        async with pg_session_factory() as db:
            db.add(workspace(tenant, user, repo, conversation, 'local'))
            await db.commit()
    results = await asyncio.gather(claim(first), claim(second), return_exceptions=True)
    assert sum(result is None for result in results) == 1
    assert sum(isinstance(result, IntegrityError) for result in results) == 1
    async with pg_session_factory() as db:
        assert len((await db.scalars(select(CodingWorkspace))).all()) == 1


async def test_tenant_role_can_read_but_cannot_change_platform_extension_catalogue(pg_engine):
    from app.db.rls import apply_statements
    async with pg_engine.begin() as connection:
        await connection.execute(text("INSERT INTO agent_extension_catalogue(slug,version,name,description,manifest,digest,enabled,created_by) VALUES ('fixture','1.0.0','Fixture','Description','{}','abc',true,'staff')"))
        # A later subset schema upgrade must not accidentally restore writes.
        for statement in apply_statements([]):
            await connection.execute(text(statement))
    async with pg_engine.begin() as connection:
        await connection.execute(text('SET LOCAL ROLE app_rls'))
        assert await connection.scalar(text('SELECT count(*) FROM agent_extension_catalogue')) == 1
    with pytest.raises(ProgrammingError):
        async with pg_engine.begin() as connection:
            await connection.execute(text('SET LOCAL ROLE app_rls'))
            await connection.execute(text('UPDATE agent_extension_catalogue SET enabled=false'))
