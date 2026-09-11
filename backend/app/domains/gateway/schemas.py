import uuid
from pydantic import BaseModel, Field


class InvokeRequest(BaseModel):
    """Invoke an agent by slug via API key auth."""
    message: str = Field(..., min_length=1, max_length=32000)
    conversation_id: uuid.UUID | None = None


class SourceOut(BaseModel):
    rank: int
    title: str
    url: str | None = None
    id: str | None = None
    download_url: str | None = None


class InvokeResponse(BaseModel):
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    content: str
    agent: str
    sources: list[SourceOut] = []


class AgentInfo(BaseModel):
    slug: str
    name: str
    description: str | None = None
