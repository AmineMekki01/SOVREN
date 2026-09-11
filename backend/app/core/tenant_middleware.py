"""Sets the request's tenant from the signed JWT claim or the API key hash,
before any route dependency (notably get_db) runs, so the DB session can scope
RLS correctly."""
import uuid

from sqlalchemy import select
from starlette.responses import JSONResponse

from app.core.security import decode_access_token
from app.core.tenant_context import reset_current_tenant, set_current_tenant
from app.domains.agents.api_keys import hash_api_key, is_api_key
from app.models.agent_api_key import AgentApiKey


class TenantMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        token = None
        for name, value in scope.get("headers", []):
            if name == b"authorization" and value.startswith(b"Bearer "):
                raw = value[7:].decode()
                if is_api_key(raw):
                    key_row = await _lookup_api_key(raw)
                    if key_row is None:
                        response = JSONResponse(
                            {"detail": "Invalid or revoked API key"}, status_code=401
                        )
                        await response(scope, receive, send)
                        return
                    scope.setdefault("state", {})["api_key"] = key_row
                    token = set_current_tenant(key_row.tenant_id)
                else:
                    try:
                        payload = decode_access_token(raw)
                        tid = payload.get("tenant_id")
                        if not tid:
                            raise ValueError("token has no tenant_id claim")
                        token = set_current_tenant(uuid.UUID(tid))
                    except Exception:
                        response = JSONResponse(
                            {"detail": "Invalid or expired token"}, status_code=401
                        )
                        await response(scope, receive, send)
                        return
                break

        try:
            await self.app(scope, receive, send)
        finally:
            if token is not None:
                reset_current_tenant(token)


async def _lookup_api_key(raw: str) -> AgentApiKey | None:
    """Look up the API key row, returning None if unknown or revoked. Also
    stamps last_used_at. Runs via the unscoped session factory because no
    tenant is in context yet -- this is the whole point."""
    from datetime import UTC, datetime

    from app.db.session import async_session_factory

    key_hash = hash_api_key(raw)
    async with async_session_factory() as session:
        row = await session.scalar(
            select(AgentApiKey).where(
                AgentApiKey.key_hash == key_hash,
                AgentApiKey.revoked_at.is_(None),
            )
        )
        if row is None:
            return None
        row.last_used_at = datetime.now(UTC)
        await session.commit()
        return row
