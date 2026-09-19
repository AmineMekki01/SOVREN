"""Unit tests for the operator-only versioned knowledge reindex command."""

import importlib.util
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest


_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "reindex_knowledge_collection.py"
_SPEC = importlib.util.spec_from_file_location("reindex_knowledge_collection", _SCRIPT)
assert _SPEC and _SPEC.loader
reindex = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(reindex)


def test_next_version_uses_the_next_unused_physical_collection_name():
    client = MagicMock()
    client.get_collections.return_value = SimpleNamespace(
        collections=[
            SimpleNamespace(name="knowledge_v1"),
            SimpleNamespace(name="knowledge_v3"),
            SimpleNamespace(name="agent_memories"),
        ]
    )

    assert reindex.next_version(client) == "knowledge_v4"


def test_alias_switch_is_single_atomic_operation_and_can_roll_back():
    client = MagicMock()

    reindex.switch_alias(client, "knowledge_v2")
    reindex.switch_alias(client, "knowledge_v1")

    assert client.update_collection_aliases.call_count == 2
    for call in client.update_collection_aliases.call_args_list:
        operations = call.kwargs["change_aliases_operations"]
        assert len(operations) == 2
        assert operations[0].delete_alias.alias_name == reindex.COLLECTION_NAME
        assert operations[1].create_alias.alias_name == reindex.COLLECTION_NAME


def test_validation_rejects_any_tenant_source_document_count_difference(monkeypatch):
    client = MagicMock()
    client.get_collection.return_value = SimpleNamespace(
        config=SimpleNamespace(
            params=SimpleNamespace(
                vectors={"dense": SimpleNamespace(size=2048)},
                sparse_vectors={"sparse": object()},
            ),
            quantization_config=SimpleNamespace(
                scalar=SimpleNamespace(type=reindex.models.ScalarType.INT8)
            ),
        ),
        payload_schema={
            "tenant_id": SimpleNamespace(
                data_type=reindex.models.PayloadSchemaType.KEYWORD,
                params=SimpleNamespace(is_tenant=True),
            )
        },
    )
    monkeypatch.setattr(
        reindex,
        "count_documents",
        lambda _client, collection: Counter({("tenant", "source", collection): 1}),
    )

    with pytest.raises(RuntimeError, match="counts differ"):
        reindex.validate(client, "knowledge_v1", "knowledge_v2", processed=1)
