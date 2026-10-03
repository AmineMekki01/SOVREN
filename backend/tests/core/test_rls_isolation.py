"""Postgres-only tests for tenant isolation: composite uniqueness and RLS."""
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

pytestmark = pytest.mark.pg


async def test_same_slug_across_tenants(pg_session_factory):
    """Two tenants can each own an agent with the same slug."""
    from app.models.tenant import Tenant
    from app.models.agent_settings import AgentSettings
    async with pg_session_factory() as s:
        a, b = Tenant(slug="a", name="A"), Tenant(slug="b", name="B")
        s.add_all([a, b])
        await s.flush()
        s.add(AgentSettings(slug="hr", tenant_id=a.id))
        s.add(AgentSettings(slug="hr", tenant_id=b.id))
        await s.commit()


async def _seed_two_tenants(pg_engine):
    """Create tenants a and b, each with one user. Returns (tid_a, tid_b, uid_a, uid_b)."""
    tid_a, tid_b = uuid.uuid4(), uuid.uuid4()
    uid_a, uid_b = uuid.uuid4(), uuid.uuid4()
    async with pg_engine.begin() as conn:
        for tid, slug in [(tid_a, "a"), (tid_b, "b")]:
            await conn.execute(text("INSERT INTO tenants(id,slug,name) VALUES (:i,:s,:s)"), {"i": tid, "s": slug})
        for uid, tid, slug in [(uid_a, tid_a, "a"), (uid_b, tid_b, "b")]:
            await conn.execute(text(
                "INSERT INTO users(id,email,password_hash,tenant_id,role) "
                "VALUES (:u, :e, 'x', :t, 'user')"
            ), {"u": uid, "e": f"user@{slug}.test", "t": tid})
    return tid_a, tid_b, uid_a, uid_b


async def test_rls_blocks_cross_tenant_read(pg_engine):
    """As app_rls scoped to tenant B, tenant A's rows are invisible."""
    tid_a, tid_b, uid_a, _ = await _seed_two_tenants(pg_engine)
    async with pg_engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO conversations(id,user_id,tenant_id) VALUES (gen_random_uuid(), :u, :t)"
        ), {"u": uid_a, "t": tid_a})
    async with pg_engine.connect() as conn:
        await conn.execute(text("SET ROLE app_rls"))
        await conn.execute(text("SELECT set_config('app.tenant_id', :t, false)"), {"t": str(tid_b)})
        count = (await conn.execute(text("SELECT count(*) FROM conversations"))).scalar()
        assert count == 0


async def test_rls_allows_own_tenant_read(pg_engine):
    """As app_rls scoped to tenant A, tenant A's own rows are visible."""
    tid_a, _, uid_a, _ = await _seed_two_tenants(pg_engine)
    async with pg_engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO conversations(id,user_id,tenant_id) VALUES (gen_random_uuid(), :u, :t)"
        ), {"u": uid_a, "t": tid_a})
    async with pg_engine.connect() as conn:
        await conn.execute(text("SET ROLE app_rls"))
        await conn.execute(text("SELECT set_config('app.tenant_id', :t, false)"), {"t": str(tid_a)})
        count = (await conn.execute(text("SELECT count(*) FROM conversations"))).scalar()
        assert count == 1


async def test_rls_rejects_cross_tenant_write(pg_engine):
    """WITH CHECK rejects an INSERT that stamps another tenant's id."""
    tid_a, tid_b, uid_a, _ = await _seed_two_tenants(pg_engine)
    async with pg_engine.connect() as conn:
        await conn.execute(text("SET ROLE app_rls"))
        await conn.execute(text("SELECT set_config('app.tenant_id', :t, false)"), {"t": str(tid_a)})
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO conversations(id,user_id,tenant_id) VALUES (gen_random_uuid(), :u, :b)"
            ), {"u": uid_a, "b": str(tid_b)})
            await conn.commit()


async def test_tenant_sso_config_is_rls_protected(pg_engine):
    """tenant_sso_config stores each tenant's encrypted OAuth client secret.
    The other tests in this file all use `conversations` as a generic
    stand-in table -- that alone would never catch a genuinely tenant-owned
    table being left out of RLS_TABLES, which is exactly what happened here.
    This test targets the table itself."""
    tid_a, tid_b, _, _ = await _seed_two_tenants(pg_engine)
    async with pg_engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO tenant_sso_config(id, tenant_id, provider_name, client_id, issuer_url, enabled) "
            "VALUES (gen_random_uuid(), :t, 'okta', 'abc', 'https://idp.example.com', true)"
        ), {"t": tid_a})

    async with pg_engine.connect() as conn:
        await conn.execute(text("SET ROLE app_rls"))
        await conn.execute(text("SELECT set_config('app.tenant_id', :t, false)"), {"t": str(tid_b)})
        count = (await conn.execute(text("SELECT count(*) FROM tenant_sso_config"))).scalar()
        assert count == 0

    async with pg_engine.connect() as conn:
        await conn.execute(text("SET ROLE app_rls"))
        await conn.execute(text("SELECT set_config('app.tenant_id', :t, false)"), {"t": str(tid_a)})
        count = (await conn.execute(text("SELECT count(*) FROM tenant_sso_config"))).scalar()
    assert count == 1


async def test_notification_delivery_tables_are_rls_protected(pg_engine):
    tid_a, tid_b, uid_a, _ = await _seed_two_tenants(pg_engine)
    async with pg_engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO notification_batches(id, tenant_id, audience, type, recipient_count) "
            "VALUES (gen_random_uuid(), :tid, 'user', 'announcement', 1)"
        ), {"tid": tid_a})
        await conn.execute(text(
            "INSERT INTO notification_preferences(id, tenant_id, user_id) "
            "VALUES (gen_random_uuid(), :tid, :uid)"
        ), {"tid": tid_a, "uid": uid_a})
        await conn.execute(text(
            "INSERT INTO notifications(id, tenant_id, user_id, type, title, body) "
            "VALUES (gen_random_uuid(), :tid, :uid, 'announcement', 'title', 'body')"
        ), {"tid": tid_a, "uid": uid_a})
        await conn.execute(text(
            "INSERT INTO notification_email_deliveries(id, tenant_id, user_id, notification_id) "
            "SELECT gen_random_uuid(), :tid, :uid, id FROM notifications WHERE tenant_id = :tid"
        ), {"tid": tid_a, "uid": uid_a})

    for tenant_id, expected in ((tid_b, 0), (tid_a, 1)):
        async with pg_engine.connect() as conn:
            await conn.execute(text("SET ROLE app_rls"))
            await conn.execute(text("SELECT set_config('app.tenant_id', :tid, false)"), {"tid": str(tenant_id)})
            for table in ("notification_batches", "notification_preferences", "notification_email_deliveries"):
                assert (await conn.execute(text(f"SELECT count(*) FROM {table}"))).scalar() == expected


async def test_customer_llm_connections_are_rls_protected(pg_engine):
    """Customer endpoints and model IDs must remain invisible across tenants."""
    tid_a, tid_b, _, _ = await _seed_two_tenants(pg_engine)
    connection_id, model_id = uuid.uuid4(), uuid.uuid4()
    async with pg_engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO llm_connections(id, tenant_id, name, base_url, api_key_encrypted) "
            "VALUES (:id, :tenant, 'private-model', 'https://models.example.com/v1', 'encrypted')"
        ), {"id": connection_id, "tenant": tid_a})
        await conn.execute(text(
            "INSERT INTO llm_connection_models(id, tenant_id, connection_id, external_model_id, label) "
            "VALUES (:id, :tenant, :connection, 'qwen-local', 'Qwen Local')"
        ), {"id": model_id, "tenant": tid_a, "connection": connection_id})

    async with pg_engine.connect() as conn:
        await conn.execute(text("SET ROLE app_rls"))
        await conn.execute(text("SELECT set_config('app.tenant_id', :tenant, false)"), {"tenant": str(tid_b)})
        assert (await conn.execute(text("SELECT count(*) FROM llm_connections"))).scalar() == 0
        assert (await conn.execute(text("SELECT count(*) FROM llm_connection_models"))).scalar() == 0

    async with pg_engine.connect() as conn:
        await conn.execute(text("SET ROLE app_rls"))
        await conn.execute(text("SELECT set_config('app.tenant_id', :tenant, false)"), {"tenant": str(tid_a)})
        assert (await conn.execute(text("SELECT count(*) FROM llm_connections"))).scalar() == 1
        assert (await conn.execute(text("SELECT count(*) FROM llm_connection_models"))).scalar() == 1


async def test_customer_model_cannot_reference_another_tenants_connection(pg_engine):
    """The composite FK prevents cross-tenant links even outside RLS-scoped code."""
    tid_a, tid_b, _, _ = await _seed_two_tenants(pg_engine)
    connection_id = uuid.uuid4()
    async with pg_engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO llm_connections(id, tenant_id, name, base_url, api_key_encrypted) "
            "VALUES (:id, :tenant, 'private-model', 'https://models.example.com/v1', 'encrypted')"
        ), {"id": connection_id, "tenant": tid_a})
        with pytest.raises(IntegrityError):
            async with conn.begin_nested():
                await conn.execute(text(
                    "INSERT INTO llm_connection_models"
                    "(id, tenant_id, connection_id, external_model_id, label) "
                    "VALUES (gen_random_uuid(), :tenant, :connection, 'model', 'Model')"
                ), {"tenant": tid_b, "connection": connection_id})


async def test_unscoped_query_sees_nothing(pg_engine):
    """With no app.tenant_id set, app_rls sees zero rows (fail-closed)."""
    tid_a, _, uid_a, _ = await _seed_two_tenants(pg_engine)
    async with pg_engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO conversations(id,user_id,tenant_id) VALUES (gen_random_uuid(), :u, :t)"
        ), {"u": uid_a, "t": tid_a})
    async with pg_engine.connect() as conn:
        await conn.execute(text("SET ROLE app_rls"))
        count = (await conn.execute(text("SELECT count(*) FROM conversations"))).scalar()
        assert count == 0


async def test_get_tenant_credit_plan_is_rls_protected(pg_engine, pg_session_factory, monkeypatch):
    """get_tenant_credit_plan (chat/services/credits.py) used to open a raw,
    unscoped session (async_session_factory directly) -- no RLS backstop if
    the tenant_id argument it's called with were ever wrong, only whatever
    manual WHERE clause the code happened to write. It now goes through
    tenant_scoped_session, so a lookup for tenant B's plan while request
    context is set to tenant A returns nothing, regardless of which
    tenant_id the caller passed in."""
    from app.core.tenant_context import reset_current_tenant, set_current_tenant
    from app.domains.chat.services.credits import get_tenant_credit_plan

    tid_a, tid_b, _, _ = await _seed_two_tenants(pg_engine)
    async with pg_engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO tenant_credit_plans(id, tenant_id, monthly_credits) "
            "VALUES (gen_random_uuid(), :t, 1000)"
        ), {"t": tid_b})

    monkeypatch.setattr("app.db.session.async_session_factory", pg_session_factory)
    token = set_current_tenant(tid_a)
    try:
        plan = await get_tenant_credit_plan(tid_b)
    finally:
        reset_current_tenant(token)
    assert plan is None


async def test_scoping_survives_a_commit(pg_engine, pg_session_factory, monkeypatch):
    """A handler that commits mid-request keeps its tenant scope afterwards.

    SET LOCAL ROLE and set_config(..., true) are transaction-scoped, so a
    session that applied them once at open lost them on the first commit and
    ran the rest of the request as the connection's login role -- which owns
    the tables and, in the compose/dev setup, bypasses RLS outright. Dozens of
    handlers commit and then keep querying, so this is the shape that matters,
    not the single-transaction case the tests above cover.
    """
    from app.core.tenant_context import reset_current_tenant, set_current_tenant
    from app.db.session import tenant_scoped_session

    tid_a, _, _, _ = await _seed_two_tenants(pg_engine)

    monkeypatch.setattr("app.db.session.async_session_factory", pg_session_factory)
    token = set_current_tenant(tid_a)
    try:
        async with tenant_scoped_session() as s:
            assert await s.scalar(text("SELECT count(*) FROM users")) == 1
            await s.commit()
            assert await s.scalar(text("SELECT count(*) FROM users")) == 1
    finally:
        reset_current_tenant(token)


async def test_agent_graph_is_built_per_tenant(pg_engine, pg_session_factory, monkeypatch):
    """Two tenants that each own an agent with the same slug get their own
    registry, not one shared dict in which the later row wins.

    AgentRuntime used to load every tenant's agent_settings through an
    unscoped session into a single dict keyed by slug alone. Slugs are only
    unique per tenant (uq_agent_settings_tenant_slug), so Acme's "support" and
    Guild Labs' "support" collided: one silently replaced the other for both
    tenants, and any user could name a slug belonging to a tenant that was not
    theirs.
    """
    from app.core.tenant_context import reset_current_tenant, set_current_tenant
    from app.domains.agents.runtime.loader import AgentRuntime

    tid_a, tid_b, _, _ = await _seed_two_tenants(pg_engine)
    async with pg_engine.begin() as conn:
        for tid, prompt in [(tid_a, "I am tenant A's support."), (tid_b, "I am tenant B's support.")]:
            await conn.execute(text(
                "INSERT INTO agent_settings(id, tenant_id, slug, name, system_prompt) "
                "VALUES (gen_random_uuid(), :t, 'support', 'Support', :p)"
            ), {"t": tid, "p": prompt})

    monkeypatch.setattr("app.db.session.async_session_factory", pg_session_factory)
    runtime = AgentRuntime()

    prompts = {}
    for tid in (tid_a, tid_b):
        token = set_current_tenant(tid)
        try:
            registry, _ = await runtime.for_tenant()
        finally:
            reset_current_tenant(token)
        prompts[tid] = registry["support"].system_prompt

    assert prompts[tid_a] == "I am tenant A's support."
    assert prompts[tid_b] == "I am tenant B's support."
