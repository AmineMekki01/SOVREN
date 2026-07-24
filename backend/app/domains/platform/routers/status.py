"""Platform-plane endpoint: shared infrastructure health.

Split out of admin_status.py -- Postgres/Qdrant/Redis are infrastructure
shared across every tenant, not something a customer admin can act on, and
exposing it to them leaks details of our backend. Only Sovren staff need
this view.
"""
import asyncio

from fastapi import APIRouter

from app.api.deps import PlatformStaff
from app.api.health import _check_db, _check_qdrant, _check_redis
from app.core.config import settings

router = APIRouter(prefix="/platform/status", tags=["platform"])


@router.get("")
async def get_platform_status(user: PlatformStaff) -> dict:
    """Real-time health of the infrastructure services underlying every tenant."""
    db_result, qdrant_result, redis_result = await asyncio.gather(
        _check_db(), _check_qdrant(), _check_redis()
    )

    services = {
        "database": db_result,
        "qdrant": qdrant_result,
        "redis": redis_result,
    }
    all_ok = all(d["status"] == "ok" for d in services.values())

    return {
        "status": "ok" if all_ok else "degraded",
        "service": settings.app_name,
        "environment": settings.environment,
        "services": services,
    }
