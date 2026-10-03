"""Tenant-admin API for customer-managed OpenAI-compatible LLM endpoints."""
import uuid
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AIAdminUser, DbSession
from app.core.public_https import (
    PublicHTTPSAsyncTransport,
    UnsafeEndpointError,
    resolve_public_addresses,
)
from app.core.tenant_context import get_current_tenant
from app.domains.connectors.services.credentials import decrypt_credentials, encrypt_credentials
from app.domains.usage.services.audit import record_audit
from app.models import LLMConnection, LLMConnectionModel

router = APIRouter(prefix="/admin/llm-connections", tags=["admin"])


class ConnectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    base_url: str = Field(min_length=1, max_length=500)
    api_key: str = Field(min_length=1, max_length=2000)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A connection name is required.")
        return value

    @field_validator("api_key")
    @classmethod
    def clean_api_key(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("An API key is required.")
        return value


class ConnectionOut(BaseModel):
    id: uuid.UUID
    name: str
    base_url: str
    has_api_key: bool
    enabled: bool


class ModelCreate(BaseModel):
    external_model_id: str = Field(min_length=1, max_length=200)
    label: str = Field(min_length=1, max_length=120)
    context_window: int = Field(default=32768, ge=1024, le=2_000_000)
    supports_tools: bool = True

    @field_validator("external_model_id", "label")
    @classmethod
    def clean_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A model ID and label are required.")
        return value


class ModelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    external_model_id: str
    label: str
    context_window: int
    supports_tools: bool
    enabled: bool


class ConnectionWithModels(ConnectionOut):
    models: list[ModelOut]


class ConnectionTestOut(BaseModel):
    ok: bool
    models: list[str]


def local_model_key(model_id: uuid.UUID) -> str:
    return f"local:{model_id}"


def parse_local_model_key(value: str) -> uuid.UUID | None:
    if not value.startswith("local:"):
        return None
    try:
        return uuid.UUID(value.removeprefix("local:"))
    except ValueError:
        return None


async def validate_endpoint(base_url: str) -> str:
    """Accept public HTTPS model endpoints only.

    Arbitrary private endpoints would make tenant model configuration an SSRF
    primitive, so customer endpoints must resolve only to public IP addresses.
    """
    parsed = urlsplit(base_url.strip().rstrip("/"))
    if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise HTTPException(status_code=422, detail="Use an endpoint URL without embedded credentials or query parameters.")
    try:
        port = parsed.port
    except ValueError:
        raise HTTPException(status_code=422, detail="The endpoint URL has an invalid port.") from None
    if parsed.scheme != "https":
        raise HTTPException(status_code=422, detail="Use an HTTPS endpoint URL without embedded credentials or query parameters.")
    if port not in (None, 443):
        raise HTTPException(status_code=422, detail="Customer model endpoints must use HTTPS on port 443.")
    try:
        await resolve_public_addresses(parsed.hostname, 443)
    except UnsafeEndpointError:
        raise HTTPException(
            status_code=422,
            detail="The endpoint must resolve only to public network addresses.",
        ) from None
    return parsed.geturl()


def _api_key(connection: LLMConnection) -> str:
    if not connection.api_key_encrypted:
        raise HTTPException(status_code=422, detail="This connection has no API key. Delete it and add it again with credentials.")
    api_key = decrypt_credentials(connection.api_key_encrypted).get("api_key", "")
    if not api_key:
        raise HTTPException(status_code=422, detail="This connection has no API key. Delete it and add it again with credentials.")
    return api_key


async def _fetch_models(base_url: str, api_key: str) -> list[str]:
    base_url = await validate_endpoint(base_url)
    hostname = urlsplit(base_url).hostname
    assert hostname is not None
    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(8, connect=3),
            follow_redirects=False,
            transport=PublicHTTPSAsyncTransport(hostname),
        ) as client:
            response = await client.get(f"{base_url}/models", headers=headers)
    except (httpx.HTTPError, UnsafeEndpointError) as exc:
        raise HTTPException(status_code=502, detail=f"Could not reach the model endpoint: {type(exc).__name__}.") from exc
    if response.is_redirect:
        raise HTTPException(status_code=422, detail="The model endpoint redirected the request; redirects are not allowed.")
    if response.status_code in (401, 403):
        raise HTTPException(status_code=422, detail="The endpoint rejected these credentials.")
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail=f"The endpoint returned HTTP {response.status_code} for /models.")
    try:
        payload = response.json()
        models = [item["id"] for item in payload.get("data", []) if isinstance(item.get("id"), str)]
    except (ValueError, AttributeError, TypeError, KeyError):
        raise HTTPException(status_code=422, detail="The endpoint did not return an OpenAI-compatible models response.") from None
    return models


@router.get("", response_model=list[ConnectionWithModels])
async def list_connections(user: AIAdminUser, db: DbSession) -> list[ConnectionWithModels]:
    connections = list((await db.scalars(select(LLMConnection).order_by(LLMConnection.name))).all())
    out = []
    for connection in connections:
        models = list((await db.scalars(
            select(LLMConnectionModel).where(LLMConnectionModel.connection_id == connection.id).order_by(LLMConnectionModel.label)
        )).all())
        out.append(ConnectionWithModels(
            id=connection.id, name=connection.name, base_url=connection.base_url,
            has_api_key=bool(connection.api_key_encrypted), enabled=connection.enabled,
            models=[ModelOut.model_validate(model) for model in models],
        ))
    return out


@router.post("", response_model=ConnectionOut, status_code=201)
async def create_connection(user: AIAdminUser, db: DbSession, body: ConnectionCreate) -> ConnectionOut:
    base_url = await validate_endpoint(body.base_url)
    connection = LLMConnection(
        name=body.name.strip(), base_url=base_url,
        api_key_encrypted=encrypt_credentials({"api_key": body.api_key}),
    )
    db.add(connection)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="A connection with this name already exists.") from exc
    await record_audit(db, actor_email=user.email, actor_user_id=user.id,
                       action="llm_connection.create", target_type="llm_connection", target_id=str(connection.id))
    await db.commit()
    await db.refresh(connection)
    return ConnectionOut(id=connection.id, name=connection.name, base_url=connection.base_url,
                         has_api_key=bool(connection.api_key_encrypted), enabled=connection.enabled)


@router.post("/{connection_id}/test", response_model=ConnectionTestOut)
async def test_connection(connection_id: uuid.UUID, user: AIAdminUser, db: DbSession) -> ConnectionTestOut:
    connection = await db.scalar(select(LLMConnection).where(LLMConnection.id == connection_id))
    if connection is None:
        raise HTTPException(status_code=404, detail="Model connection not found.")
    models = await _fetch_models(connection.base_url, _api_key(connection))
    return ConnectionTestOut(ok=True, models=models)


@router.post("/{connection_id}/models", response_model=ModelOut, status_code=201)
async def add_model(connection_id: uuid.UUID, user: AIAdminUser, db: DbSession, body: ModelCreate) -> ModelOut:
    connection = await db.scalar(select(LLMConnection).where(LLMConnection.id == connection_id, LLMConnection.enabled.is_(True)))
    if connection is None:
        raise HTTPException(status_code=404, detail="Enabled model connection not found.")
    available_models = await _fetch_models(connection.base_url, _api_key(connection))
    if body.external_model_id.strip() not in available_models:
        raise HTTPException(status_code=422, detail="Test the connection and choose a model ID reported by the endpoint.")
    model = LLMConnectionModel(
        tenant_id=get_current_tenant(), connection_id=connection.id,
        external_model_id=body.external_model_id.strip(), label=body.label.strip(),
        context_window=body.context_window, supports_tools=body.supports_tools,
    )
    db.add(model)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="That model is already added to this connection.") from exc
    await record_audit(db, actor_email=user.email, actor_user_id=user.id,
                       action="llm_connection.model_add", target_type="llm_model", target_id=str(model.id),
                       external_model_id=model.external_model_id)
    await db.commit()
    await db.refresh(model)
    return ModelOut.model_validate(model)


@router.delete("/{connection_id}", status_code=204)
async def delete_connection(connection_id: uuid.UUID, user: AIAdminUser, db: DbSession) -> None:
    connection = await db.scalar(select(LLMConnection).where(LLMConnection.id == connection_id))
    if connection is None:
        raise HTTPException(status_code=404, detail="Model connection not found.")
    await record_audit(db, actor_email=user.email, actor_user_id=user.id,
                       action="llm_connection.delete", target_type="llm_connection", target_id=str(connection.id))
    await db.delete(connection)
    await db.commit()
