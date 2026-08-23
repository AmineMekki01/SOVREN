from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ToolDefinitionCreate(BaseModel):
    slug: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=4000)
    handler_key: str = Field(min_length=1, max_length=100)
    connector_slug: str | None = Field(default=None, max_length=100)
    resource_scope: dict[str, Any] | None = None
    input_schema: dict[str, Any] | None = None
    category: str = Field(default="General", min_length=1, max_length=50)
    read_only: bool = True
    is_enabled: bool = True


class ToolDefinitionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, min_length=1, max_length=4000)
    connector_slug: str | None = Field(default=None, max_length=100)
    resource_scope: dict[str, Any] | None = None
    input_schema: dict[str, Any] | None = None
    category: str | None = Field(default=None, min_length=1, max_length=50)
    read_only: bool | None = None
    is_enabled: bool | None = None


class ToolDefinitionOut(BaseModel):
    id: UUID
    slug: str
    name: str
    description: str
    handler_key: str
    connector_slug: str | None
    resource_scope: dict[str, Any] | None
    input_schema: dict[str, Any] | None
    category: str
    read_only: bool
    is_enabled: bool
    created_by: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
