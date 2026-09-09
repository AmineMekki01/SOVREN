"""Platform-plane LLM settings: which models power internal/infra calls
(query routing, memory checks, reflection) and, separately, eval-run
judging. Platform-staff-only -- a customer's own admin must never see or
edit either."""
import pytest

from app.core.security import create_access_token
from app.core.tenant_settings_cache import clear as clear_settings_cache
from app.models.user import UserRole

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def _clear_cache():
    clear_settings_cache()
    yield
    clear_settings_cache()


@pytest.fixture
async def staff_headers(client, session_factory) -> dict[str, str]:
    from app.core.security import hash_password
    from app.models.user import User

    async with session_factory() as session:
        user = User(
            email="staff-llm@sovren.fr",
            password_hash=hash_password("password123"),
            role=UserRole.ADMIN,
            is_platform_staff=True,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)

    return {"Authorization": f"Bearer {create_access_token(user.id, user.role, user.tenant_id)}"}


async def test_customer_admin_cannot_read_platform_llm_settings(client, admin_headers):
    r = await client.get("/api/platform/llm-settings", headers=admin_headers)
    assert r.status_code == 403


async def test_unauthenticated_is_rejected(client):
    r = await client.get("/api/platform/llm-settings")
    assert r.status_code in (401, 403)


async def test_staff_gets_defaults_on_first_read(client, staff_headers):
    r = await client.get("/api/platform/llm-settings", headers=staff_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["internal_model_eu_sovereign"] == "mistral-large-2512"
    assert body["internal_model_frontier"] is None
    assert body["eval_judge_model_eu_sovereign"] == "mistral-small-2603"
    assert body["eval_judge_model_frontier"] is None
    assert body["vision_model_eu_sovereign"] == "mistral-large-2512"
    assert body["vision_model_frontier"] is None


async def test_staff_can_list_models_split_by_profile(client, staff_headers):
    r = await client.get("/api/platform/llm-settings/models", headers=staff_headers)
    assert r.status_code == 200
    body = r.json()
    assert any(m["name"] == "mistral-large-2512" for m in body["eu_sovereign"])
    assert all(m["name"] != "mistral-large-2512" for m in body["frontier"])


FULL_BODY = {
    "internal_model_eu_sovereign": "mistral-large-2512",
    "eval_judge_model_eu_sovereign": "mistral-small-2603",
    "vision_model_eu_sovereign": "mistral-large-2512",
}


async def test_staff_can_update_both_model_fields(client, staff_headers):
    r = await client.put(
        "/api/platform/llm-settings",
        headers=staff_headers,
        json={
            **FULL_BODY,
            "internal_model_eu_sovereign": "glm-5.2",
            "internal_model_frontier": "gpt-5.6-luna",
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["internal_model_eu_sovereign"] == "glm-5.2"
    assert body["internal_model_frontier"] == "gpt-5.6-luna"

    r2 = await client.get("/api/platform/llm-settings", headers=staff_headers)
    assert r2.json()["internal_model_eu_sovereign"] == "glm-5.2"
    assert r2.json()["internal_model_frontier"] == "gpt-5.6-luna"


async def test_frontier_model_rejected_in_the_eu_sovereign_slot(client, staff_headers):
    """The eu_sovereign field must actually hold an eu_sovereign model --
    otherwise a eu_sovereign tenant's internal calls could leak to a
    US-jurisdiction model."""
    r = await client.put(
        "/api/platform/llm-settings",
        headers=staff_headers,
        json={**FULL_BODY, "internal_model_eu_sovereign": "gpt-5.6-luna"},
    )
    assert r.status_code == 422


async def test_eu_sovereign_model_rejected_in_the_frontier_slot(client, staff_headers):
    r = await client.put(
        "/api/platform/llm-settings",
        headers=staff_headers,
        json={**FULL_BODY, "internal_model_eu_sovereign": "glm-5.2", "internal_model_frontier": "glm-5.2"},
    )
    assert r.status_code == 422


async def test_staff_can_update_eval_judge_model_independently_of_internal_model(client, staff_headers):
    """The whole point of splitting these into two settings: raising the
    internal model for routing quality must never silently raise eval cost,
    and vice versa -- so updating one must not touch the other."""
    r = await client.put(
        "/api/platform/llm-settings",
        headers=staff_headers,
        json={
            **FULL_BODY,
            "internal_model_eu_sovereign": "mistral-large-2512",
            "eval_judge_model_eu_sovereign": "glm-5.2",
            "eval_judge_model_frontier": "gpt-5.6-luna",
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["eval_judge_model_eu_sovereign"] == "glm-5.2"
    assert body["eval_judge_model_frontier"] == "gpt-5.6-luna"
    assert body["internal_model_eu_sovereign"] == "mistral-large-2512"
    assert body["internal_model_frontier"] is None


async def test_frontier_model_rejected_in_the_eval_judge_eu_sovereign_slot(client, staff_headers):
    """Same guard as the internal-model pair: the eval judge sees real
    question/answer/context data, so it must not bypass a tenant's own
    sovereignty commitment."""
    r = await client.put(
        "/api/platform/llm-settings",
        headers=staff_headers,
        json={**FULL_BODY, "eval_judge_model_eu_sovereign": "gpt-5.6-luna"},
    )
    assert r.status_code == 422


async def test_eu_sovereign_model_rejected_in_the_eval_judge_frontier_slot(client, staff_headers):
    r = await client.put(
        "/api/platform/llm-settings",
        headers=staff_headers,
        json={**FULL_BODY, "eval_judge_model_frontier": "glm-5.2"},
    )
    assert r.status_code == 422


async def test_staff_can_update_vision_model_independently(client, staff_headers):
    """The vision model is a third independent setting: changing it must not
    touch the internal or eval-judge models."""
    r = await client.put(
        "/api/platform/llm-settings",
        headers=staff_headers,
        json={
            **FULL_BODY,
            "vision_model_eu_sovereign": "glm-5.2",
            "vision_model_frontier": "gpt-5.6-luna",
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["vision_model_eu_sovereign"] == "glm-5.2"
    assert body["vision_model_frontier"] == "gpt-5.6-luna"
    assert body["internal_model_eu_sovereign"] == "mistral-large-2512"
    assert body["internal_model_frontier"] is None
    assert body["eval_judge_model_eu_sovereign"] == "mistral-small-2603"
    assert body["eval_judge_model_frontier"] is None


async def test_frontier_model_rejected_in_the_vision_eu_sovereign_slot(client, staff_headers):
    r = await client.put(
        "/api/platform/llm-settings",
        headers=staff_headers,
        json={**FULL_BODY, "vision_model_eu_sovereign": "gpt-5.6-luna"},
    )
    assert r.status_code == 422


async def test_customer_admin_cannot_update_platform_llm_settings(client, admin_headers):
    r = await client.put(
        "/api/platform/llm-settings",
        headers=admin_headers,
        json=FULL_BODY,
    )
    assert r.status_code == 403
