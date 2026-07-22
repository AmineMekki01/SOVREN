from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.agents.runtime import AgentRuntime
from app.api.access_requests import router as access_requests_router
from app.api.admin_agent_templates import router as admin_agent_templates_router
from app.api.admin_agents import router as admin_agents_router
from app.api.admin_skills import router as admin_skills_router
from app.api.admin_llm_settings import router as admin_llm_settings_router
from app.api.admin_sso import router as admin_sso_router
from app.api.admin_status import router as admin_status_router
from app.api.admin_traces import router as admin_traces_router
from app.api.admin_upload_settings import router as admin_upload_settings_router
from app.api.admin_usage import router as admin_usage_router
from app.api.agent_eval import router as agent_eval_router
from app.api.agent_memory import router as agent_memory_router
from app.api.agent_workflows import router as agent_workflows_router
from app.api.admin_users import router as admin_users_router
from app.api.admin_audit_log import router as admin_audit_log_router
from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.chat_upload import router as chat_upload_router
from app.api.chat_ws import router as chat_ws_router
from app.api.connector_browse import router as connector_browse_router
from app.api.feedback import router as feedback_router
from app.api.connector_credentials import router as connector_credentials_router
from app.api.conversation_folders import router as conversation_folders_router
from app.api.conversations import router as conversations_router
from app.api.users_me import router as users_me_router
from app.api.health import router as health_router
from app.api.issue_reports import router as issue_reports_router
from app.api.knowledge_sources import router as knowledge_sources_router
from app.api.platform_access_requests import router as platform_access_requests_router
from app.api.platform_issue_reports import router as platform_issue_reports_router
from app.api.platform_status import router as platform_status_router
from app.api.platform_tenants import router as platform_tenants_router
from app.api.secrets import router as secrets_router
from app.core.config import settings
from app.core.logging import configure_logging, get_logger
from app.core.rate_limit import limiter
from app.core.tenant_middleware import TenantMiddleware
from app.services.rag import get_rag_service

configure_logging()
logger = get_logger(__name__)


def _check_model_credentials() -> None:
    """Warn loudly if catalogue models have no configured API key.

    Tests cannot catch this, they never make real calls, so a model whose
    key is missing fails at first use, in front of a customer. The default
    model is fatal-by-log because every agent falls back to it.
    """
    from app.agents.catalogue import (
        CATALOGUE,
        DEFAULT_MODEL,
        get_entry,
        is_available,
        models_for_profile,
    )

    default = get_entry(DEFAULT_MODEL)
    if default is None:
        logger.error("DEFAULT_MODEL %r is not in the catalogue", DEFAULT_MODEL)
    elif not is_available(default):
        logger.error(
            "DEFAULT_MODEL %r needs %s, which is NOT configured. Every agent "
            "without an explicit model will fail on first call. Set the key, "
            "or point DEFAULT_MODEL at an available model.",
            DEFAULT_MODEL,
            default.api_key_setting.upper(),
        )

    for profile in ("eu_sovereign", "frontier_eu_resident"):
        if not models_for_profile(profile, only_available=True):
            logger.warning(
                "Sovereignty profile %r has no usable models -- every key it "
                "needs is unset. Tenants on this profile cannot chat.",
                profile,
            )

    unusable = [e.id for e in CATALOGUE if not is_available(e)]
    if unusable:
        logger.info("Models hidden (no API key configured): %s", ", ".join(unusable))


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application startup and shutdown lifecycle."""
    _check_model_credentials()
    runtime = AgentRuntime()
    try:
        await runtime.startup()
        logger.info("Agent runtime started")
    except Exception:
        logger.exception("Agent runtime failed to start - chat endpoints will 503")
    app.state.runtime = runtime

    rag = get_rag_service()
    try:
        await rag.ensure_collection()
        logger.info("RAG collection ready")
    except Exception:
        logger.exception("RAG collection init failed")
    app.state.rag = rag

    try:
        from app.services.memory import ensure_memories_collection
        await ensure_memories_collection()
        logger.info("Memories Qdrant collection ready")
    except Exception:
        logger.exception("Memories collection init failed")

    try:
        from app.services.langfuse_admin import sync_model_pricing
        sync_model_pricing()
    except Exception:
        logger.exception("Langfuse model pricing sync failed at startup")

    yield
    await runtime.shutdown()
    await rag.close()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )

    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(SlowAPIMiddleware)
    app.add_middleware(TenantMiddleware)

    Instrumentator().instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)

    app.include_router(health_router, prefix="/api")
    app.include_router(access_requests_router, prefix="/api")
    app.include_router(platform_access_requests_router, prefix="/api")
    app.include_router(platform_tenants_router, prefix="/api")
    app.include_router(platform_status_router, prefix="/api")
    app.include_router(platform_issue_reports_router, prefix="/api")
    app.include_router(issue_reports_router, prefix="/api")
    app.include_router(auth_router, prefix="/api")
    app.include_router(conversations_router, prefix="/api")
    app.include_router(conversation_folders_router, prefix="/api")
    app.include_router(users_me_router, prefix="/api")
    app.include_router(chat_router, prefix="/api")
    app.include_router(chat_upload_router, prefix="/api")
    app.include_router(chat_ws_router, prefix="/api")
    app.include_router(agent_memory_router, prefix="/api")
    app.include_router(admin_agents_router, prefix="/api")
    app.include_router(admin_skills_router, prefix="/api")
    app.include_router(admin_agent_templates_router, prefix="/api")
    app.include_router(admin_usage_router, prefix="/api")
    app.include_router(agent_eval_router, prefix="/api")
    app.include_router(agent_workflows_router, prefix="/api")
    app.include_router(admin_users_router, prefix="/api")
    app.include_router(admin_audit_log_router, prefix="/api")
    app.include_router(admin_status_router, prefix="/api")
    app.include_router(admin_upload_settings_router, prefix="/api")
    app.include_router(admin_llm_settings_router, prefix="/api")
    app.include_router(admin_sso_router, prefix="/api")
    app.include_router(admin_traces_router, prefix="/api")
    app.include_router(knowledge_sources_router, prefix="/api")
    app.include_router(feedback_router, prefix="/api")
    app.include_router(connector_credentials_router, prefix="/api")
    app.include_router(secrets_router, prefix="/api")
    app.include_router(connector_browse_router, prefix="/api")

    return app


app = create_app()
