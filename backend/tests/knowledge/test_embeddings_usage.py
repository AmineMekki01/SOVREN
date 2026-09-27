from unittest.mock import AsyncMock, MagicMock

import pytest

from app.core.execution_context import (
    ExecutionContext,
    reset_execution_context,
    set_execution_context,
)
from app.domains.knowledge.embeddings import EMBED_DIM, ScalewayEmbeddings


@pytest.mark.asyncio
async def test_async_query_embedding_records_tokens_and_execution_identity(monkeypatch):
    response = MagicMock()
    response.json.return_value = {
        "data": [{"embedding": [0.0] * EMBED_DIM}],
        "usage": {"prompt_tokens": 17},
    }
    monkeypatch.setattr("app.domains.knowledge.embeddings.requests.post", lambda *_args, **_kwargs: response)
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
        vector = await ScalewayEmbeddings().aembed_query("policy question")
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
        billing_class="managed",
        cost_status="free_tier",
        cost_source="scaleway_generative_apis_beta",
        resource_units=17.0,
        resource_unit="tokens",
    )


@pytest.mark.asyncio
async def test_async_document_embedding_records_item_count_when_usage_is_missing(monkeypatch):
    response = MagicMock()
    response.json.return_value = {"data": [{"embedding": [0.0] * EMBED_DIM}]}
    monkeypatch.setattr("app.domains.knowledge.embeddings.requests.post", lambda *_args, **_kwargs: response)
    record_usage = AsyncMock()
    monkeypatch.setattr("app.domains.usage.services.token_tracker.record_usage", record_usage)
    context_token = set_execution_context(ExecutionContext(
        tenant_id="tenant-1",
        actor_type="system",
        actor_id="knowledge_sync",
        channel="knowledge_sync",
    ))
    try:
        vectors = await ScalewayEmbeddings().aembed_documents(["document"])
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
        billing_class="managed",
        cost_status="free_tier",
        cost_source="scaleway_generative_apis_beta",
        resource_units=1.0,
        resource_unit="input_items",
    )
