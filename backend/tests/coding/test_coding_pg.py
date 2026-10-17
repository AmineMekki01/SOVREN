"""Real PostgreSQL checks for private repository storage and schema installation."""
import importlib.util
from pathlib import Path
import uuid

import pytest
from sqlalchemy import inspect, text

pytestmark = [pytest.mark.asyncio, pytest.mark.pg]


async def test_personal_repository_rls_fails_closed_and_filters_tenants(pg_engine):
    tenant, other_tenant, user, repository = [uuid.uuid4() for _ in range(4)]
    async with pg_engine.begin() as conn:
        for tid, slug in [(tenant, 'coding-owner'), (other_tenant, 'coding-other')]:
            await conn.execute(text('INSERT INTO tenants(id,slug,name) VALUES (:id,:slug,:slug)'), {'id': tid, 'slug': slug})
        await conn.execute(text("INSERT INTO users(id,email,password_hash,tenant_id,role) VALUES (:id,'coding@example.test','x',:t,'user')"), {'id': user, 't': tenant})
        await conn.execute(text("""
            INSERT INTO personal_coding_repositories(id,tenant_id,user_id,name,config,credentials_encrypted,enabled)
            VALUES (:id,:t,:u,'Private','{}','encrypted',true)
        """), {'id': repository, 't': tenant, 'u': user})
    for scope, expected in [(None, 0), (other_tenant, 0), (tenant, 1)]:
        async with pg_engine.connect() as conn:
            await conn.execute(text('SET LOCAL ROLE app_rls'))
            if scope:
                await conn.execute(text("SELECT set_config('app.tenant_id',:t,true)"), {'t': str(scope)})
            assert await conn.scalar(text('SELECT count(*) FROM personal_coding_repositories')) == expected


async def test_initial_schema_installs_both_connection_scopes_and_rls(pg_engine):
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    path = Path(__file__).parents[2] / 'alembic/versions/0001_initial_schema.py'
    spec = importlib.util.spec_from_file_location('initial_coding_schema', path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    async with pg_engine.begin() as conn:
        # This fixture exclusively uses the isolated app_test database.
        await conn.execute(text('DROP SCHEMA public CASCADE'))
        await conn.execute(text('CREATE SCHEMA public'))

        def install(sync):
            with Operations.context(MigrationContext.configure(sync)):
                migration.upgrade()
            inspector = inspect(sync)
            for name in ('coding_workspaces', 'coding_project_repositories'):
                columns = {c['name']: c for c in inspector.get_columns(name)}
                assert columns['connector_id']['nullable']
                assert columns['personal_repository_id']['nullable']
                assert any('scope' in check['name'] for check in inspector.get_check_constraints(name))
            assert 'personal_coding_repositories' in inspector.get_table_names()
            assert {'request', 'claim_token_hash'} <= {c['name'] for c in inspector.get_columns('coding_operations')}
            assert 'execution_kind' in {c['name'] for c in inspector.get_columns('coding_workspaces')}

        await conn.run_sync(install)
        assert await conn.scalar(text("SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE relname='personal_coding_repositories'")) is True
