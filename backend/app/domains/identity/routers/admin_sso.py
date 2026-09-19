"""Admin SSO settings API."""
from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import AdminUser, DbSession
from app.core.public_https import UnsafeEndpointError
from app.models import TenantSSOConfig
from app.domains.identity.schemas import SSOSettingsOut, SSOSettingsUpdate, SSOTestRequest, SSOTestResult
from app.domains.identity.sso import encrypt_client_secret, fetch_discovery_document, validate_issuer_url

router = APIRouter(prefix="/admin/sso-settings", tags=["admin"])

def _to_out(row: TenantSSOConfig) -> SSOSettingsOut:
    return SSOSettingsOut(
        provider_name=row.provider_name,
        client_id=row.client_id,
        client_secret_set=bool(row.client_secret_encrypted),
        issuer_url=row.issuer_url,
        enabled=row.enabled,
    )


async def _get_or_create(db: DbSession, user: AdminUser) -> TenantSSOConfig:
    if user.tenant_id is None:
        raise HTTPException(status_code=400, detail="Admin user has no tenant")

    row = await db.scalar(
        select(TenantSSOConfig).where(TenantSSOConfig.tenant_id == user.tenant_id)
    )
    if row is None:
        row = TenantSSOConfig(tenant_id=user.tenant_id)
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return row


@router.get("", response_model=SSOSettingsOut)
async def get_sso_settings(user: AdminUser, db: DbSession) -> SSOSettingsOut:
    return _to_out(await _get_or_create(db, user))


@router.put("", response_model=SSOSettingsOut)
async def update_sso_settings(
    user: AdminUser, db: DbSession, body: SSOSettingsUpdate,
) -> SSOSettingsOut:
    row = await _get_or_create(db, user)
    try:
        issuer_url = await validate_issuer_url(body.issuer_url)
    except UnsafeEndpointError:
        raise HTTPException(
            status_code=422,
            detail="Use a public HTTPS identity-provider issuer on port 443.",
        ) from None
    row.provider_name = body.provider_name
    row.client_id = body.client_id
    row.issuer_url = issuer_url
    row.enabled = body.enabled
    if body.client_secret:
        row.client_secret_encrypted = encrypt_client_secret(body.client_secret)
    await db.commit()
    await db.refresh(row)
    return _to_out(row)


@router.post("/test", response_model=SSOTestResult)
async def test_sso_connection(user: AdminUser, db: DbSession, body: SSOTestRequest) -> SSOTestResult:
    """Fetch-only: confirms the issuer's discovery document is reachable
    and well-formed, before any real user tries to log in through it. Does
    not require the config to be saved or enabled first."""
    doc = await fetch_discovery_document(body.issuer_url)
    if doc is None:
        return SSOTestResult(ok=False)
    return SSOTestResult(ok=True)
