"""tenant_settings_cache: the per-tenant sovereignty_profile now read
alongside tracing_mode, and the new platform-wide internal-model cache used
by resolve_internal_model()."""
import uuid

import pytest
from sqlalchemy import select

from app.core.tenant_settings_cache import (
    DEFAULT_PLATFORM_RUNTIME,
    DEFAULT_RUNTIME,
    clear,
    get_platform_llm_runtime,
    get_tenant_runtime,
    invalidate_platform,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def _clear_cache():
    clear()
    yield
    clear()


async def test_unknown_tenant_falls_back_to_default_runtime(session_factory):
    async with session_factory() as session:
        runtime = await get_tenant_runtime(session, uuid.uuid4())
    assert runtime == DEFAULT_RUNTIME
    assert runtime.sovereignty_profile == "eu_sovereign"


async def test_tenant_runtime_reads_its_own_sovereignty_profile(session_factory):
    from app.models import LLMSettings, Tenant

    tenant_id = uuid.uuid4()
    async with session_factory() as session:
        session.add(Tenant(id=tenant_id, slug="frontier-test", name="Frontier Test"))
        session.add(LLMSettings(tenant_id=tenant_id, sovereignty_profile="frontier_eu_resident"))
        await session.commit()

    async with session_factory() as session:
        runtime = await get_tenant_runtime(session, tenant_id)
    assert runtime.sovereignty_profile == "frontier_eu_resident"


async def test_no_platform_row_falls_back_to_default(session_factory):
    async with session_factory() as session:
        runtime = await get_platform_llm_runtime(session)
    assert runtime == DEFAULT_PLATFORM_RUNTIME
    assert runtime.internal_model_frontier is None


async def test_platform_runtime_reads_configured_models(session_factory):
    from app.models import PlatformLLMSettings

    async with session_factory() as session:
        session.add(
            PlatformLLMSettings(
                internal_model_eu_sovereign="glm-5.2",
                internal_model_frontier="gpt-5.6-luna",
                vision_model_eu_sovereign="mistral-large-2512",
                vision_model_frontier="gpt-5.6-luna",
            )
        )
        await session.commit()

    async with session_factory() as session:
        runtime = await get_platform_llm_runtime(session)
    assert runtime.internal_model_eu_sovereign == "glm-5.2"
    assert runtime.internal_model_frontier == "gpt-5.6-luna"
    assert runtime.vision_model_eu_sovereign == "mistral-large-2512"
    assert runtime.vision_model_frontier == "gpt-5.6-luna"


async def test_platform_runtime_is_cached_until_invalidated(session_factory):
    from app.models import PlatformLLMSettings

    async with session_factory() as session:
        session.add(PlatformLLMSettings(internal_model_eu_sovereign="glm-5.2"))
        await session.commit()

    async with session_factory() as session:
        first = await get_platform_llm_runtime(session)
        row = (await session.execute(select(PlatformLLMSettings))).scalar_one()
        row.internal_model_eu_sovereign = "mistral-small-2603"
        await session.commit()
        stale = await get_platform_llm_runtime(session)

    assert first.internal_model_eu_sovereign == "glm-5.2"
    assert stale.internal_model_eu_sovereign == "glm-5.2"

    invalidate_platform()
    async with session_factory() as session:
        fresh = await get_platform_llm_runtime(session)
    assert fresh.internal_model_eu_sovereign == "mistral-small-2603"
