import uuid

import pytest
from sqlalchemy import select


@pytest.mark.asyncio
@pytest.mark.parametrize("api_key", [None, "   "])
async def test_customer_endpoint_requires_api_key(client, admin_headers, api_key):
    body = {"name": "Customer model", "base_url": "https://models.example.com/v1"}
    if api_key is not None:
        body["api_key"] = api_key

    response = await client.post("/api/admin/llm-connections", headers=admin_headers, json=body)

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_tenant_admin_can_register_customer_model(client, admin_headers, monkeypatch, session_factory):
    from app.domains.settings.routers import llm_connections
    from app.models import LLMConnection

    async def accept_url(url: str) -> str:
        return url.rstrip("/")

    monkeypatch.setattr(llm_connections, "validate_endpoint", accept_url)
    monkeypatch.setattr(llm_connections, "_fetch_models", lambda *_: _models())

    created = await client.post(
        "/api/admin/llm-connections",
        headers=admin_headers,
        json={"name": "Private Qwen", "base_url": "https://models.example.com/v1/", "api_key": "secret-token"},
    )
    assert created.status_code == 201, created.text
    connection = created.json()
    assert connection["base_url"] == "https://models.example.com/v1"
    assert connection["has_api_key"] is True
    assert "secret-token" not in created.text

    async with session_factory() as db:
        saved = await db.scalar(select(LLMConnection).where(LLMConnection.id == uuid.UUID(connection["id"])))
        assert saved is not None
        assert saved.api_key_encrypted != "secret-token"

    added = await client.post(
        f"/api/admin/llm-connections/{connection['id']}/models",
        headers=admin_headers,
        json={"external_model_id": "qwen-local", "label": "Qwen Local", "context_window": 65536},
    )
    assert added.status_code == 201, added.text

    available = await client.get("/api/admin/agents/models", headers=admin_headers)
    assert available.status_code == 200, available.text
    model_option = next(item for item in available.json() if item["name"] == f"local:{added.json()['id']}")
    assert model_option["label"] == "Qwen Local"
    assert model_option["context_window"] == 65536
    assert model_option["cost_estimate"] is None

    listed = await client.get("/api/admin/llm-connections", headers=admin_headers)
    assert listed.status_code == 200, listed.text
    assert listed.json()[0]["models"][0]["external_model_id"] == "qwen-local"


async def _models() -> list[str]:
    return ["qwen-local"]
