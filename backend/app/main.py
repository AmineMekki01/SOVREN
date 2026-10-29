from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_fastapi_instrumentator import Instrumentator
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.domains.agents.runtime.loader import AgentRuntime
from app.api.router import api_router
from app.core.config import settings
from app.core.errors import ErrorCode, AppError, classify_exception, public_error
from app.core.logging import configure_logging, get_logger
from app.core.rate_limit import limiter
from app.core.tenant_middleware import TenantMiddleware
from app.domains.knowledge.services.rag import _reset_rag_service, get_rag_service

configure_logging()
logger = get_logger(__name__)


async def _app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
    error = exc.public
    return JSONResponse(error.payload(), status_code=error.status_code)


async def _http_error_handler(_request: Request, exc: HTTPException) -> JSONResponse:
    error = classify_exception(exc)
    payload: dict = error.payload()
    if isinstance(exc.detail, dict):
        message = exc.detail.get("message")
        if isinstance(message, str):
            error = public_error(
                error.code,
                detail=message,
                retryable=error.retryable,
                status_code=error.status_code,
            )
            payload = error.payload()
        payload["context"] = exc.detail
    return JSONResponse(payload, status_code=error.status_code, headers=exc.headers)


async def _validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
    error = public_error(ErrorCode.INVALID_REQUEST, status_code=422)
    issues = [
        {"loc": issue.get("loc", ()), "msg": issue.get("msg", "Invalid value"), "type": issue.get("type")}
        for issue in exc.errors()
    ]
    return JSONResponse(
        {**error.payload(), "issues": issues},
        status_code=error.status_code,
    )


async def _rate_limit_error_handler(_request: Request, _exc: RateLimitExceeded) -> JSONResponse:
    error = public_error(
        ErrorCode.INVALID_REQUEST,
        detail="Too many requests. Please try again shortly.",
        retryable=True,
        status_code=429,
    )
    return JSONResponse(error.payload(), status_code=error.status_code)


async def _unexpected_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled request error", exc_info=exc)
    error = public_error(ErrorCode.INTERNAL_ERROR)
    return JSONResponse(error.payload(), status_code=error.status_code)


def _check_model_credentials() -> None:
    """Warn loudly if catalogue models have no configured API key.

    Tests cannot catch this, they never make real calls, so a model whose
    key is missing fails at first use, in front of a customer. The default
    model is fatal-by-log because every agent falls back to it.
    """
    from app.domains.agents.runtime.catalogue import (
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
    from app.db.session import async_session_factory
    from app.domains.platform.services.catalogue_store import load_catalogue
    async with async_session_factory() as session:
        await load_catalogue(session)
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
        from app.domains.agents.services.memory import ensure_memories_collection
        await ensure_memories_collection()
        logger.info("Memories Qdrant collection ready")
    except Exception:
        logger.exception("Memories collection init failed")

    try:
        from app.domains.usage.services.langfuse_admin import sync_model_pricing
        sync_model_pricing()
    except Exception:
        logger.exception("Langfuse model pricing sync failed at startup")

    try:
        yield
    finally:
        from app.domains.agents.background import drain_background
        leftover = await drain_background(timeout=10.0)
        if leftover:
            logger.warning("Shutdown: %d background tasks still running", leftover)
        try:
            await runtime.shutdown()
        finally:
            from app.domains.agents.services.memory import close_memory_embeddings
            try:
                await close_memory_embeddings()
            finally:
                await rag.close()
                _reset_rag_service(rag)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/api/docs" if settings.enable_api_docs else None,
        openapi_url="/api/openapi.json" if settings.enable_api_docs else None,
        lifespan=lifespan,
    )

    app.state.limiter = limiter
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(HTTPException, _http_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(RateLimitExceeded, _rate_limit_error_handler)
    app.add_exception_handler(Exception, _unexpected_error_handler)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(SlowAPIMiddleware)
    app.add_middleware(TenantMiddleware)

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
        if request.url.scheme == "https":
            response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        return response

    Instrumentator().instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)

    app.include_router(api_router, prefix="/api")

    return app


app = create_app()
