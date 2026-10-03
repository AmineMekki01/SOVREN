"""Safely copy and cut over a Qdrant knowledge collection.

This is an operator command, never an application-startup path. It copies all
points before it can activate an alias, validates the target schema and point
count, and requires an explicit confirmation before retiring the source.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from qdrant_client import QdrantClient, models

# ``uv run python scripts/...`` puts scripts/ rather than backend/ on
# sys.path, so add the backend package root explicitly for operator use.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings
from app.domains.knowledge.services.rag import (
    COLLECTION_NAME,
    KnowledgeCollectionSchemaMismatch,
    _collection_schema_mismatches,
)
from app.domains.knowledge.services.qdrant_tenant import TENANT_KEY

_BATCH_SIZE = 256


def _copy_points(client: QdrantClient, source: str, target: str) -> int:
    offset = None
    copied = 0
    while True:
        points, offset = client.scroll(
            collection_name=source,
            offset=offset,
            limit=_BATCH_SIZE,
            with_payload=True,
            with_vectors=True,
        )
        if points:
            client.upsert(
                collection_name=target,
                points=[
                    models.PointStruct(id=point.id, vector=point.vector, payload=point.payload)
                    for point in points
                ],
                wait=True,
            )
            copied += len(points)
        if offset is None:
            return copied


def _create_target(client: QdrantClient, source: str, target: str) -> None:
    source_info = client.get_collection(source)
    reasons = _collection_schema_mismatches(source_info)
    if reasons:
        raise KnowledgeCollectionSchemaMismatch(source, reasons)

    client.create_collection(
        collection_name=target,
        vectors_config=source_info.config.params.vectors,
        sparse_vectors_config=source_info.config.params.sparse_vectors,
        quantization_config=source_info.config.quantization_config,
    )
    client.create_payload_index(
        collection_name=target,
        field_name=TENANT_KEY,
        field_schema=models.KeywordIndexParams(type="keyword", is_tenant=True),
    )


def _activate_alias(client: QdrantClient, target: str) -> None:
    actions: list[models.AliasOperations] = []
    for alias in client.get_aliases().aliases:
        if alias.alias_name == COLLECTION_NAME:
            actions.append(
                models.DeleteAliasOperation(
                    delete_alias=models.DeleteAlias(alias_name=COLLECTION_NAME)
                )
            )
    actions.append(
        models.CreateAliasOperation(
            create_alias=models.CreateAlias(
                collection_name=target,
                alias_name=COLLECTION_NAME,
            )
        )
    )
    client.update_collection_aliases(change_aliases_operations=actions)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="Existing physical collection")
    parser.add_argument("--target", required=True, help="New physical collection")
    parser.add_argument(
        "--activate",
        action="store_true",
        help=f"Atomically point {COLLECTION_NAME!r} at --target after validation",
    )
    parser.add_argument(
        "--confirm-retire",
        metavar="COLLECTION",
        help="Delete --source only when this exactly equals --source",
    )
    args = parser.parse_args()

    if args.source == args.target:
        parser.error("--source and --target must differ")
    if args.confirm_retire and not args.activate:
        parser.error("--confirm-retire requires --activate")
    if args.confirm_retire and args.confirm_retire != args.source:
        parser.error("--confirm-retire must exactly match --source")

    client = QdrantClient(url=settings.qdrant_url, check_compatibility=False)
    if not client.collection_exists(args.source):
        parser.error(f"source collection {args.source!r} does not exist")
    if client.collection_exists(args.target):
        parser.error(f"target collection {args.target!r} already exists")

    _create_target(client, args.source, args.target)
    copied = _copy_points(client, args.source, args.target)
    source_info = client.get_collection(args.source)
    target_info = client.get_collection(args.target)
    reasons = _collection_schema_mismatches(target_info)
    if reasons:
        raise KnowledgeCollectionSchemaMismatch(args.target, reasons)
    if target_info.points_count != source_info.points_count or copied != source_info.points_count:
        raise RuntimeError(
            f"copy validation failed: source={source_info.points_count}, "
            f"copied={copied}, target={target_info.points_count}"
        )
    print(f"Validated {copied} points: {args.source} -> {args.target}")

    if args.activate:
        _activate_alias(client, args.target)
        print(f"Activated alias {COLLECTION_NAME} -> {args.target}")
    if args.confirm_retire:
        client.delete_collection(args.source)
        print(f"Retired legacy collection {args.source}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KnowledgeCollectionSchemaMismatch as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2) from exc
