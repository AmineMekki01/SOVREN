"""RAG pipeline: ingestion, hybrid search, typed retrieval outcomes.

Design
------
- Qdrant collection stores **dense** (Scaleway qwen3-embedding-8b) and
  **sparse** (BM25-style) vectors, with int8 scalar quantization.
- Retrieval = prefetch dense + sparse -> native Qdrant RRF fusion ->
  relevance floor. Ordering is the fused RRF score; no separate reranker runs.
- Each chunk carries metadata: source_id, title, page / chunk index so the
  assistant can cite sources.
- retrieve() returns a typed RetrievalResult so an infrastructure outage is
  never indistinguishable from an empty index.
"""

import asyncio
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, TypeVar

import tiktoken
from langchain_text_splitters import RecursiveCharacterTextSplitter
from qdrant_client import AsyncQdrantClient, models

from app.domains.knowledge.services.embeddings import EMBED_DIM, EMBED_MODEL, ScalewayEmbeddings
from app.domains.knowledge.services.qdrant_tenant import TENANT_KEY, TenantScopedQdrant

from app.core.config import settings

T = TypeVar("T")

_QDRANT_MAX_RETRIES = 3
_QDRANT_BASE_DELAY = 0.5


async def _qdrant_retry(
    func: Callable[..., Any],
    *args: Any,
    max_retries: int = _QDRANT_MAX_RETRIES,
    base_delay: float = _QDRANT_BASE_DELAY,
    **kwargs: Any,
) -> Any:
    for attempt in range(max_retries):
        try:
            return await func(*args, **kwargs)
        except Exception as e:
            if attempt == max_retries - 1:
                raise
            delay = base_delay * (2 ** attempt)
            logger.warning(
                "Qdrant op failed (attempt %d/%d): %s, retrying in %.1fs",
                attempt + 1, max_retries, e, delay,
            )
            await asyncio.sleep(delay)



def _get_tokenizer() -> tiktoken.Encoding:
    """Return the tiktoken encoding for the current embedding model."""
    return tiktoken.get_encoding("cl100k_base")

logger = logging.getLogger(__name__)

COLLECTION_NAME = "knowledge_active"
INITIAL_COLLECTION_NAME = "knowledge_v1"
DENSE_DIM = EMBED_DIM
MIN_CHUNK_TOKENS = 800
MAX_CHUNK_TOKENS = 1100
MIN_RETRIEVAL_SCORE = 0.1

_SPARSE_EMBED_WORKERS = 2
_sparse_executor = ThreadPoolExecutor(
    max_workers=_SPARSE_EMBED_WORKERS, thread_name_prefix="sparse-embed"
)


async def _run_sparse(fn, *args):
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_sparse_executor, fn, *args)


@dataclass(frozen=True, slots=True)
class KnowledgeCollectionSchema:
    """The non-negotiable Qdrant schema for tenant knowledge points."""

    dense_dim: int = DENSE_DIM
    sparse_vector_name: str = "sparse"
    dense_vector_name: str = "dense"
    tenant_payload_key: str = TENANT_KEY


EXPECTED_COLLECTION_SCHEMA = KnowledgeCollectionSchema()


class KnowledgeCollectionSchemaMismatch(RuntimeError):
    """A deployed index is incompatible and must be reindexed by an operator.

    This is deliberately not repaired by startup.  Recreating a shared
    collection here used to delete every tenant's knowledge silently.
    """

    def __init__(self, collection_name: str, reasons: list[str]) -> None:
        self.collection_name = collection_name
        self.reasons = reasons
        super().__init__(
            f"Knowledge collection {collection_name!r} has an incompatible schema: "
            + "; ".join(reasons)
        )


def _collection_schema_mismatches(info: Any) -> list[str]:
    """Return every incompatible schema detail without changing Qdrant."""
    reasons: list[str] = []
    params = getattr(getattr(info, "config", None), "params", None)
    vectors = getattr(params, "vectors", None)
    dense = vectors.get(EXPECTED_COLLECTION_SCHEMA.dense_vector_name) if hasattr(vectors, "get") else None
    if dense is None:
        reasons.append(f"missing named {EXPECTED_COLLECTION_SCHEMA.dense_vector_name!r} vector")
    elif getattr(dense, "size", None) != EXPECTED_COLLECTION_SCHEMA.dense_dim:
        reasons.append(
            f"dense vector dimension is {getattr(dense, 'size', None)}, "
            f"expected {EXPECTED_COLLECTION_SCHEMA.dense_dim}"
        )

    sparse_vectors = getattr(params, "sparse_vectors", None)
    sparse = (
        sparse_vectors.get(EXPECTED_COLLECTION_SCHEMA.sparse_vector_name)
        if hasattr(sparse_vectors, "get")
        else None
    )
    if sparse is None:
        reasons.append(f"missing named {EXPECTED_COLLECTION_SCHEMA.sparse_vector_name!r} sparse vector")

    quantization = getattr(getattr(info, "config", None), "quantization_config", None)
    scalar = getattr(quantization, "scalar", None)
    if getattr(scalar, "type", None) != models.ScalarType.INT8:
        reasons.append("missing int8 scalar quantization")

    payload_schema = getattr(info, "payload_schema", None)
    tenant_index = (
        payload_schema.get(EXPECTED_COLLECTION_SCHEMA.tenant_payload_key)
        if hasattr(payload_schema, "get")
        else None
    )
    tenant_params = getattr(tenant_index, "params", None)
    if (
        getattr(tenant_index, "data_type", None) != models.PayloadSchemaType.KEYWORD
        or not getattr(tenant_params, "is_tenant", False)
    ):
        reasons.append("missing tenant keyword payload index")
    return reasons


def _merge_small_chunks(
    texts: list[str],
    min_length: int,
    max_length: int,
    length_function: Any,
) -> list[str]:
    """Merge small chunks into the next chunk if possible.
    
    This prevents having small, near-context-free orphan fragments as their own
    independently embedded/retrieved chunk.

    Args:
        texts: List of text chunks
        min_length: Minimum length of a chunk
        max_length: Maximum length of a chunk
        length_function: Function to calculate the length of a chunk
        
    Returns:
        List of merged text chunks
    """
    if not texts:
        return texts
    merged = list(texts)
    i = 0
    while i < len(merged):
        length = length_function(merged[i])
        if length < min_length:
            if i + 1 < len(merged) and length + length_function(merged[i + 1]) <= max_length:
                merged[i] = merged[i] + "\n" + merged[i + 1]
                del merged[i + 1]
                continue
            if i > 0 and length_function(merged[i - 1]) + length <= max_length:
                merged[i - 1] = merged[i - 1] + "\n" + merged[i]
                del merged[i]
                continue
        i += 1
    return merged


def _extract_source_url(payload: dict[str, Any]) -> str | None:
    """
    Try common URL keys in Qdrant payload to find an original document link.
    
    Args:
        payload: Qdrant payload dictionary
        
    Returns:
        Extracted source URL or None
    """
    for key in ("source_url", "notion_page_url", "url", "s3_url", "sharepoint_url", "gdrive_file_url"):
        val = payload.get(key)
        if val and isinstance(val, str) and val.startswith("http"):
            return val
    return None


@dataclass
class RetrievedChunk:
    """
    Data class representing a retrieved chunk from the RAG system.
    
    Attributes:
        id: Unique identifier for the chunk
        text: The chunk text content
        score: Retrieval score (higher is better)
        source_id: Source identifier (e.g., document ID)
        source_title: Title of the source document
        page: Page number where the chunk appears (if applicable)
        rank: Rank of the chunk in the retrieval results
        source_url: URL of the original source document (if available)
    """
    id: str
    text: str
    score: float
    source_id: str
    source_title: str
    page: int | None
    rank: int
    source_url: str | None = None


class RetrievalStatus(str, Enum):
    """Typed outcome so an outage never masquerades as an empty index."""

    OK = "ok"
    NO_MATCH = "no_match"
    UNAVAILABLE = "unavailable"


@dataclass
class RetrievalResult:
    """What a retrieve() call actually did.

    chunks carries hits only when status is OK. ``mode``/``candidates``/
    ``scores``/``duration_ms``/``detail`` are diagnostics for protected
    traces -- none of it contains retrieved content.
    """

    status: RetrievalStatus
    chunks: list[RetrievedChunk]
    mode: str = "hybrid"
    candidates: int = 0
    duration_ms: float = 0.0
    detail: str | None = None


class RAGService:
    def __init__(self, *, collection_name: str = COLLECTION_NAME) -> None:
        self._raw_qdrant = AsyncQdrantClient(
            url=settings.qdrant_url, check_compatibility=False
        )
        self.qdrant = TenantScopedQdrant(self._raw_qdrant)
        self.emb_model = EMBED_MODEL
        self.embeddings = ScalewayEmbeddings()
        self._tokenizer = _get_tokenizer()
        self._sparse_model: Any | None = None
        self._sparse_available: bool | None = None
        self._collection_ready = False
        self._collection_name = collection_name
        self._schema_error: KnowledgeCollectionSchemaMismatch | None = None

    @property
    def collection_name(self) -> str:
        return self._collection_name

    @property
    def schema_error(self) -> KnowledgeCollectionSchemaMismatch | None:
        return self._schema_error

    def _token_length(self, text: str) -> int:
        """Count tokens using the model-aware tokenizer."""
        return len(self._tokenizer.encode(text, disallowed_special=()))

    async def close(self) -> None:
        """Close underlying client connections."""
        try:
            await self.qdrant.close()
        except Exception:
            logger.warning("Error closing Qdrant client", exc_info=True)
        try:
            await self.embeddings.aclose()
        except Exception:
            logger.warning("Error closing embedding clients", exc_info=True)

    def _get_sparse_model(self) -> Any | None:
        """Lazily load the fastembed Qdrant/bm25 sparse embedding model."""
        if self._sparse_available is not None:
            return self._sparse_model
        try:
            from fastembed import SparseTextEmbedding

            self._sparse_model = SparseTextEmbedding(model_name="Qdrant/bm25")
            self._sparse_available = True
            logger.info("Loaded fastembed Qdrant/bm25 sparse model")
        except Exception:
            logger.warning(
                "fastembed not available; sparse embeddings disabled. "
                "Install with: pip install fastembed"
            )
            self._sparse_available = False
        return self._sparse_model

    def _embed_sparse(self, texts: list[str]) -> list[models.SparseVector] | None:
        """Embed texts into sparse vectors using fastembed Qdrant/bm25.

        Returns None when the sparse model is unavailable, allowing callers
        to fall back to dense-only mode.
        """
        model = self._get_sparse_model()
        if model is None:
            return None
        embeddings = list(model.embed(texts))
        return [
            models.SparseVector(
                indices=emb.indices.tolist(),
                values=emb.values.tolist(),
            )
            for emb in embeddings
        ]

    async def ensure_collection(self) -> None:
        """
        Ensure the Qdrant collection exists with dense and sparse vectors.

        Named vectors:
        - dense: semantic embeddings (Scaleway qwen3-embedding-8b, 2048d)
        - sparse: keyword BM25-style sparse embeddings via fastembed Qdrant/bm25

        A mismatched collection is never deleted or recreated.  Instead this
        raises ``KnowledgeCollectionSchemaMismatch`` so readiness reports a
        clear operator action: create a new version, reindex, validate, then
        atomically move the alias.
        """
        if self._collection_ready:
            return

        target = await self._alias_target()
        if target is None:
            target = await self._bootstrap_alias_target()

        info = await _qdrant_retry(self._raw_qdrant.get_collection, target)
        reasons = _collection_schema_mismatches(info)
        if reasons:
            error = KnowledgeCollectionSchemaMismatch(target, reasons)
            self._schema_error = error
            raise error

        self._schema_error = None
        self._collection_ready = True
        logger.info("Qdrant knowledge alias %s targets %s", self.collection_name, target)

    async def _alias_target(self) -> str | None:
        aliases = await _qdrant_retry(self._raw_qdrant.get_aliases)
        for alias in aliases.aliases:
            if alias.alias_name == self.collection_name:
                return alias.collection_name
        return None

    async def _bootstrap_alias_target(self) -> str:
        """Create the initial versioned collection and its stable alias."""
        if self.collection_name != COLLECTION_NAME:
            # Explicit target collections are used only by future operator
            # reindexing work and must already exist; never invent aliases.
            exists = await _qdrant_retry(
                self._raw_qdrant.collection_exists, self.collection_name
            )
            if not exists:
                await self._create_collection(self.collection_name)
            return self.collection_name

        target = INITIAL_COLLECTION_NAME
        initial_exists = await _qdrant_retry(
            self._raw_qdrant.collection_exists, INITIAL_COLLECTION_NAME
        )
        if not initial_exists:
            await self._create_collection(INITIAL_COLLECTION_NAME)

        # This does not move, mutate, or delete data. It makes the current
        # physical collection reachable under the stable application alias.
        await _qdrant_retry(
            self._raw_qdrant.update_collection_aliases,
            change_aliases_operations=[
                models.CreateAliasOperation(
                    create_alias=models.CreateAlias(
                        collection_name=target,
                        alias_name=self.collection_name,
                    )
                )
            ],
        )
        return target

    async def _create_collection(self, collection_name: str) -> None:
        await _qdrant_retry(
            self._raw_qdrant.create_collection,
            collection_name=collection_name,
            vectors_config={
                "dense": models.VectorParams(
                    size=DENSE_DIM,
                    distance=models.Distance.COSINE,
                )
            },
            sparse_vectors_config={
                "sparse": models.SparseVectorParams(
                    index=models.SparseIndexParams(),
                    modifier=models.Modifier.IDF,
                )
            },

            quantization_config=models.ScalarQuantization(
                scalar=models.ScalarQuantizationConfig(
                    type=models.ScalarType.INT8,
                    quantile=0.99,
                    always_ram=True,
                )
            ),
        )
        await _qdrant_retry(
            self._raw_qdrant.create_payload_index,
            collection_name=collection_name,
            field_name=TENANT_KEY,
            field_schema=models.KeywordIndexParams(type="keyword", is_tenant=True),
        )
        logger.info("Created Qdrant knowledge collection %s", collection_name)

    async def ingest_document(
        self,
        source_id: uuid.UUID,
        title: str,
        content: str,
        knowledge_source_id: str,
        extra_payload: dict[str, Any] | None = None,
        pre_chunked_texts: list[str] | None = None,
    ) -> int:
        """
        Chunk text, embed, upsert. Returns number of chunks.

        Args:
            source_id: Unique identifier for the source document
            title: Title of the source document
            content: Text content to ingest (ignored for chunking if
                pre_chunked_texts is given, kept as a parameter for
                call-site consistency, but the pre-chunked texts are what
                actually gets embedded)
            knowledge_source_id: UUID of the KnowledgeSource this document belongs to.
                Stored in Qdrant payload as "knowledge_source_id" for retrieval filtering.
            extra_payload: Additional metadata to store with each chunk
            pre_chunked_texts: If given, these are embedded directly as the
                final chunks instead of re-splitting `content` through
                RecursiveCharacterTextSplitter. Used for self-contained
                tabular batches (CSV/XLSX, see parsers.py's
                parse_upload_chunks) where each batch must survive intact to
                keep its own "Headers: ..." line, the generic splitter
                merges/splits across arbitrary boundaries and would
                otherwise drop the header from most resulting chunks.

        Returns:
            Number of chunks ingested
        """
        if pre_chunked_texts is not None:
            texts = pre_chunked_texts
            if not texts:
                return 0
        else:
            splitter = RecursiveCharacterTextSplitter(
                chunk_size=MAX_CHUNK_TOKENS,
                chunk_overlap=64,
                length_function=self._token_length,
                separators=["\n\n", "\n", ". ", " ", ""],
            )
            docs = splitter.create_documents([content])
            if not docs:
                return 0
            texts = _merge_small_chunks(
                [d.page_content for d in docs], MIN_CHUNK_TOKENS, MAX_CHUNK_TOKENS, self._token_length
            )

        dense_vectors = await self.embeddings.aembed_documents(texts)
        sparse_vectors = await _run_sparse(self._embed_sparse, texts)

        points = []
        for i, text in enumerate(texts):
            payload: dict[str, Any] = {
                "text": text,
                "source_id": str(source_id),
                "title": title,
                "chunk_index": i,
            }
            if extra_payload:
                payload.update(extra_payload)
            payload["knowledge_source_id"] = knowledge_source_id
            vector: dict[str, Any] = {"dense": dense_vectors[i]}
            if sparse_vectors is not None:
                vector["sparse"] = sparse_vectors[i]
            points.append(
                models.PointStruct(
                    id=str(uuid.uuid4()),
                    vector=vector,
                    payload=payload,
                )
            )

        await _qdrant_retry(self.qdrant.upsert, collection_name=self.collection_name, points=points)
        return len(points)

    def _finalize_chunks(
        self, candidates: list[Any], top_n: int, min_score: float
    ) -> list[RetrievedChunk]:
        """Turn fused Qdrant points into chunks, dropping deep-tail noise.

        The fused RRF score already encodes relevance: a point below
        ``min_score`` only matched far down a single prefetch list.
        """
        kept = [p for p in candidates if p.score >= min_score][:top_n]
        return [
            RetrievedChunk(
                id=p.id,
                text=p.payload["text"],
                score=p.score,
                source_id=p.payload.get("source_id", ""),
                source_title=p.payload.get("title", ""),
                page=p.payload.get("page"),
                rank=i + 1,
                source_url=_extract_source_url(p.payload or {}),
            )
            for i, p in enumerate(kept)
        ]

    async def retrieve(
        self,
        query: str,
        source_ids: list[str] | None = None,
        top_k: int = 5,
        min_score: float = MIN_RETRIEVAL_SCORE,
    ) -> RetrievalResult:
        """
        Hybrid search -> native Qdrant RRF fusion -> relevance floor.

        Returns a typed RetrievalResult: OK with chunks, NO_MATCH when the
        index answered but nothing cleared the floor, or UNAVAILABLE when a
        dependency (embeddings, vector store) failed -- callers must not
        present an outage as "the knowledge base has no answer".
        """
        started = time.monotonic()

        def _elapsed_ms() -> float:
            return (time.monotonic() - started) * 1000

        stage = "vector_store"
        try:
            if not self._collection_ready:
                await self.ensure_collection()

            prefetch_limit = top_k * 3
            rrf_limit = top_k * 2
            logger.debug("RAG retrieve top_k=%d (prefetch=%d, rrf=%d, allowed_sources=%d)", top_k, prefetch_limit, rrf_limit, len(source_ids or []))

            stage = "embedding"

            async def embed_sparse_query():
                try:
                    return await _run_sparse(self._embed_sparse, [query])
                except Exception:
                    logger.warning("Sparse query embedding failed; dense-only search", exc_info=True)
                    return None

            async with asyncio.TaskGroup() as embeddings:
                dense_task = embeddings.create_task(self.embeddings.aembed_query(query))
                sparse_task = embeddings.create_task(embed_sparse_query())
            dense_query = dense_task.result()
            sparse_query = sparse_task.result()
            sparse_available = sparse_query is not None
            if not sparse_available:
                logger.warning("RAG retrieve: sparse model unavailable, using dense-only search")

            qdrant_filter = None
            if source_ids:
                qdrant_filter = models.Filter(
                    must=[
                        models.FieldCondition(
                            key="knowledge_source_id",
                            match=models.MatchAny(any=source_ids),
                        )
                    ]
                )
                logger.debug("RAG filter applied to %d allowed knowledge sources", len(source_ids))
            else:
                logger.warning("RAG retrieve invoked without a knowledge-source filter")

            stage = "vector_store"
            if sparse_available:
                resp = await _qdrant_retry(
                    self.qdrant.query_points,
                    collection_name=self.collection_name,
                    prefetch=[
                        models.Prefetch(
                            query=dense_query,
                            using="dense",
                            limit=prefetch_limit,
                            filter=qdrant_filter,
                        ),
                        models.Prefetch(
                            query=sparse_query[0],
                            using="sparse",
                            limit=prefetch_limit,
                            filter=qdrant_filter,
                        ),
                    ],
                    query=models.FusionQuery(fusion=models.Fusion.RRF),
                    limit=rrf_limit,
                    with_payload=True,
                )
            else:
                resp = await _qdrant_retry(
                    self.qdrant.query_points,
                    collection_name=self.collection_name,
                    prefetch=[
                        models.Prefetch(
                            query=dense_query,
                            using="dense",
                            limit=prefetch_limit,
                            filter=qdrant_filter,
                        ),
                    ],
                    limit=rrf_limit,
                    with_payload=True,
                )
        except Exception:
            logger.exception("RAG retrieve failed at %s stage", stage)
            return RetrievalResult(
                status=RetrievalStatus.UNAVAILABLE,
                chunks=[],
                mode="unavailable",
                duration_ms=_elapsed_ms(),
                detail=stage,
            )

        raw_source_count = len({p.payload.get("source_id") for p in resp.points if p.payload})
        logger.debug("RAG Qdrant raw: %d points from %d sources", len(resp.points), raw_source_count)

        mode = "hybrid" if sparse_available else "dense"
        result = self._finalize_chunks(resp.points, top_n=top_k, min_score=min_score)
        status = RetrievalStatus.OK if result else RetrievalStatus.NO_MATCH
        logger.debug(
            "RAG final: %d chunks above floor (min_score=%.3f) from %d candidates",
            len(result), min_score, len(resp.points),
        )
        return RetrievalResult(
            status=status,
            chunks=result,
            mode=mode,
            candidates=len(resp.points),
            duration_ms=_elapsed_ms(),
        )

    async def delete_by_knowledge_source(self, knowledge_source_id: str) -> int:
        """
        Delete all chunks tagged with a knowledge_source_id. Returns deleted count.
        
        Args:
            knowledge_source_id: The knowledge source ID to delete
            
        Returns:
            Number of chunks deleted
        """
        total_deleted = 0
        next_offset = None
        while True:
            points, next_offset = await _qdrant_retry(
                self.qdrant.scroll,
                collection_name=self.collection_name,
                scroll_filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="knowledge_source_id",
                            match=models.MatchValue(value=knowledge_source_id),
                        )
                    ]
                ),
                limit=250,
                offset=next_offset,
                with_payload=False,
            )
            if not points:
                break
            ids = [p.id for p in points]
            await _qdrant_retry(
                self.qdrant.delete,
                collection_name=self.collection_name,
                points_selector=models.PointIdsList(points=ids),
            )
            total_deleted += len(ids)
            if not next_offset:
                break
        logger.info("Deleted %d chunks for knowledge_source_id=%s", total_deleted, knowledge_source_id)
        return total_deleted

    async def delete_by_source_id(self, knowledge_source_id: str, source_id: str) -> int:
        """
        Delete all chunks for a single document (source_id) within a knowledge source.

        Args:
            knowledge_source_id: The knowledge source ID the document belongs to.
            source_id: The source_id of the document to delete.

        Returns:
            Number of chunks deleted.
        """
        total_deleted = 0
        next_offset = None
        while True:
            points, next_offset = await _qdrant_retry(
                self.qdrant.scroll,
                collection_name=self.collection_name,
                scroll_filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="knowledge_source_id",
                            match=models.MatchValue(value=knowledge_source_id),
                        ),
                        models.FieldCondition(
                            key="source_id",
                            match=models.MatchValue(value=source_id),
                        ),
                    ]
                ),
                limit=250,
                offset=next_offset,
                with_payload=False,
            )
            if not points:
                break
            ids = [p.id for p in points]
            await _qdrant_retry(
                self.qdrant.delete,
                collection_name=self.collection_name,
                points_selector=models.PointIdsList(points=ids),
            )
            total_deleted += len(ids)
            if not next_offset:
                break
        logger.info("Deleted %d chunks for source_id=%s (ks=%s)", total_deleted, source_id, knowledge_source_id)
        return total_deleted

    async def get_source_metadata(self, knowledge_source_id: str) -> dict[str, dict[str, Any]]:
        """
        Get metadata for all documents in a knowledge source.

        Returns a mapping of source_id -> {source_modified_at, chunk_count, title}
        for incremental sync comparisons.
        """
        result: dict[str, dict[str, Any]] = {}
        next_offset = None
        while True:
            points, next_offset = await _qdrant_retry(
                self.qdrant.scroll,
                collection_name=self.collection_name,
                scroll_filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="knowledge_source_id",
                            match=models.MatchValue(value=knowledge_source_id),
                        )
                    ]
                ),
                limit=250,
                offset=next_offset,
                with_payload=True,
                with_vectors=False,
            )
            for p in points:
                payload = p.payload or {}
                sid = payload.get("source_id")
                if sid and sid not in result:
                    result[sid] = {
                        "source_modified_at": payload.get("source_modified_at"),
                        "title": payload.get("title", ""),
                        "chunk_count": 0,
                    }
                if sid:
                    result[sid]["chunk_count"] += 1
            if not next_offset:
                break
        return result

    async def get_document_payload(self, source_id: str) -> dict[str, Any] | None:
        """Fetch one chunk's payload for a document by its source_id.

        Used to resolve a citation back to its backing object (e.g. s3_bucket
        + s3_key) for download links. The tenant filter is injected by
        TenantScopedQdrant, so this can't read another tenant's chunks.
        """
        points, _ = await _qdrant_retry(
            self.qdrant.scroll,
            collection_name=self.collection_name,
            scroll_filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="source_id",
                        match=models.MatchValue(value=source_id),
                    )
                ]
            ),
            limit=1,
            with_payload=True,
            with_vectors=False,
        )
        if not points:
            return None
        return points[0].payload or {}


_rag_instance: RAGService | None = None


def get_rag_service() -> RAGService:
    """Return the singleton RAGService instance, creating it on first call."""
    global _rag_instance
    if _rag_instance is None:
        _rag_instance = RAGService()
    return _rag_instance


def _reset_rag_service(instance: RAGService | None = None) -> None:
    """Clear the singleton when no instance is specified or it is still current."""
    global _rag_instance
    if instance is None or _rag_instance is instance:
        _rag_instance = None
