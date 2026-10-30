"""Database catalogue, staff boundaries, lifecycle and discovery regressions."""
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import HTTPException
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from litellm.llms.custom_httpx import llm_http_handler
from litellm.llms.custom_httpx.http_handler import AsyncHTTPHandler
from litellm.llms.anthropic.chat import handler as anthropic_handler
from sqlalchemy import select

from app.clients import model_discovery
from app.domains.agents.runtime import catalogue
from app.domains.agents.runtime.llm import get_chat_model
from app.domains.platform.services import catalogue_discovery
from app.domains.platform.services.catalogue_store import assert_model_runnable, catalogue_scope
from app.core.security import create_access_token
from app.models import LLMSettings, User, UserRole
from app.models.model_catalogue import CatalogueModel, CatalogueSettings
from app.core.execution_context import (
    ExecutionContext, flush_usage, record_usage_from_context,
    reset_execution_context, set_execution_context,
)

pytestmark = pytest.mark.asyncio
URL = "/api/platform/model-catalogue"
MODEL = {"id": "new-chat", "provider": "openai", "provider_model_id": "new-chat",
         "label": "New chat", "status": "active", "context_window": 128000, "max_output_tokens": 16000,
         "cost_per_1k_in": 0.001, "cost_per_1k_out": 0.002, "supports_tools": True,
         "use_responses_api": True, "supports_reasoning_effort": True, "default_reasoning_effort": "low"}


@pytest.fixture
def cache_turn():
    token = set_execution_context(ExecutionContext(tenant_id="tenant-fixture", conversation_id="conversation-fixture"))
    try:
        yield
    finally:
        reset_execution_context(token)


@pytest.fixture
async def staff_headers(create_test_user, session_factory):
    user = await create_test_user("catalogue-staff@example.test", "fixture-password", UserRole.ADMIN)
    async with session_factory() as db:
        row = await db.get(User, user.id)
        row.is_platform_staff = True
        await db.commit()
    return {"Authorization": f"Bearer {create_access_token(user.id, user.role, user.tenant_id)}"}


async def test_customer_admin_cannot_manage_the_global_catalogue(client, admin_headers):
    assert (await client.get(URL, headers=admin_headers)).status_code == 403
    assert (await client.post(URL + "/models", headers=admin_headers, json=MODEL)).status_code == 403
    assert (await client.post(URL + "/providers/openai/sync", headers=admin_headers)).status_code == 403


async def test_reviewed_cache_prices_survive_runtime_snapshots_and_older_clients(client, staff_headers, session_factory):
    body = {**MODEL, "cost_per_1k_cache_read": 0.0001, "cost_per_1k_cache_write": 0.00125,
            "cache_write_rates": {"1h": 0.002}}
    row = (await client.post(URL + "/models", headers=staff_headers, json=body)).json()
    assert row["cache_write_rates"] == {"1h": 0.002}
    async with session_factory() as db:
        async with catalogue_scope(db, force=True):
            entry = catalogue.get_entry(MODEL["id"])
            assert entry.cost_per_1k_cache_read == 0.0001
            assert entry.cache_write_rates == (("1h", 0.002),)
    updated = await client.put(URL + "/models/new-chat", headers=staff_headers,
                               json={**MODEL, "expected_revision": row["revision"], "label": "Renamed"})
    assert updated.status_code == 200
    assert updated.json()["cost_per_1k_cache_read"] == 0.0001
    assert updated.json()["cache_write_rates"] == {"1h": 0.002}


@pytest.mark.parametrize("changes", [
    {"cost_per_1k_cache_read": -1}, {"cache_write_rates": {"1h": -1}},
    {"cache_write_rates": {"unsupported": 0.001}},
])
async def test_staff_cache_rates_are_validated(client, staff_headers, changes):
    assert (await client.post(URL + "/models", headers=staff_headers, json={**MODEL, **changes})).status_code == 422


async def test_staff_can_add_a_model_and_runtime_uses_the_database(client, staff_headers, admin_headers, session_factory):
    created = await client.post(URL + "/models", headers=staff_headers, json=MODEL)
    assert created.status_code == 201, created.text
    options = await client.get("/api/admin/agents/models?all=true", headers=admin_headers)
    assert options.status_code == 200, options.text
    async with session_factory() as db:
        async with catalogue_scope(db, force=True):
            entry = catalogue.get_entry("new-chat")
            assert entry.litellm_model == "openai/responses/new-chat"
            assert entry.context_window == 128000
            assert get_chat_model("new-chat")._model.model_kwargs["reasoning_effort"] == "low"
    assert "api_key_setting" not in created.json()
    assert "api_key" not in json.dumps((await client.get(URL, headers=staff_headers)).json())


async def test_new_database_model_uses_installed_responses_adapter_and_preserves_tools(client, staff_headers, session_factory, monkeypatch, cache_turn):
    """Real installed SDK/adapter, in-memory HTTP transport, no provider request."""
    assert (await client.post(URL + "/models", headers=staff_headers, json=MODEL)).status_code == 201
    captured = []
    async def provider(request):
        assert request.url.path == "/v1/responses"
        captured.append(json.loads(request.content))
        return httpx.Response(200, json={
            "id": "resp_fixture", "object": "response", "created_at": 1, "status": "completed", "model": "new-chat",
            "output": [
                {"type": "message", "id": "msg_fixture", "role": "assistant", "status": "completed",
                 "content": [{"type": "output_text", "text": "Checking now.", "annotations": []}]},
                {"type": "function_call", "id": "fc_fixture", "call_id": "call_fixture",
                 "name": "echo", "arguments": '{"value":"ok"}', "status": "completed"},
            ],
            "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15,
                      "input_tokens_details": {"cached_tokens": 6, "cache_write_tokens": 4,
                                              "cache_write_tokens_details": {"ttl_30m_tokens": 4, "ttl_12h_tokens": 0}},
                      "output_tokens_details": {"reasoning_tokens": 2}},
        })
    transport = httpx.AsyncClient(transport=httpx.MockTransport(provider))
    from litellm.llms.custom_httpx import llm_http_handler
    handler = AsyncHTTPHandler(timeout=10)
    await handler.client.aclose()
    handler.client = transport
    monkeypatch.setattr(llm_http_handler, "get_async_httpx_client", lambda **kwargs: handler)
    try:
        async with session_factory() as db:
            async with catalogue_scope(db, force=True):
                bound = get_chat_model("new-chat").bind_tools([{"type": "function", "function": {
                    "name": "echo", "description": "Echo text",
                    "parameters": {"type": "object", "properties": {"value": {"type": "string"}}, "required": ["value"]},
                }}], tool_choice="required")
                result = await bound.ainvoke([
                    SystemMessage(content="Stable policy"), HumanMessage(content="Check the tool."),
                    HumanMessage(content="Current coding context: fixture", additional_kwargs={"sovren_live_context": True}),
                ], max_completion_tokens=64)
        assert captured[0]["model"] == "new-chat"
        assert "Current coding context" in json.dumps(captured[0]["input"][-1])
        assert "Current coding context" not in captured[0].get("instructions", "")
        assert len(captured[0]["prompt_cache_key"]) == 64
        assert captured[0]["reasoning"]["effort"] == "low" and captured[0]["max_output_tokens"] == 64
        assert result.tool_calls[0]["args"] == {"value": "ok"}
        assert "Checking now." in str(result.content)
        from app.domains.usage.services.token_details import token_details
        assert result.usage_metadata["input_token_details"]["cache_creation"] == 4
        assert token_details(result.response_metadata["usage"])["cache_write_tokens_by_ttl"] == {"30m": 4, "12h": 0}
    finally:
        await transport.aclose()


async def test_openai_stream_preserves_native_write_lifetimes_once(client, staff_headers, session_factory, monkeypatch, cache_turn):
    assert (await client.post(URL + '/models', headers=staff_headers, json=MODEL)).status_code == 201
    message = {'type': 'message', 'id': 'msg_stream', 'role': 'assistant', 'status': 'completed',
               'content': [{'type': 'output_text', 'text': 'Checked.', 'annotations': []}]}
    response = {'id': 'resp_stream', 'object': 'response', 'created_at': 1, 'status': 'completed', 'model': 'new-chat',
                'output': [message], 'usage': {'input_tokens': 15000, 'output_tokens': 100, 'total_tokens': 15100,
                    'input_tokens_details': {'cached_tokens': 12000, 'cache_write_tokens': 3000,
                                            'cache_write_tokens_details': {'ttl_30m_tokens': 1000, 'ttl_12h_tokens': 2000}},
                    'output_tokens_details': {'reasoning_tokens': 40}}}
    events = [
        {'type': 'response.created', 'response': {**response, 'status': 'in_progress', 'usage': None, 'output': []}},
        {'type': 'response.output_item.added', 'output_index': 0, 'item': {**message, 'status': 'in_progress', 'content': []}},
        {'type': 'response.output_text.delta', 'output_index': 0, 'content_index': 0, 'item_id': 'msg_stream', 'delta': 'Checked.'},
        {'type': 'response.output_item.done', 'output_index': 0, 'item': message},
        {'type': 'response.completed', 'response': response},
    ]
    captured = []
    async def provider(request):
        captured.append(json.loads(request.content))
        assert request.url.path == '/v1/responses'
        return httpx.Response(200, headers={'content-type': 'text/event-stream'}, text=''.join(
            'event: ' + event['type'] + '\ndata: ' + json.dumps({**event, 'sequence_number': index}) + '\n\n'
            for index, event in enumerate(events)))
    transport = httpx.AsyncClient(transport=httpx.MockTransport(provider))
    handler = AsyncHTTPHandler(timeout=10)
    await handler.client.aclose()
    handler.client = transport
    monkeypatch.setattr(llm_http_handler, 'get_async_httpx_client', lambda **kwargs: handler)
    record = AsyncMock()
    monkeypatch.setattr('app.domains.usage.services.token_tracker.record_usage', record)
    try:
        async with session_factory() as db, catalogue_scope(db, force=True):
            chunks = [chunk async for chunk in get_chat_model('new-chat').astream([HumanMessage(content='Check.')])]
        combined = chunks[0]
        for chunk in chunks[1:]:
            combined = combined + chunk
        assert 'Checked.' in str(combined.content)
        record_usage_from_context(combined, 'new-chat')
        await flush_usage()
        assert record.await_count == 1
        assert record.call_args.kwargs['cache_read_tokens'] == 12000
        assert record.call_args.kwargs['cache_write_tokens'] == 3000
        assert record.call_args.kwargs.get('cache_write_tokens_by_ttl') == {'30m': 1000, '12h': 2000}, combined.response_metadata
        assert record.call_args.kwargs['reasoning_tokens'] == 40
        assert len(captured) == 1 and captured[0]['stream'] is True
    finally:
        await transport.aclose()


async def test_anthropic_wire_preserves_cache_breakpoints_live_context_and_usage(
    client, staff_headers, session_factory, monkeypatch, cache_turn,
):
    """Exercise the installed adapter with a strict in-memory HTTP boundary."""
    monkeypatch.setattr(model_discovery.settings, "anthropic_api_key", "fixture-not-real")
    body = {**MODEL, "provider": "anthropic", "provider_model_id": "fixture-anthropic",
            "use_responses_api": False, "supports_reasoning_effort": False,
            "default_reasoning_effort": "omit"}
    assert (await client.post(URL + "/models", headers=staff_headers, json=body)).status_code == 201
    captured = []

    async def provider(request):
        assert request.url.host == "api.anthropic.com"
        assert request.url.path == "/v1/messages"
        captured.append(json.loads(request.content))
        return httpx.Response(200, json={
            "id": "msg_fixture", "type": "message", "role": "assistant", "model": "fixture-anthropic",
            "content": [{"type": "text", "text": "Checked."}],
            "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": 200, "output_tokens": 20, "cache_read_input_tokens": 1000,
                      "cache_creation_input_tokens": 100,
                      "cache_creation": {"ephemeral_5m_input_tokens": 100, "ephemeral_1h_input_tokens": 0}},
        })

    transport = httpx.AsyncClient(transport=httpx.MockTransport(provider))
    handler = AsyncHTTPHandler(timeout=10)
    await handler.client.aclose()
    handler.client = transport
    monkeypatch.setattr(llm_http_handler, "get_async_httpx_client", lambda **kwargs: handler)
    original_send = httpx.AsyncClient.send

    async def mock_only_send(self, request, **kwargs):
        assert self is transport, "An unmocked SDK client must not reach the network."
        return await original_send(self, request, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "send", mock_only_send)
    recorded = AsyncMock()
    monkeypatch.setattr("app.domains.usage.services.token_tracker.record_usage", recorded)
    monkeypatch.setattr(anthropic_handler, "get_async_httpx_client", lambda **kwargs: handler)
    try:
        async with session_factory() as db:
            async with catalogue_scope(db, force=True):
                model = get_chat_model(MODEL["id"])
                for state in ("State A", "State B"):
                    result = await model.ainvoke([
                        SystemMessage(content="Stable policy"), HumanMessage(content="Inspect the app"),
                        HumanMessage(content=state, additional_kwargs={"sovren_live_context": True}),
                    ], max_tokens=64)
                record_usage_from_context(result, MODEL["id"])
                await flush_usage()
        assert captured[0]["system"] == captured[1]["system"]
        assert "State A" not in json.dumps(captured[0]["system"])
        assert captured[0]["system"][0]["cache_control"] == {"type": "ephemeral"}
        question = captured[0]["messages"][0]["content"][0]
        assert question["cache_control"] == {"type": "ephemeral"}
        live = captured[0]["messages"][-1]["content"][-1]
        assert live["text"] == "State A" and "cache_control" not in live
        assert recorded.call_args.kwargs["input_tokens"] == 1300
        assert recorded.call_args.kwargs["cache_read_tokens"] == 1000
        assert recorded.call_args.kwargs["cache_write_tokens"] == 100
        assert recorded.call_args.kwargs["cache_write_tokens_by_ttl"] == {"5m": 100, "1h": 0}
    finally:
        await transport.aclose()


async def test_deprecated_runs_but_cannot_be_newly_selected_and_retired_stops_bound_model(client, staff_headers, session_factory):
    row = (await client.post(URL + "/models", headers=staff_headers, json=MODEL)).json()
    async with session_factory() as db:
        async with catalogue_scope(db, force=True):
            bound = get_chat_model("new-chat")
    update = {**MODEL, "expected_revision": row["revision"], "status": "deprecated"}
    deprecated = await client.put(URL + "/models/new-chat", headers=staff_headers, json=update)
    assert deprecated.status_code == 200, deprecated.text
    choices = (await client.get("/api/platform/llm-settings/models", headers=staff_headers)).json()
    assert next(row for row in choices["frontier"] if row["name"] == "new-chat")["status"] == "deprecated"
    async with session_factory() as db:
        async with catalogue_scope(db, force=True):
            assert catalogue.is_model_allowed("new-chat", catalogue.FRONTIER)
            assert "new-chat" not in {entry.id for entry in catalogue.models_for_profile(catalogue.FRONTIER)}
            with pytest.raises(catalogue.SovereigntyViolation, match="deprecated"):
                catalogue.validate_model_allowed("new-chat", catalogue.FRONTIER)
    retired = await client.put(URL + "/models/new-chat", headers=staff_headers,
                              json={**update, "expected_revision": deprecated.json()["revision"], "status": "retired"})
    assert retired.status_code == 200
    with pytest.raises(HTTPException) as failure:
        await assert_model_runnable("new-chat")
    assert failure.value.status_code == 422
    # A previously constructed model must stop before it calls a provider.
    with pytest.raises(HTTPException) as failure:
        await bound.ainvoke("Do not send this to a provider")
    assert failure.value.status_code == 422


async def test_deprecation_applies_to_legal_model_assignments_without_breaking_existing_bindings(client, staff_headers, session_factory):
    from types import SimpleNamespace
    from app.domains.agents.routers.admin import _enforce_sovereignty
    await client.post(URL + "/models", headers=staff_headers, json=MODEL)
    await client.put(URL + "/models/new-chat", headers=staff_headers,
                     json={**MODEL, "expected_revision": 1, "status": "deprecated"})
    async with session_factory() as db:
        db.add(LLMSettings(sovereignty_profile=catalogue.FRONTIER))
        await db.commit()
        async with catalogue_scope(db, force=True):
            with pytest.raises(HTTPException) as failure:
                await _enforce_sovereignty(db, None, None, legal_config={"review_model": "new-chat"})
            assert failure.value.status_code == 422
            existing = SimpleNamespace(llm_model=None, research_config={}, legal_config={"review_model": "new-chat"})
            await _enforce_sovereignty(db, None, None, existing=existing, legal_config=existing.legal_config)
            with pytest.raises(HTTPException) as failure:
                await _enforce_sovereignty(db, None, None, legal_config={"review_model": []})
            assert failure.value.status_code == 422


@pytest.mark.parametrize('change', [
    {"cost_per_1k_in": None}, {"context_window": None}, {"max_output_tokens": 999999},
    {"api_key_setting": "jwt_secret"}, {"base_url": "http://localhost"},
])
async def test_activation_and_routing_metadata_are_validated(client, staff_headers, change):
    assert (await client.post(URL + "/models", headers=staff_headers, json={**MODEL, **change})).status_code == 422


async def test_stale_write_and_identity_rebinding_are_rejected(client, staff_headers):
    row = (await client.post(URL + "/models", headers=staff_headers, json=MODEL)).json()
    assert (await client.put(URL + "/models/new-chat", headers=staff_headers,
                             json={**MODEL, "expected_revision": 99})).status_code == 409
    assert (await client.put(URL + "/models/new-chat", headers=staff_headers,
                             json={**MODEL, "expected_revision": row["revision"], "provider_model_id": "other"})).status_code == 422


async def test_discovery_is_idempotent_preserves_prices_and_does_not_retire_missing_models(client, staff_headers, monkeypatch):
    await client.post(URL + "/models", headers=staff_headers, json=MODEL)
    monkeypatch.setattr(catalogue_discovery, "provider_models", AsyncMock(return_value={"new-chat": "New vendor label", "future-chat": "Future chat"}))
    for count in [1, 0]:
        result = await client.post(URL + "/providers/openai/sync", headers=staff_headers)
        assert result.status_code == 200, result.text
        assert result.json()["added"] == count
    models = {row["id"]: row for row in (await client.get(URL, headers=staff_headers)).json()["models"]}
    assert models["new-chat"]["status"] == "active" and models["new-chat"]["label"] == "New chat"
    assert models["new-chat"]["cost_per_1k_in"] == 0.001
    assert models["future-chat"]["status"] == "pending"
    assert models["gpt-5.6-sol"]["status"] == "active"


async def test_provider_failures_preserve_models_and_are_visible_to_staff(client, staff_headers, monkeypatch):
    monkeypatch.setattr(catalogue_discovery, "provider_models", AsyncMock(side_effect=HTTPException(502, "Provider unavailable")))
    response = await client.post(URL + "/providers/openai/sync", headers=staff_headers)
    assert response.status_code == 502
    data = (await client.get(URL, headers=staff_headers)).json()
    assert next(provider for provider in data["providers"] if provider["id"] == "openai")["last_error"] == "Provider unavailable"
    assert all(model["status"] == "active" for model in data["models"])


async def test_scheduled_discovery_runs_only_staff_enabled_providers(session_factory, monkeypatch):
    from app.db import celery_session
    async with session_factory() as db:
        state = await db.get(CatalogueSettings, 1)
        state.provider_sync = {"openai": {"automatic_sync": True}, "mistral": {"automatic_sync": False}}
        await db.commit()
    fetch = AsyncMock(return_value={"future-model": "Future"})
    monkeypatch.setattr(catalogue_discovery, "provider_models", fetch)
    monkeypatch.setattr(celery_session, "get_celery_session_factory", lambda: session_factory)
    result = await catalogue_discovery.sync_enabled_providers()
    assert set(result) == {"openai"}
    fetch.assert_awaited_once_with("openai")


async def test_discovery_preserves_controls_changed_while_provider_request_is_running(session_factory, monkeypatch):
    async def fetch(provider):
        async with session_factory() as other:
            state = await other.get(CatalogueSettings, 1)
            state.provider_sync = {"openai": {"automatic_sync": False}, "mistral": {"automatic_sync": True}}
            state.default_model_id = "glm-5.2"
            state.generation += 1
            await other.commit()
        return {"future-model": "Future"}
    monkeypatch.setattr(catalogue_discovery, "provider_models", fetch)
    async with session_factory() as db:
        stale = await db.get(CatalogueSettings, 1)
        assert stale.generation == 1
        await catalogue_discovery.sync_provider(db, "openai")
    async with session_factory() as db:
        state = await db.get(CatalogueSettings, 1)
        assert state.generation == 3
        assert state.default_model_id == "glm-5.2"
        assert state.provider_sync["openai"]["automatic_sync"] is False
        assert state.provider_sync["mistral"]["automatic_sync"] is True


async def test_default_and_sync_controls_are_persisted_with_optimistic_revision(client, staff_headers, session_factory):
    data = (await client.get(URL, headers=staff_headers)).json()
    body = {"generation": data["generation"], "default_model_id": "glm-5.2", "automatic_sync": {"openai": True}}
    saved = await client.put(URL + "/settings", headers=staff_headers, json=body)
    assert saved.status_code == 200, saved.text
    assert (await client.put(URL + "/settings", headers=staff_headers, json=body)).status_code == 409
    async with session_factory() as db:
        state = await db.get(CatalogueSettings, 1)
        assert state.default_model_id == "glm-5.2"
        assert state.provider_sync["openai"]["automatic_sync"] is True


async def test_snapshot_prices_remain_pinned_while_new_requests_observe_updates(client, staff_headers, session_factory):
    await client.post(URL + "/models", headers=staff_headers, json=MODEL)
    async with session_factory() as db:
        async with catalogue_scope(db, force=True):
            from app.core.pricing import usage_price
            original = usage_price("new-chat", 1000, 0)
            await client.put(URL + "/models/new-chat", headers=staff_headers,
                             json={**MODEL, "expected_revision": 1, "cost_per_1k_in": 0.003})
            assert usage_price("new-chat", 1000, 0) == original
    async with session_factory() as db:
        async with catalogue_scope(db, force=True):
            changed = usage_price("new-chat", 1000, 0)
            assert changed.estimated_cost_usd == 0.003 and changed.pricing_version != original.pricing_version


async def test_anthropic_discovery_follows_only_valid_bounded_cursors(monkeypatch):
    monkeypatch.setattr(model_discovery.settings, "anthropic_api_key", "fixture-not-a-real-key")
    requests = []
    async def handler(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(200, json={"data": [{"id": "first-model"}], "has_more": True, "last_id": "first-model"})
        return httpx.Response(200, json={"data": [{"id": "second-model"}], "has_more": False})
    real = httpx.AsyncClient
    monkeypatch.setattr(model_discovery.httpx, "AsyncClient",
                        lambda **kwargs: real(**kwargs, transport=httpx.MockTransport(handler)))
    models = await catalogue_discovery.provider_models("anthropic")
    assert set(models) == {"first-model", "second-model"}
    assert requests[1].url.params["after_id"] == "first-model"
    assert requests[0].url.host == "api.anthropic.com"


async def test_bootstrap_does_not_overwrite_staff_choices(db_engine, session_factory):
    from app.domains.platform.services.catalogue_bootstrap import seed_catalogue
    async with session_factory() as db:
        row = await db.scalar(select(CatalogueModel).where(CatalogueModel.id == "gpt-5.6-sol"))
        row.label, row.status = "Staff choice", "deprecated"
        await db.commit()
    async with db_engine.begin() as connection:
        await connection.run_sync(seed_catalogue)
    async with session_factory() as db:
        row = await db.get(CatalogueModel, "gpt-5.6-sol")
        assert row.label == "Staff choice" and row.status == "deprecated"


@pytest.mark.parametrize(("external", "vision", "effort"), [
    ("mistral-large-4", True, "low"),
    ("mistral-large-4", True, "medium"),
    ("mistral-large-4", True, "high"),
    ("zai-glm-5-3", False, None),
    ("zai-glm-5-3-flash", True, None),
    ("deepseek-v4-1-flash-1017", False, None),
])
@pytest.mark.usefixtures("cache_turn")
async def test_reviewed_mistral_models_use_eu_inference_and_preserve_tools(
    client, staff_headers, session_factory, monkeypatch, external, vision, effort,
):
    """Exercise the installed adapter without allowing unmocked HTTP requests."""
    monkeypatch.setattr("app.core.config.settings.mistral_api_key", "fixture-mistral-key")
    body = {**MODEL, "id": external, "provider": "mistral", "provider_model_id": external,
            "use_responses_api": False, "default_reasoning_effort": "omit",
            "supports_reasoning_effort": bool(effort), "supports_images": vision}
    created = await client.post(URL + "/models", headers=staff_headers, json=body)
    assert created.status_code == 201, created.text
    assert created.json()["profile"] == catalogue.EU_SOVEREIGN
    captured = []

    async def provider(request):
        assert request.url.host == "api.eu.mistral.ai"
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer fixture-mistral-key"
        data = json.loads(request.content)
        captured.append(data)
        if data.get("stream"):
            events = [
                {"id": "stream_fixture", "object": "chat.completion.chunk", "created": 1, "model": external,
                 "choices": [{"index": 0, "delta": {"role": "assistant", "content": "Stream complete."},
                              "finish_reason": None}]},
                {"id": "stream_fixture", "object": "chat.completion.chunk", "created": 1, "model": external,
                 "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                 "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
                           "prompt_tokens_details": {"cached_tokens": 8}}},
            ]
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"},
                                  content="".join(f"data: {json.dumps(event)}\n\n" for event in events) + "data: [DONE]\n\n")
        return httpx.Response(200, json={
            "id": "chat_fixture", "object": "chat.completion", "created": 1, "model": external,
            "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                "role": "assistant", "content": "Checking.",
                "tool_calls": [{"id": "call_fixture", "type": "function",
                                "function": {"name": "echo", "arguments": '{"value":"ok"}'}}],
            }}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
                      "prompt_tokens_details": {"cached_tokens": 8}},
        })

    transport = httpx.AsyncClient(transport=httpx.MockTransport(provider))
    handler = AsyncHTTPHandler(timeout=10)
    await handler.client.aclose()
    handler.client = transport
    monkeypatch.setattr(llm_http_handler, "get_async_httpx_client", lambda **kwargs: handler)
    original_send = httpx.AsyncClient.send

    async def mock_only_send(self, request, **kwargs):
        assert self is transport, "An unmocked SDK HTTP client must not reach the network."
        return await original_send(self, request, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "send", mock_only_send)
    try:
        async with session_factory() as db:
            async with catalogue_scope(db, force=True):
                assert catalogue.is_model_allowed(external, catalogue.EU_SOVEREIGN)
                if effort:
                    with pytest.raises(ValueError, match="low, medium or high"):
                        get_chat_model(external, reasoning_effort="max")
                model = get_chat_model(external, reasoning_effort=effort).bind_tools([
                    {"type": "function", "function": {"name": "echo", "description": "Echo text",
                     "parameters": {"type": "object", "properties": {"value": {"type": "string"}}}}},
                ])
                content = [{"type": "text", "text": "Check this synthetic input."}]
                image = "data:image/png;base64,aW1hZ2U="
                if vision:
                    content.append({"type": "image_url", "image_url": {"url": image}})
                human = HumanMessage(content=content)
                first = await model.ainvoke([human], max_tokens=64)
                assert first.tool_calls[0]["args"] == {"value": "ok"}
                assert first.usage_metadata["input_token_details"]["cache_read"] == 8
                await model.ainvoke([human, first, ToolMessage(content="ok", tool_call_id="call_fixture")], max_tokens=64)
                chunks = [chunk async for chunk in model.astream([human], max_tokens=64)]
                assert "Stream complete." in "".join(str(chunk.content) for chunk in chunks)
                assert sum((chunk.usage_metadata or {}).get("input_token_details", {}).get("cache_read", 0)
                           for chunk in chunks) == 8
        assert len(captured) == 3
        assert len({request["prompt_cache_key"] for request in captured}) == 1
        assert all(request["model"] == external and request["max_tokens"] == 64 for request in captured)
        if vision:
            image_url = captured[0]["messages"][0]["content"][1]["image_url"]
            assert (image_url.get("url") if isinstance(image_url, dict) else image_url) == image
        if effort:
            assert captured[0]["reasoning_effort"] == effort
        else:
            assert "reasoning_effort" not in captured[0]
    finally:
        await transport.aclose()


async def test_mistral_discovery_uses_eu_endpoint(monkeypatch):
    monkeypatch.setattr("app.core.config.settings.mistral_api_key", "fixture-mistral-key")
    async def provider(request):
        assert str(request.url) == "https://api.eu.mistral.ai/v1/models"
        return httpx.Response(200, json={"data": [{"id": "mistral-large-4"}]})
    real = httpx.AsyncClient
    monkeypatch.setattr(model_discovery.httpx, "AsyncClient",
                        lambda **kwargs: real(**kwargs, transport=httpx.MockTransport(provider)))
    assert await model_discovery.provider_models("mistral") == {"mistral-large-4": "mistral-large-4"}


async def test_reasoning_levels_are_explicit_and_require_capability(client, staff_headers):
    body = {**MODEL, "id": "reasoning-chat", "provider_model_id": "reasoning-chat",
            "reasoning_efforts": ["low", "high", "max"]}
    created = await client.post(URL + "/models", headers=staff_headers, json=body)
    assert created.status_code == 201, created.text
    assert created.json()["reasoning_efforts"] == ["low", "high", "max"]
    unsupported = {**body, "id": "reasoning-bad", "provider_model_id": "reasoning-bad",
                   "supports_reasoning_effort": False}
    rejected = await client.post(URL + "/models", headers=staff_headers, json=unsupported)
    assert rejected.status_code == 422
