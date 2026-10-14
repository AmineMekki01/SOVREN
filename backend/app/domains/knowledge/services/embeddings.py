"""Embeddings via Scaleway (France) -- the same provider for every tenant,
under both sovereignty profiles.

Deliberately not configurable. Three reasons, in order of force:

1. Changing the model or dimension invalidates every vector already in Qdrant.
   Vectors from different models are not comparable, so a switch silently
   degrades retrieval to noise until a full reindex completes.
2. Scaleway is French (L3), so even a Frontier-profile tenant keeps its
   document corpus in the EU -- only conversational context reaches a US
   provider. The compliance packet must say so plainly: Scaleway is a
   subprocessor for ALL customers, including frontier ones. A customer's DPO
   will map subprocessors and find it.
3. Qwen3-Embedding-8B leads MTEB multilingual (70.6) over text-embedding-3-large
   (~59-65) and mistral-embed (~59 F-MTEB), so quality agrees with sovereignty.
   OpenAI's weakness there is specifically European languages.
"""

import logging
from typing import Any

import httpx
from langchain_core.embeddings import Embeddings

from app.core.config import settings

logger = logging.getLogger(__name__)

EMBED_MODEL = "qwen3-embedding-8b"

EMBED_DIM = 2048

_BATCH = 32
_TIMEOUT = 120


class ScalewayEmbeddings(Embeddings):
    """LangChain-compatible embeddings backed by Scaleway Generative APIs."""

    def __init__(self) -> None:
        self._url = f"{settings.scaleway_base_url.rstrip('/')}/embeddings"
        self._headers = {
            "Authorization": f"Bearer {settings.scw_secret_key}",
            "Content-Type": "application/json",
        }
        self._sync_client = httpx.Client(timeout=_TIMEOUT)
        self._async_client = httpx.AsyncClient(timeout=_TIMEOUT)

    def close(self) -> None:
        """Close connections used by synchronous embedding calls."""
        self._sync_client.close()

    async def aclose(self) -> None:
        """Close both connection pools after embedding work has finished."""
        try:
            await self._async_client.aclose()
        finally:
            self.close()

    def _post_with_usage(self, texts: list[str]) -> tuple[list[list[float]], int | None]:
        payload: dict[str, Any] = {
            "model": EMBED_MODEL,
            "input": texts,
            "dimensions": EMBED_DIM,
        }
        resp = self._sync_client.post(
            self._url, headers=self._headers, json=payload
        )
        return self._parse_response(resp)

    async def _apost_with_usage(self, texts: list[str]) -> tuple[list[list[float]], int | None]:
        resp = await self._async_client.post(
            self._url,
            headers=self._headers,
            json={"model": EMBED_MODEL, "input": texts, "dimensions": EMBED_DIM},
        )
        return self._parse_response(resp)

    def _parse_response(self, resp: httpx.Response) -> tuple[list[list[float]], int | None]:
        resp.raise_for_status()
        data = resp.json()
        vectors = [item["embedding"] for item in data["data"]]
        usage = data.get("usage") or {}
        token_count = usage.get("prompt_tokens", usage.get("total_tokens"))

        for vector in vectors:
            if len(vector) != EMBED_DIM:
                raise ValueError(
                    f"Scaleway returned {len(vector)}-dim vectors, expected {EMBED_DIM}. "
                    f"The `dimensions` parameter is no longer being honoured; "
                    f"Qdrant will reject these inserts."
                )
        return vectors, int(token_count) if token_count is not None else None

    def _post(self, texts: list[str]) -> list[list[float]]:
        return self._post_with_usage(texts)[0]

    def _embed_documents_with_usage(self, texts: list[str]) -> tuple[list[list[float]], int | None]:
        vectors: list[list[float]] = []
        total_tokens = 0
        has_usage = False
        for i in range(0, len(texts), _BATCH):
            batch_vectors, token_count = self._post_with_usage(texts[i : i + _BATCH])
            vectors.extend(batch_vectors)
            if token_count is not None:
                total_tokens += token_count
                has_usage = True
        return vectors, total_tokens if has_usage else None

    async def _record_embedding_usage(self, operation: str, input_count: int, token_count: int | None) -> None:
        from app.core.execution_context import current_context
        from app.domains.usage.services.token_tracker import record_usage

        ctx = current_context()
        units = token_count if token_count is not None else input_count
        await record_usage(
            user_id=ctx.user_id if ctx else None,
            agent_slug=ctx.agent_slug if ctx and ctx.agent_slug else "knowledge",
            model=EMBED_MODEL,
            input_tokens=token_count or 0,
            output_tokens=0,
            conversation_id=ctx.conversation_id if ctx else None,
            operation=operation,
            provider="scaleway",
            resource_units=float(units),
            resource_unit="tokens" if token_count is not None else "input_items",
        )

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed_documents_with_usage(texts)[0]

    def embed_query(self, text: str) -> list[float]:
        return self._post([text])[0]

    async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for offset in range(0, len(texts), _BATCH):
            batch = texts[offset : offset + _BATCH]
            batch_vectors, token_count = await self._apost_with_usage(batch)
            vectors.extend(batch_vectors)
            await self._record_embedding_usage("document_embedding", len(batch), token_count)
        return vectors

    async def aembed_query(self, text: str) -> list[float]:
        vectors, token_count = await self._apost_with_usage([text])
        await self._record_embedding_usage("query_embedding", 1, token_count)
        return vectors[0]
