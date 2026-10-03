"""Rebuild, validate, activate, roll back, or retire versioned knowledge indexes.

This is an operator-only command.  It never runs during application startup.
``reindex`` reads the text held by the current physical collection and embeds it
again into a new collection, preserving the tenant context on every write.  It
does not change the stable alias unless validation succeeds and ``--activate``
is supplied.  The former index is kept for rollback.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
import uuid
from collections import Counter
from contextlib import suppress
from pathlib import Path
from typing import Any

from qdrant_client import QdrantClient, models

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings
from app.core.tenant_context import reset_current_tenant, set_current_tenant
from app.domains.knowledge.services.qdrant_tenant import TENANT_KEY
from app.domains.knowledge.services.rag import (
    COLLECTION_NAME,
    EXPECTED_COLLECTION_SCHEMA,
    KnowledgeCollectionSchemaMismatch,
    RAGService,
    _collection_schema_mismatches,
)

_BATCH_SIZE = 128
_VERSION_RE = re.compile(r"^knowledge_v(\d+)$")


def alias_target(client: QdrantClient) -> str | None:
    for alias in client.get_aliases().aliases:
        if alias.alias_name == COLLECTION_NAME:
            return alias.collection_name
    return None


def next_version(client: QdrantClient) -> str:
    versions = [
        int(match.group(1))
        for item in client.get_collections().collections
        if (match := _VERSION_RE.fullmatch(item.name))
    ]
    return f"knowledge_v{max(versions, default=0) + 1}"


def create_collection(client: QdrantClient, target: str) -> None:
    client.create_collection(
        collection_name=target,
        vectors_config={
            EXPECTED_COLLECTION_SCHEMA.dense_vector_name: models.VectorParams(
                size=EXPECTED_COLLECTION_SCHEMA.dense_dim,
                distance=models.Distance.COSINE,
            ),
        },
        sparse_vectors_config={
            EXPECTED_COLLECTION_SCHEMA.sparse_vector_name: models.SparseVectorParams(
                index=models.SparseIndexParams(), modifier=models.Modifier.IDF
            )
        },
        quantization_config=models.ScalarQuantization(
            scalar=models.ScalarQuantizationConfig(
                type=models.ScalarType.INT8, quantile=0.99, always_ram=True
            )
        ),
    )
    client.create_payload_index(
        collection_name=target,
        field_name=TENANT_KEY,
        field_schema=models.KeywordIndexParams(type="keyword", is_tenant=True),
    )


def count_documents(client: QdrantClient, collection: str) -> Counter[tuple[str, str, str]]:
    """Count points per tenant, knowledge source, and document.

    A missing identity field is fatal: accepting it could make a validation
    look successful while omitting a tenant or document from the rebuilt index.
    """
    counts: Counter[tuple[str, str, str]] = Counter()
    offset = None
    while True:
        points, offset = client.scroll(
            collection_name=collection,
            offset=offset,
            limit=_BATCH_SIZE,
            with_payload=True,
            with_vectors=False,
        )
        for point in points:
            payload = point.payload or {}
            identity = (
                payload.get(TENANT_KEY),
                payload.get("knowledge_source_id"),
                payload.get("source_id"),
            )
            if not all(identity):
                raise RuntimeError(f"Point {point.id} in {collection!r} lacks tenant/source/document identity")
            counts[tuple(str(value) for value in identity)] += 1
        if offset is None:
            return counts


async def reindex_points(client: QdrantClient, source: str, target: str) -> int:
    """Re-embed each currently indexed document chunk into ``target``.

    The source document text is already retained in the point payload.  This
    makes an embedding/schema migration independent of connector availability
    while preserving every active indexed tenant/source/document.
    """
    offset = None
    services: dict[str, RAGService] = {}
    processed = 0
    try:
        while True:
            points, offset = client.scroll(
                collection_name=source,
                offset=offset,
                limit=_BATCH_SIZE,
                with_payload=True,
                with_vectors=False,
            )
            for point in points:
                payload = dict(point.payload or {})
                tenant_id = payload.pop(TENANT_KEY, None)
                text = payload.pop("text", None)
                source_id = payload.pop("source_id", None)
                title = payload.pop("title", "Untitled")
                chunk_index = payload.pop("chunk_index", None)
                knowledge_source_id = payload.pop("knowledge_source_id", None)
                if not tenant_id or not text or not source_id or not knowledge_source_id:
                    raise RuntimeError(f"Point {point.id} has incomplete reindex payload")
                try:
                    source_uuid = uuid.UUID(str(source_id))
                    tenant_uuid = uuid.UUID(str(tenant_id))
                except ValueError as exc:
                    raise RuntimeError(f"Point {point.id} has invalid tenant or source UUID") from exc
                service = services.get(str(tenant_uuid))
                if service is None:
                    service = RAGService(collection_name=target)
                    services[str(tenant_uuid)] = service
                if chunk_index is not None:
                    payload["original_chunk_index"] = chunk_index
                token = set_current_tenant(tenant_uuid)
                try:
                    await service.ingest_document(
                        source_id=source_uuid,
                        title=str(title),
                        content=str(text),
                        knowledge_source_id=str(knowledge_source_id),
                        extra_payload=payload,
                        pre_chunked_texts=[str(text)],
                    )
                finally:
                    reset_current_tenant(token)
                processed += 1
                if processed % _BATCH_SIZE == 0:
                    print(f"Reindexed {processed} chunks", flush=True)
            if offset is None:
                return processed
    finally:
        for service in services.values():
            with suppress(Exception):
                await service.close()


def validate(client: QdrantClient, source: str, target: str, processed: int) -> None:
    reasons = _collection_schema_mismatches(client.get_collection(target))
    if reasons:
        raise KnowledgeCollectionSchemaMismatch(target, reasons)
    source_counts = count_documents(client, source)
    target_counts = count_documents(client, target)
    source_points = sum(source_counts.values())
    target_points = sum(target_counts.values())
    if processed != source_points or target_points != source_points or target_counts != source_counts:
        raise RuntimeError(
            "Reindex validation failed: tenant/source/document/point counts differ "
            f"(source={source_points}, processed={processed}, target={target_points})"
        )
    print(f"Validated {source_points} points across {len(source_counts)} tenant/source/document groups")


def switch_alias(client: QdrantClient, target: str) -> None:
    operations: list[Any] = [
        models.DeleteAliasOperation(delete_alias=models.DeleteAlias(alias_name=COLLECTION_NAME)),
        models.CreateAliasOperation(
            create_alias=models.CreateAlias(collection_name=target, alias_name=COLLECTION_NAME)
        ),
    ]
    client.update_collection_aliases(change_aliases_operations=operations)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    reindex = commands.add_parser("reindex", help="Rebuild a next-version collection from the active index")
    reindex.add_argument("--source", help="Physical source collection (defaults to the active alias target)")
    reindex.add_argument("--target", help="New physical target (defaults to next knowledge_vN)")
    reindex.add_argument("--activate", action="store_true", help="Atomically activate after validation")
    activate = commands.add_parser("activate", help="Atomically activate a validated physical collection")
    activate.add_argument("--to", required=True, help="Existing physical collection to activate")
    rollback = commands.add_parser("rollback", help="Atomically repoint the active alias")
    rollback.add_argument("--to", required=True, help="Existing physical collection to restore")
    retire = commands.add_parser("retire", help="Permanently delete an inactive physical collection")
    retire.add_argument("collection", help="Physical collection to retire")
    retire.add_argument("--confirm-retire", required=True, metavar="COLLECTION")
    args = parser.parse_args()
    client = QdrantClient(url=settings.qdrant_url, check_compatibility=False)

    if args.command in {"activate", "rollback"}:
        if not client.collection_exists(args.to):
            parser.error(f"collection {args.to!r} does not exist")
        reasons = _collection_schema_mismatches(client.get_collection(args.to))
        if reasons:
            raise KnowledgeCollectionSchemaMismatch(args.to, reasons)
        switch_alias(client, args.to)
        verb = "Activated" if args.command == "activate" else "Rolled back"
        print(f"{verb} {COLLECTION_NAME} -> {args.to}")
        return 0
    if args.command == "retire":
        if args.confirm_retire != args.collection:
            parser.error("--confirm-retire must exactly match collection")
        if alias_target(client) == args.collection:
            parser.error("cannot retire the collection targeted by the active alias")
        if not client.collection_exists(args.collection):
            parser.error(f"collection {args.collection!r} does not exist")
        client.delete_collection(args.collection)
        print(f"Retired {args.collection}")
        return 0

    source = args.source or alias_target(client)
    if source is None or not client.collection_exists(source):
        parser.error("active alias has no physical source collection")
    target = args.target or next_version(client)
    if source == target or client.collection_exists(target):
        parser.error(f"target collection {target!r} must be new and distinct")
    create_collection(client, target)
    try:
        processed = asyncio.run(reindex_points(client, source, target))
        validate(client, source, target, processed)
    except Exception:
        print(f"Reindex failed; {COLLECTION_NAME} remains pointed at {alias_target(client)}", file=sys.stderr)
        raise
    if args.activate:
        switch_alias(client, target)
        print(f"Activated {COLLECTION_NAME} -> {target}; retain {source} for rollback")
    else:
        print(f"Built {target}; inspect it, then run `activate --to {target}` to switch")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
