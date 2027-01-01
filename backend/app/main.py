import asyncio
from contextlib import asynccontextmanager, suppress
import logging
import uuid
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.api.v1.analytics import router as analytics_router
from app.api.v1.api_keys import integrations_router, router as api_keys_router
from app.api.v1.audit import router as audit_router
from app.api.v1.auth import router as auth_router
from app.api.v1.blockchain import router as blockchain_router
from app.api.v1.cases import router as cases_router
from app.api.v1.consent import router as consent_router
from app.api.v1.decisions import router as decisions_router
from app.api.v1.documents import router as documents_router
from app.api.v1.reports import router as reports_router
from app.api.v1.retention import router as retention_router
from app.api.v1.risk_overrides import router as risk_overrides_router
from app.api.v1.screening import router as screening_router
from app.api.v1.security import router as security_router
from app.api.v1.settings import router as settings_router
from app.api.v1.trust_assessments import router as trust_assessments_router
from app.api.v1.users import router as users_router
from app.core.config import settings
from app.core.logging_utils import install_log_redaction
from app.core.rate_limiter import RateLimitMiddleware, distributed_rate_limiter
from app.database.session import AsyncSessionLocal, init_db
from app.services.ai.ocr_service import ocr_service
from app.services.security.pii_redactor import sanitize_exception_message, sanitize_log_value
from app.services.security.retention_service import retention_service
from sqlalchemy import text

logger = logging.getLogger("sentinel.app")
install_log_redaction()


async def _retention_scheduler_loop() -> None:
    interval = max(60, int(settings.RETENTION_JOB_INTERVAL_SECONDS))
    while True:
        await asyncio.sleep(interval)
        try:
            async with AsyncSessionLocal() as db:
                await retention_service.run_coordinated_purge(db, dry_run=False, force=False)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error("Scheduled retention job error: %s", sanitize_exception_message(exc))


@asynccontextmanager
async def lifespan(app: FastAPI):
    install_log_redaction()
    await init_db()
    retention_task = None
    if settings.ENVIRONMENT != "test" and settings.RETENTION_JOB_ENABLED:
        retention_task = asyncio.create_task(_retention_scheduler_loop())
    try:
        yield
    finally:
        if retention_task is not None:
            retention_task.cancel()
            with suppress(asyncio.CancelledError):
                await retention_task


app = FastAPI(
    title="SENTINEL ID — Forensic Intelligence API",
    description="AI-Based Fake Identity & Document Screening System | Ministry of Home Affairs | SIH26188",
    version=settings.VERSION,
    lifespan=lifespan,
    docs_url="/docs" if settings.EXPOSE_API_DOCS else None,
    redoc_url="/redoc" if settings.EXPOSE_API_DOCS else None,
    openapi_url="/openapi.json" if settings.EXPOSE_API_DOCS else None,
)

# Per-IP rate limiting runs inside CORSMiddleware so OPTIONS preflight passes and 429s keep CORS headers.
app.add_middleware(RateLimitMiddleware)

# Strict CORS Policy (never '*' with allow_credentials=True) — added after rate limiter so it is outermost.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "X-Requested-With", "X-API-Key"],
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    if settings.ENVIRONMENT == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    correlation_id = uuid.uuid4().hex[:12]
    safe_method = sanitize_log_value(request.method, 16)
    safe_path = sanitize_log_value(request.url.path, 256)
    logger.error(
        "Unhandled error [%s] on %s %s (%s)",
        correlation_id,
        safe_method,
        safe_path,
        sanitize_exception_message(exc),
    )
    return JSONResponse(
        status_code=500,
        content={
            "detail": "An internal processing error occurred.",
            "correlation_id": correlation_id,
        },
    )


# Include Routers
app.include_router(auth_router, prefix=settings.API_V1_STR)
app.include_router(cases_router, prefix=settings.API_V1_STR)
app.include_router(consent_router, prefix=settings.API_V1_STR)
app.include_router(decisions_router, prefix=settings.API_V1_STR)
app.include_router(documents_router, prefix=settings.API_V1_STR)
app.include_router(screening_router, prefix=settings.API_V1_STR)
app.include_router(blockchain_router, prefix=settings.API_V1_STR)
app.include_router(analytics_router, prefix=settings.API_V1_STR)
app.include_router(reports_router, prefix=settings.API_V1_STR)
app.include_router(audit_router, prefix=settings.API_V1_STR)
app.include_router(users_router, prefix=settings.API_V1_STR)
app.include_router(settings_router, prefix=settings.API_V1_STR)
app.include_router(api_keys_router, prefix=settings.API_V1_STR)
app.include_router(integrations_router, prefix=settings.API_V1_STR)
app.include_router(trust_assessments_router, prefix=settings.API_V1_STR)
app.include_router(retention_router, prefix=settings.API_V1_STR)
app.include_router(risk_overrides_router, prefix=settings.API_V1_STR)
app.include_router(security_router, prefix=settings.API_V1_STR)


@app.get("/health", tags=["Health"])
async def health_check():
    return {
        "status": "HEALTHY",
        "service": "SENTINEL ID Engine",
        "version": settings.VERSION,
        "security_domain": "Blockchain & Cybersecurity",
        "organization": "Ministry of Home Affairs",
        "problem_statement": "SIH26188",
    }


@app.get("/health/ready", tags=["Health"])
async def readiness_check():
    """Verify database connectivity, rate-limiter backend, and OCR runtime readiness."""
    db_ok = False
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT 1"))
            db_ok = True
    except Exception as exc:
        logger.error("Readiness database check failed: %s", type(exc).__name__)

    rl_health = await distributed_rate_limiter.get_health()
    ocr_health = ocr_service.get_runtime_status()

    redis_required_failed = bool(
        settings.READINESS_REQUIRE_REDIS and rl_health.get("redis_reachable") is not True
    )
    ready = db_ok and not redis_required_failed
    payload = {
        "status": "READY" if ready else "NOT_READY",
        "database": "HEALTHY" if db_ok else "UNAVAILABLE",
        "rate_limiter": {
            "status": rl_health["status"],
            "mode": rl_health["configured_mode"],
            "redis_reachable": rl_health["redis_reachable"],
            "degraded_fallback_active": rl_health["degraded_fallback_active"],
        },
        "ocr_runtime": {
            "pdf_native_extraction_ready": ocr_health["pdf_native_extraction_ready"],
            "image_ocr_ready": ocr_health["image_ocr_ready"],
        },
    }
    return JSONResponse(status_code=200 if ready else 503, content=payload)
