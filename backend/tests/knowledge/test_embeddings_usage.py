import json
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.core.execution_context import (
    ExecutionContext,
    reset_execution_context,
    set_execution_context,
)
from app.domains.knowledge.services.embeddings import EMBED_DIM, ScalewayEmbeddings


@pytest.mark.asyncio
async def test_async_query_embedding_records_tokens_and_execution_identity(monkeypatch):
    response = MagicMock()
    response.json.return_value = {
        "data": [{"embedding": [0.0] * EMBED_DIM}],
        "usage": {"prompt_tokens": 17},
    }
    monkeypatch.setattr("app.domains.knowledge.services.embeddings.httpx.AsyncClient.post", AsyncMock(return_value=response))
    record_usage = AsyncMock()
    monkeypatch.setattr("app.domains.usage.services.token_tracker.record_usage", record_usage)
    context_token = set_execution_context(ExecutionContext(
        tenant_id="tenant-1",
        user_id="user-1",
        conversation_id="conversation-1",
        agent_slug="hr",
        channel="chat",
        run_id="run-1",
    ))
    try:
        embeddings = ScalewayEmbeddings()
        try:
            vector = await embeddings.aembed_query("policy question")
        finally:
            await embeddings.aclose()
    finally:
        reset_execution_context(context_token)

    assert len(vector) == EMBED_DIM
    record_usage.assert_awaited_once_with(
        user_id="user-1",
        agent_slug="hr",
        model="qwen3-embedding-8b",
        input_tokens=17,
        output_tokens=0,
        conversation_id="conversation-1",
        operation="query_embedding",
        provider="scaleway",
        resource_units=17.0,
        resource_unit="tokens",
    )


@pytest.mark.asyncio
async def test_async_document_embedding_records_item_count_when_usage_is_missing(monkeypatch):
    response = MagicMock()
    response.json.return_value = {"data": [{"embedding": [0.0] * EMBED_DIM}]}
    monkeypatch.setattr("app.domains.knowledge.services.embeddings.httpx.AsyncClient.post", AsyncMock(return_value=response))
    record_usage = AsyncMock()
    monkeypatch.setattr("app.domains.usage.services.token_tracker.record_usage", record_usage)
    context_token = set_execution_context(ExecutionContext(
        tenant_id="tenant-1",
        actor_type="system",
        actor_id="knowledge_sync",
        channel="knowledge_sync",
    ))
    try:
        embeddings = ScalewayEmbeddings()
        try:
            vectors = await embeddings.aembed_documents(["document"])
        finally:
            await embeddings.aclose()
    finally:
        reset_execution_context(context_token)

    assert len(vectors) == 1
    record_usage.assert_awaited_once_with(
        user_id=None,
        agent_slug="knowledge",
        model="qwen3-embedding-8b",
        input_tokens=0,
        output_tokens=0,
        conversation_id=None,
        operation="document_embedding",
        provider="scaleway",
        resource_units=1.0,
        resource_unit="input_items",
    )


@pytest.mark.asyncio
async def test_async_embeddings_reuse_client_for_queries_and_document_batches(monkeypatch):
    clients = []
    requests = []
    real_client = httpx.AsyncClient

    def respond(request):
        payload = json.loads(request.content)
        requests.append(payload)
        assert request.headers["Authorization"].startswith("Bearer ")
        assert payload["dimensions"] == EMBED_DIM
        return httpx.Response(200, json={
            "data": [{"embedding": [0.0] * EMBED_DIM} for _ in payload["input"]],
            "usage": {"prompt_tokens": 10},
        })

    def make_client(**kwargs):
        client = real_client(transport=httpx.MockTransport(respond), **kwargs)
        clients.append(client)
        return client

    monkeypatch.setattr("app.domains.knowledge.services.embeddings.httpx.AsyncClient", make_client)
    record_usage = AsyncMock()
    monkeypatch.setattr("app.domains.usage.services.token_tracker.record_usage", record_usage)
    embeddings = ScalewayEmbeddings()
    try:
        await embeddings.aembed_query("first query")
        await embeddings.aembed_query("second query")
        assert len(await embeddings.aembed_documents(["document"] * 33)) == 33
        assert len(clients) == 1
        assert [len(payload["input"]) for payload in requests] == [1, 1, 32, 1]
        assert record_usage.await_count == 4
    finally:
        await embeddings.aclose()
    assert clients[0].is_closed
    assert embeddings._sync_client.is_closed


@pytest.mark.asyncio
async def test_async_embedding_http_failure_is_propagated(monkeypatch):
    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        "app.domains.knowledge.services.embeddings.httpx.AsyncClient",
        lambda **kwargs: real_client(
            transport=httpx.MockTransport(lambda request: httpx.Response(503)), **kwargs,
        ),
    )
    record_usage = AsyncMock()
    monkeypatch.setattr("app.domains.usage.services.token_tracker.record_usage", record_usage)
    embeddings = ScalewayEmbeddings()
    try:
        with pytest.raises(httpx.HTTPStatusError):
            await embeddings.aembed_query("policy question")
        record_usage.assert_not_awaited()
    finally:
        await embeddings.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("close_fails", [False, True])
async def test_memory_embedding_shutdown_clears_cached_client(monkeypatch, close_fails):
    from app.domains.agents.services import memory

    embeddings = MagicMock()
    embeddings.aclose = AsyncMock(side_effect=RuntimeError("close failed") if close_fails else None)
    monkeypatch.setattr(memory, "_embeddings", embeddings)
    await memory.close_memory_embeddings()
    embeddings.aclose.assert_awaited_once()
    assert memory._embeddings is None
