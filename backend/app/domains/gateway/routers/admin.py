"""Admin endpoints for managing per-agent API keys.

Create, list, and revoke. The plaintext key is shown exactly once on
creation; after that only the hash exists in the database.
"""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import AIAdminUser, DbSession
from app.domains.agents.api_keys import generate_api_key, hash_api_key
from app.models import AgentApiKey, AgentSettings

router = APIRouter(prefix="/admin/agent-api-keys", tags=["agent-api-keys"])


class ApiKeyCreate(BaseModel):
    agent_slug: str = Field(..., max_length=50)
    name: str = Field(..., max_length=100)


class ApiKeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    agent_slug: str
    name: str
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None


class ApiKeyCreated(ApiKeyOut):
    """Returned only on creation; includes the plaintext key once."""
    key: str


@router.post("", response_model=ApiKeyCreated, status_code=status.HTTP_201_CREATED)
async def create_api_key(
    body: ApiKeyCreate,
    user: AIAdminUser,
    db: DbSession,
) -> ApiKeyCreated:
    """Create a new API key for a specific agent. The plaintext key is
    shown only in this response."""
    agent = await db.scalar(select(AgentSettings).where(AgentSettings.slug == body.agent_slug))
    if agent is None or not agent.is_published:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agent '{body.agent_slug}' not found or not published",
        )

    plaintext = generate_api_key()
    key = AgentApiKey(
        tenant_id=user.tenant_id,
        agent_slug=body.agent_slug,
        key_hash=hash_api_key(plaintext),
        name=body.name,
        created_by=user.id,
    )
    db.add(key)
    await db.commit()
    await db.refresh(key)

    return ApiKeyCreated(
        id=key.id,
        agent_slug=key.agent_slug,
        name=key.name,
        created_at=key.created_at,
        last_used_at=key.last_used_at,
        revoked_at=key.revoked_at,
        key=plaintext,
    )


@router.get("", response_model=list[ApiKeyOut])
async def list_api_keys(user: AIAdminUser, db: DbSession) -> list[ApiKeyOut]:
    """List all API keys for the current tenant."""
    result = await db.execute(
        select(AgentApiKey)
        .where(AgentApiKey.tenant_id == user.tenant_id)
        .order_by(AgentApiKey.created_at.desc())
    )
    return [ApiKeyOut.model_validate(k) for k in result.scalars().all()]


@router.post("/{key_id}/revoke", response_model=ApiKeyOut)
async def revoke_api_key(
    key_id: uuid.UUID,
    user: AIAdminUser,
    db: DbSession,
) -> ApiKeyOut:
    """Revoke an API key. The key stops working immediately."""
    key = await db.scalar(
        select(AgentApiKey).where(
            AgentApiKey.id == key_id,
            AgentApiKey.tenant_id == user.tenant_id,
        )
    )
    if key is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")
    if key.revoked_at is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Key already revoked")
    key.revoked_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(key)
    return ApiKeyOut.model_validate(key)


@router.delete("/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_api_key(
    key_id: uuid.UUID,
    user: AIAdminUser,
    db: DbSession,
) -> None:
    """Permanently delete an API key."""
    key = await db.scalar(
        select(AgentApiKey).where(
            AgentApiKey.id == key_id,
            AgentApiKey.tenant_id == user.tenant_id,
        )
    )
    if key is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")
    await db.delete(key)
    await db.commit()
