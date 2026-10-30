from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class SkillCreate(BaseModel):
    name: str
    description: str
    content: str = ""
    scope: str = "shared"
    agent_slug: str | None = None
    is_enabled: bool = True


class SkillUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    content: str | None = None
    is_enabled: bool | None = None


class SkillOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str
    content: str
    scope: str
    agent_slug: str | None
    is_enabled: bool
    created_by: str | None
    created_at: datetime
    updated_at: datetime
    revision: int = 1
    resources: dict[str, str] = Field(default_factory=dict)
    source: str | None = None
    assigned_revision: int | None = None


class AgentSkillAssign(BaseModel):
    skill_id: UUID
    revision: int | None = Field(default=None, ge=1)


class SkillPin(BaseModel):
    revision: int = Field(ge=1)


class SkillBundle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    files: dict[str, str] = Field(min_length=1, max_length=64)
    source: str | None = Field(default=None, max_length=2000)
    expected_revision: int | None = Field(default=None, ge=1)


class AgentSkillBatchUpdate(BaseModel):
    assign: list[UUID] = []
    unassign: list[UUID] = []
