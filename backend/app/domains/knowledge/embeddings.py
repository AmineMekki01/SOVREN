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

import requests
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

    def _post(self, texts: list[str]) -> list[list[float]]:
        payload: dict[str, Any] = {
            "model": EMBED_MODEL,
            "input": texts,
            "dimensions": EMBED_DIM,
        }
        resp = requests.post(
            self._url, headers=self._headers, json=payload, timeout=_TIMEOUT
        )
        resp.raise_for_status()
        vectors = [d["embedding"] for d in resp.json()["data"]]

        for v in vectors:
            if len(v) != EMBED_DIM:
                raise ValueError(
                    f"Scaleway returned {len(v)}-dim vectors, expected {EMBED_DIM}. "
                    f"The `dimensions` parameter is no longer being honoured; "
                    f"Qdrant will reject these inserts."
                )
        return vectors

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), _BATCH):
            out.extend(self._post(texts[i : i + _BATCH]))
        return out

    def embed_query(self, text: str) -> list[float]:
        return self._post([text])[0]

    async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
        import anyio

        return await anyio.to_thread.run_sync(self.embed_documents, texts)

    async def aembed_query(self, text: str) -> list[float]:
        import anyio

        return await anyio.to_thread.run_sync(self.embed_query, text)
