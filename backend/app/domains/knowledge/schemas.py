from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator

_KNOWLEDGE_SOURCE_CONFIG_STRING_KEYS: dict[str, tuple[str, ...]] = {
    "notion": ("database_id", "page_id", "page_title"),
    "s3": ("bucket", "prefix"),
    "gdrive": ("folder_id",),
}


def _validate_knowledge_source_config(source_type: str, config: dict[str, Any] | None) -> dict[str, Any] | None:
    for key in _KNOWLEDGE_SOURCE_CONFIG_STRING_KEYS.get(source_type, ()):
        value = (config or {}).get(key)
        if value is not None and not isinstance(value, str):
            raise ValueError(f"config.{key} must be a string, got {type(value).__name__}")
    return config


class KnowledgeSourceCreate(BaseModel):
    """
    Knowledge source create schema.

    This schema represents the knowledge source create data that can be sent
    by clients, including:
    - Knowledge source slug
    - Knowledge source name
    - Knowledge source type
    - Knowledge source configuration
    - Knowledge source connector ID
    """
    slug: str
    name: str
    source_type: str
    config: dict[str, Any] | None = None
    connector_id: UUID | None = None

    @field_validator("config")
    @classmethod
    def _check_config(cls, v: dict[str, Any] | None, info) -> dict[str, Any] | None:
        return _validate_knowledge_source_config(info.data.get("source_type", ""), v)


class KnowledgeSourceOut(BaseModel):
    """
    Knowledge source output schema.
    
    This schema represents the knowledge source data that can be returned to clients,
    including:
    - Knowledge source ID
    - Knowledge source slug
    - Knowledge source name
    - Knowledge source type
    - Knowledge source configuration
    - Knowledge source status
    - Knowledge source last sync timestamp
    - Knowledge source chunk count
    - Knowledge source connector ID
    - Knowledge source creation timestamp
    """
    id: UUID
    slug: str
    name: str
    source_type: str
    config: dict[str, Any] | None
    status: str
    last_sync_at: datetime | None
    chunk_count: int
    error_count: int = 0
    connector_id: UUID | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SyncDocumentStatus(BaseModel):
    source_id: str
    title: str
    chunk_count: int
    source_modified_at: str | None = None
    ingested_at: str | None = None
    source_type: str | None = None
    file_name: str | None = None
    source_url: str | None = None


class SyncStatusOut(BaseModel):
    slug: str
    status: str
    last_sync_at: datetime | None
    chunk_count: int
    document_count: int
    documents: list[SyncDocumentStatus]


class KnowledgeSourceUpdate(BaseModel):
    name: str | None = None
    connector_id: UUID | None = None
    config: dict[str, Any] | None = None

