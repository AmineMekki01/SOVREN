"""Tests for RAG service – mocked Qdrant/OpenAI to avoid external deps."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import app.domains.knowledge.services.rag as rag_module
import app.main as main_module
from app.domains.knowledge.services.rag import (
    COLLECTION_NAME,
    DENSE_DIM,
    INITIAL_COLLECTION_NAME,
    KnowledgeCollectionSchemaMismatch,
    RAGService,
    RetrievedChunk,
    _extract_source_url,
    _merge_small_chunks,
)


def _collection_info(*, dense_dim=DENSE_DIM, sparse=True, int8=True, tenant_index=True):
    """A complete Qdrant collection-info fixture for schema validation."""
    dense = SimpleNamespace(size=dense_dim)
    sparse_vectors = {"sparse": SimpleNamespace()} if sparse else {}
    scalar = SimpleNamespace(
        type=rag_module.models.ScalarType.INT8 if int8 else object()
    )
    tenant_params = SimpleNamespace(is_tenant=tenant_index)
    tenant = SimpleNamespace(
        data_type=rag_module.models.PayloadSchemaType.KEYWORD,
        params=tenant_params,
    )
    return SimpleNamespace(
        config=SimpleNamespace(
            params=SimpleNamespace(vectors={"dense": dense}, sparse_vectors=sparse_vectors),
            quantization_config=SimpleNamespace(scalar=scalar),
        ),
        payload_schema={"tenant_id": tenant} if tenant_index else {},
    )


def _aliases(target: str = "knowledge_v1"):
    return SimpleNamespace(
        aliases=[SimpleNamespace(alias_name=COLLECTION_NAME, collection_name=target)]
    )


def test_extract_source_url_found():
    payload = {"source_url": "https://example.com/doc.pdf"}
    assert _extract_source_url(payload) == "https://example.com/doc.pdf"


def test_extract_source_url_notion():
    payload = {"notion_page_url": "https://www.notion.so/abc123"}
    assert _extract_source_url(payload) == "https://www.notion.so/abc123"


def test_extract_source_url_none():
    payload = {"foo": "bar"}
    assert _extract_source_url(payload) is None


def test_extract_source_url_non_http():
    payload = {"url": "ftp://example.com/file"}
    assert _extract_source_url(payload) is None


def test_retrieved_chunk_defaults():
    chunk = RetrievedChunk(
        id="point-1",
        text="hello world",
        score=0.95,
        source_id="src-1",
        source_title="Doc 1",
        page=2,
        rank=1,
    )
    assert chunk.source_url is None


@pytest.mark.parametrize("qdrant_fails", [False, True])
async def test_close_releases_embedding_pool_even_if_qdrant_close_fails(qdrant_fails):
    service = RAGService.__new__(RAGService)
    service.qdrant = MagicMock()
    service.qdrant.close = AsyncMock(
        side_effect=RuntimeError("close failed") if qdrant_fails else None,
    )
    service.embeddings = MagicMock()
    service.embeddings.aclose = AsyncMock()
    await service.close()
    service.qdrant.close.assert_awaited_once()
    service.embeddings.aclose.assert_awaited_once()


def test_rag_service_init_with_mocks():
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient"), \
         patch("app.domains.knowledge.services.rag.ScalewayEmbeddings"), \
         patch("app.domains.knowledge.services.rag.tiktoken.get_encoding", return_value=MagicMock()):
        svc = RAGService()
        assert svc.emb_model == "qwen3-embedding-8b"
        assert svc._sparse_model is None
        assert svc._sparse_available is None


async def test_rag_token_length():
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient"), \
         patch("app.domains.knowledge.services.rag.ScalewayEmbeddings"), \
         patch("app.domains.knowledge.services.rag.tiktoken.get_encoding") as mock_enc:
        mock_enc.return_value.encode.return_value = [1, 2, 3]
        svc = RAGService()
        assert svc._token_length("hello") == 3


async def test_rag_get_sparse_model_unavailable():
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient"), \
         patch("app.domains.knowledge.services.rag.ScalewayEmbeddings"), \
         patch("app.domains.knowledge.services.rag.tiktoken.get_encoding"):
        svc = RAGService()
        with patch("builtins.__import__", side_effect=ImportError("no fastembed")):
            result = svc._get_sparse_model()
        assert result is None
        assert svc._sparse_available is False


async def test_rag_embed_sparse_no_model():
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient"), \
         patch("app.domains.knowledge.services.rag.ScalewayEmbeddings"), \
         patch("app.domains.knowledge.services.rag.tiktoken.get_encoding"):
        svc = RAGService()
        svc._sparse_available = False
        assert svc._embed_sparse(["hello"]) is None


async def test_rag_ensure_collection_creates_new():
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient") as mock_qdrant_cls:
        client = mock_qdrant_cls.return_value
        client.get_aliases = AsyncMock(return_value=SimpleNamespace(aliases=[]))
        client.collection_exists = AsyncMock(return_value=False)
        client.create_collection = AsyncMock()
        client.create_payload_index = AsyncMock()
        client.update_collection_aliases = AsyncMock()
        client.get_collection = AsyncMock(return_value=_collection_info())

        with patch("app.domains.knowledge.services.rag.ScalewayEmbeddings"), \
             patch("app.domains.knowledge.services.rag.tiktoken.get_encoding"):
            svc = RAGService()
            await svc.ensure_collection()
            client.create_collection.assert_called_once()
            call_kwargs = client.create_collection.call_args
            assert call_kwargs.kwargs["collection_name"] == INITIAL_COLLECTION_NAME
            client.update_collection_aliases.assert_called_once()


async def test_rag_retrieve_only_checks_collection_once_across_calls():
    """Regression: ensure_collection used to run on every retrieve() call,
    adding a collection_exists + get_collection round trip to every chat
    turn for a check that can't change after the first successful call in
    this process (nothing else ever deletes/recreates the collection)."""
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient") as mock_qdrant_cls:
        client = mock_qdrant_cls.return_value
        client.get_aliases = AsyncMock(return_value=_aliases())
        client.get_collection = AsyncMock(return_value=_collection_info())
        client.query_points = AsyncMock(return_value=MagicMock(points=[]))

        with patch("app.domains.knowledge.services.rag.ScalewayEmbeddings") as mock_emb_cls:
            emb = mock_emb_cls.return_value
            emb.aembed_query = AsyncMock(return_value=[0.1] * DENSE_DIM)

            with patch("app.domains.knowledge.services.rag.tiktoken.get_encoding"):
                svc = RAGService()
                svc._sparse_available = False

                await svc.retrieve("first query")
                await svc.retrieve("second query")

        assert client.get_aliases.call_count == 1
        assert client.get_collection.call_count == 1
        assert client.query_points.call_count == 2


async def test_rag_ensure_collection_reports_dimension_mismatch_without_delete():
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient") as mock_qdrant_cls:
        client = mock_qdrant_cls.return_value
        client.get_aliases = AsyncMock(return_value=_aliases())
        client.get_collection = AsyncMock(return_value=_collection_info(dense_dim=DENSE_DIM // 2))
        client.delete_collection = AsyncMock()

        with patch("app.domains.knowledge.services.rag.ScalewayEmbeddings"), \
             patch("app.domains.knowledge.services.rag.tiktoken.get_encoding"):
            svc = RAGService()
            with pytest.raises(KnowledgeCollectionSchemaMismatch, match="dimension"):
                await svc.ensure_collection()
            client.delete_collection.assert_not_called()
            assert svc.schema_error is not None


async def test_rag_ensure_collection_reports_missing_sparse_schema_without_delete():
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient") as mock_qdrant_cls:
        client = mock_qdrant_cls.return_value
        client.get_aliases = AsyncMock(return_value=_aliases())
        client.get_collection = AsyncMock(return_value=_collection_info(sparse=False))
        client.delete_collection = AsyncMock()

        with patch("app.domains.knowledge.services.rag.ScalewayEmbeddings"), \
             patch("app.domains.knowledge.services.rag.tiktoken.get_encoding"):
            svc = RAGService()
            with pytest.raises(KnowledgeCollectionSchemaMismatch, match="sparse"):
                await svc.ensure_collection()
            client.delete_collection.assert_not_called()


async def test_rag_ensure_collection_reports_missing_tenant_index_without_delete():
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient") as mock_qdrant_cls:
        client = mock_qdrant_cls.return_value
        client.get_aliases = AsyncMock(return_value=_aliases())
        client.get_collection = AsyncMock(return_value=_collection_info(tenant_index=False))
        client.delete_collection = AsyncMock()

        with patch("app.domains.knowledge.services.rag.ScalewayEmbeddings"), \
             patch("app.domains.knowledge.services.rag.tiktoken.get_encoding"):
            svc = RAGService()
            with pytest.raises(KnowledgeCollectionSchemaMismatch, match="tenant"):
                await svc.ensure_collection()
            client.delete_collection.assert_not_called()


async def test_rag_ingest_document_empty_content():
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient"), \
         patch("app.domains.knowledge.services.rag.ScalewayEmbeddings"), \
         patch("app.domains.knowledge.services.rag.tiktoken.get_encoding"):
        svc = RAGService()
        import uuid as _uuid
        result = await svc.ingest_document(
            source_id=_uuid.uuid4(),
            title="Empty",
            content="",
            knowledge_source_id="ks-1",
        )
        assert result == 0


async def test_rag_ingest_document_with_content():
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient") as mock_qdrant_cls:
        client = mock_qdrant_cls.return_value
        client.upsert = AsyncMock()

        with patch("app.domains.knowledge.services.rag.ScalewayEmbeddings") as mock_emb_cls:
            emb = mock_emb_cls.return_value
            emb.aembed_documents = AsyncMock(return_value=[[0.1] * DENSE_DIM])

            with patch("app.domains.knowledge.services.rag.tiktoken.get_encoding"):
                svc = RAGService()
                svc._sparse_available = False

                import uuid as _uuid
                result = await svc.ingest_document(
                    source_id=_uuid.uuid4(),
                    title="Test Doc",
                    content="This is a test document with some content.",
                    knowledge_source_id="ks-1",
                    extra_payload={"file_name": "test.txt"},
                )
                assert result > 0
                client.upsert.assert_called_once()


async def test_rag_ingest_document_pre_chunked_texts_bypasses_splitter():
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient") as mock_qdrant_cls:
        client = mock_qdrant_cls.return_value
        client.upsert = AsyncMock()

        with patch("app.domains.knowledge.services.rag.ScalewayEmbeddings") as mock_emb_cls:
            emb = mock_emb_cls.return_value
            emb.aembed_documents = AsyncMock(return_value=[[0.1] * DENSE_DIM, [0.1] * DENSE_DIM])

            with patch("app.domains.knowledge.services.rag.tiktoken.get_encoding"):
                svc = RAGService()
                svc._sparse_available = False

                import uuid as _uuid
                pre_chunked = [
                    "Headers: name, value\nRow 1: name=a, value=1",
                    "Headers: name, value\nRow 2: name=b, value=2",
                ]
                result = await svc.ingest_document(
                    source_id=_uuid.uuid4(),
                    title="Sheet1.xlsx",
                    content="this content is ignored when pre_chunked_texts is given",
                    knowledge_source_id="ks-1",
                    pre_chunked_texts=pre_chunked,
                )

                assert result == 2
                embedded_texts = emb.aembed_documents.call_args.args[0]
                assert embedded_texts == pre_chunked
                upserted_points = client.upsert.call_args.kwargs["points"]
                assert [p.payload["text"] for p in upserted_points] == pre_chunked
                assert all(p.payload["text"].startswith("Headers:") for p in upserted_points)


async def test_rag_ingest_document_empty_pre_chunked_texts_returns_zero():
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient"), \
         patch("app.domains.knowledge.services.rag.ScalewayEmbeddings"), \
         patch("app.domains.knowledge.services.rag.tiktoken.get_encoding"):
        svc = RAGService()
        import uuid as _uuid
        result = await svc.ingest_document(
            source_id=_uuid.uuid4(),
            title="Empty",
            content="irrelevant",
            knowledge_source_id="ks-1",
            pre_chunked_texts=[],
        )
        assert result == 0


def test_merge_small_chunks_merges_undersized_trailing_chunk():
    texts = ["a" * 900, "b" * 50]
    result = _merge_small_chunks(texts, min_length=800, max_length=1100, length_function=len)
    assert result == ["a" * 900 + "\n" + "b" * 50]


def test_merge_small_chunks_leaves_large_chunks_alone():
    texts = ["a" * 900, "b" * 900]
    result = _merge_small_chunks(texts, min_length=800, max_length=1100, length_function=len)
    assert result == texts


def test_merge_small_chunks_does_not_merge_past_max():
    texts = ["a" * 700, "b" * 700]
    result = _merge_small_chunks(texts, min_length=800, max_length=1100, length_function=len)
    assert result == texts


def test_merge_small_chunks_merges_multiple_consecutive_small_chunks():
    texts = ["a" * 100, "b" * 100, "c" * 100]
    result = _merge_small_chunks(texts, min_length=800, max_length=1100, length_function=len)
    assert result == ["a" * 100 + "\n" + "b" * 100 + "\n" + "c" * 100]


def test_merge_small_chunks_empty_list():
    assert _merge_small_chunks([], min_length=800, max_length=1100, length_function=len) == []


def test_merge_small_chunks_single_chunk():
    assert _merge_small_chunks(["hello"], min_length=800, max_length=1100, length_function=len) == ["hello"]


async def test_rag_ingest_document_merges_undersized_trailing_chunk_end_to_end():
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient") as mock_qdrant_cls:
        client = mock_qdrant_cls.return_value
        client.upsert = AsyncMock()

        with patch("app.domains.knowledge.services.rag.ScalewayEmbeddings") as mock_emb_cls:
            emb = mock_emb_cls.return_value
            emb.aembed_documents = AsyncMock(side_effect=lambda texts: [[0.1] * DENSE_DIM for _ in texts])

            mock_tokenizer = MagicMock()
            mock_tokenizer.encode = lambda text, **kwargs: text.split()
            with patch("app.domains.knowledge.services.rag.tiktoken.get_encoding", return_value=mock_tokenizer):
                svc = RAGService()
                svc._sparse_available = False

                big_paragraph = " ".join(f"word{i}" for i in range(900))
                small_paragraph = " ".join(f"tiny{i}" for i in range(50))
                content = big_paragraph + "\n\n" + small_paragraph

                import uuid as _uuid
                await svc.ingest_document(
                    source_id=_uuid.uuid4(),
                    title="Test",
                    content=content,
                    knowledge_source_id="ks-1",
                )

                embedded_texts = emb.aembed_documents.call_args.args[0]
                assert len(embedded_texts) == 1
                assert "word0" in embedded_texts[0]
                assert "tiny0" in embedded_texts[0]


def test_rag_finalize_empty_candidates():
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient"), \
         patch("app.domains.knowledge.services.rag.ScalewayEmbeddings"), \
         patch("app.domains.knowledge.services.rag.tiktoken.get_encoding"):
        svc = RAGService()
        assert svc._finalize_chunks([], top_n=5, min_score=0.1) == []


def test_rag_finalize_orders_by_rrf_score_and_applies_floor():
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient"), \
         patch("app.domains.knowledge.services.rag.ScalewayEmbeddings"), \
         patch("app.domains.knowledge.services.rag.tiktoken.get_encoding"):
        svc = RAGService()

        candidate = MagicMock()
        candidate.id = "point-1"
        candidate.score = 0.85
        candidate.payload = {"text": "hello", "source_id": "s1", "title": "Doc1", "page": 1}
        weak = MagicMock()
        weak.score = 0.02
        weak.payload = {"text": "tail", "source_id": "s2", "title": "Doc2"}

        result = svc._finalize_chunks([candidate, weak], top_n=5, min_score=0.1)
        assert len(result) == 1
        assert result[0].text == "hello"
        assert result[0].score == 0.85
        assert result[0].rank == 1


async def test_rag_delete_by_knowledge_source():
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient") as mock_qdrant_cls:
        client = mock_qdrant_cls.return_value
        client.scroll = AsyncMock(return_value=([], None))
        client.delete = AsyncMock()

        with patch("app.domains.knowledge.services.rag.ScalewayEmbeddings"), \
             patch("app.domains.knowledge.services.rag.tiktoken.get_encoding"):
            svc = RAGService()
            count = await svc.delete_by_knowledge_source("ks-1")
            assert count == 0


async def test_rag_delete_by_source_id():
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient") as mock_qdrant_cls:
        client = mock_qdrant_cls.return_value
        client.scroll = AsyncMock(return_value=([], None))
        client.delete = AsyncMock()

        with patch("app.domains.knowledge.services.rag.ScalewayEmbeddings"), \
             patch("app.domains.knowledge.services.rag.tiktoken.get_encoding"):
            svc = RAGService()
            count = await svc.delete_by_source_id("ks-1", "src-1")
            assert count == 0


async def test_rag_get_source_metadata():
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient") as mock_qdrant_cls:
        client = mock_qdrant_cls.return_value

        point = MagicMock()
        point.payload = {
            "source_id": "src-1",
            "title": "Doc 1",
            "source_modified_at": "2024-01-01T00:00:00",
        }
        client.scroll = AsyncMock(return_value=([point], None))

        with patch("app.domains.knowledge.services.rag.ScalewayEmbeddings"), \
             patch("app.domains.knowledge.services.rag.tiktoken.get_encoding"):
            svc = RAGService()
            meta = await svc.get_source_metadata("ks-1")
            assert "src-1" in meta


async def test_rag_get_source_metadata_paginates_using_qdrant_point_id_offset():
    """Regression test: offset must be the point-ID cursor Qdrant returns, not a
    running item count -- passing an int there is silently ignored by Qdrant,
    which just re-returns page 1 forever."""
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient") as mock_qdrant_cls:
        client = mock_qdrant_cls.return_value

        page1_point = MagicMock()
        page1_point.payload = {"source_id": "src-1", "title": "Doc 1"}
        page2_point = MagicMock()
        page2_point.payload = {"source_id": "src-2", "title": "Doc 2"}

        client.scroll = AsyncMock(
            side_effect=[
                ([page1_point], "point-id-cursor-123"),
                ([page2_point], None),
            ]
        )

        with patch("app.domains.knowledge.services.rag.ScalewayEmbeddings"), \
             patch("app.domains.knowledge.services.rag.tiktoken.get_encoding"):
            svc = RAGService()
            meta = await svc.get_source_metadata("ks-1")

        assert set(meta) == {"src-1", "src-2"}
        assert client.scroll.call_count == 2
        first_call_offset = client.scroll.call_args_list[0].kwargs["offset"]
        second_call_offset = client.scroll.call_args_list[1].kwargs["offset"]
        assert first_call_offset is None
        assert second_call_offset == "point-id-cursor-123"


async def test_lifespan_recreates_rag_service_after_shutdown(monkeypatch):
    runtime = MagicMock()
    runtime.startup = AsyncMock()
    runtime.shutdown = AsyncMock()
    ensure_collection = AsyncMock()
    close = AsyncMock()

    monkeypatch.setattr(main_module, "_check_model_credentials", lambda: None)
    monkeypatch.setattr(main_module, "AgentRuntime", lambda: runtime)
    monkeypatch.setattr(rag_module.RAGService, "ensure_collection", ensure_collection)
    monkeypatch.setattr(rag_module.RAGService, "close", close)
    monkeypatch.setattr(
        "app.domains.agents.services.memory.ensure_memories_collection", AsyncMock()
    )
    monkeypatch.setattr(
        "app.domains.usage.services.langfuse_admin.sync_model_pricing", lambda: None
    )

    app = SimpleNamespace(state=SimpleNamespace())
    with patch("app.domains.knowledge.services.rag.AsyncQdrantClient"), \
         patch("app.domains.knowledge.services.rag.ScalewayEmbeddings"), \
         patch("app.domains.knowledge.services.rag.tiktoken.get_encoding", return_value=MagicMock()):
        rag_module._reset_rag_service()
        try:
            async with main_module.lifespan(app):
                first = app.state.rag
            async with main_module.lifespan(app):
                second = app.state.rag
        finally:
            rag_module._reset_rag_service()

    assert second is not first
    assert close.await_count == 2
    assert runtime.shutdown.await_count == 2
