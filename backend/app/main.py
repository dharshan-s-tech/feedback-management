from __future__ import annotations
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager

from arq.constants import default_queue_name, health_check_key_suffix
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.body_limit import BodySizeLimitMiddleware
from app.core.config import settings
from app.core.logging import configure_logging
from app.core.security import get_redis
from app.db.seed import seed_initial_data
from app.db.session import AsyncSessionLocal, engine
from app.modules.audit_logging.router import router as audit_router
from app.modules.auth.router import create_first_super_admin, router as auth_router
from app.modules.auth.two_factor import router as two_factor_router
from app.modules.email_ingestion.router import router as email_ingestion_router
from app.modules.email_notifications.router import router as email_notifications_router
from app.modules.evidence_vault.router import router as evidence_router
from app.modules.projects.router import router as projects_router
from app.modules.rbac.router import router as rbac_router
from app.modules.tickets.router import router as tickets_router


configure_logging()
logger = logging.getLogger("opsdesk.http")

_REQUEST_ID_RE = re.compile(r"[A-Za-z0-9._-]{8,64}")


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with AsyncSessionLocal() as db:
        await seed_initial_data(db)
        if settings.BOOTSTRAP_ADMIN_EMAIL and settings.BOOTSTRAP_ADMIN_PASSWORD:
            created = await create_first_super_admin(
                db,
                name=settings.BOOTSTRAP_ADMIN_NAME,
                email=settings.BOOTSTRAP_ADMIN_EMAIL,
                password=settings.BOOTSTRAP_ADMIN_PASSWORD,
            )
            if created:
                logger.info("Created the first Super Admin from BOOTSTRAP_ADMIN_* settings")
    yield
    await get_redis().aclose()
    await engine.dispose()


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Dynamic Multi-Space Project, Manual Feedback & Business Support Platform",
    lifespan=lifespan,
    docs_url="/docs" if settings.docs_enabled else None,
    redoc_url="/redoc" if settings.docs_enabled else None,
    openapi_url="/openapi.json" if settings.docs_enabled else None,
)

app.add_middleware(
    BodySizeLimitMiddleware,
    default_limit=settings.MAX_JSON_BODY_BYTES,
    # Multipart framing needs a little room on top of the file itself
    overrides={f"{settings.API_V1_STR}/evidence/upload": settings.MAX_UPLOAD_SIZE_BYTES + 1024 * 1024},
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
)


@app.exception_handler(IntegrityError)
async def handle_integrity_error(request: Request, exc: IntegrityError):
    """Unique races and dangling references are caller errors; never echo SQL details."""
    logger.warning("Integrity error on %s %s: %s", request.method, request.url.path, type(exc.orig).__name__)
    return JSONResponse(
        status_code=409, content={"detail": "The request conflicts with existing data or references a missing record"}
    )


@app.exception_handler(DBAPIError)
async def handle_database_error(request: Request, exc: DBAPIError):
    """PostgreSQL cannot store the value (SQLSTATE class 22), for example text with a null character."""
    if not str(getattr(exc.orig, "sqlstate", None) or "").startswith("22"):
        raise exc
    logger.warning("Data error on %s %s: %s", request.method, request.url.path, type(exc.orig).__name__)
    return JSONResponse(status_code=400, content={"detail": "The request contains characters or values that cannot be stored"})


@app.exception_handler(RequestValidationError)
async def handle_validation_error(_: Request, exc: RequestValidationError):
    """Never sends the rejected input back: it may be a password, or bytes that are not valid text."""
    problems = [{"type": e["type"], "loc": e["loc"], "msg": e["msg"]} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": problems})


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    supplied_id = request.headers.get("x-request-id", "")
    req_id = supplied_id if _REQUEST_ID_RE.fullmatch(supplied_id) else str(uuid.uuid4())
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("Unhandled error on %s %s request_id=%s", request.method, request.url.path, req_id)
        response = JSONResponse(status_code=500, content={"detail": "Internal server error", "request_id": req_id})
    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    headers = response.headers
    headers["X-Request-ID"] = req_id
    headers["X-Content-Type-Options"] = "nosniff"
    headers["X-Frame-Options"] = "DENY"
    headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    if request.url.path.startswith(settings.API_V1_STR):
        headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        headers.setdefault("Cache-Control", "no-store")
    if settings.effective_cookie_secure and settings.HSTS_MAX_AGE_SECONDS:
        headers["Strict-Transport-Security"] = f"max-age={settings.HSTS_MAX_AGE_SECONDS}; includeSubDomains"
    logger.info(
        "%s %s status=%s duration_ms=%s request_id=%s",
        request.method,
        request.url.path,
        response.status_code,
        elapsed_ms,
        req_id,
    )
    return response


app.include_router(auth_router, prefix=settings.API_V1_STR)
app.include_router(two_factor_router, prefix=settings.API_V1_STR)
app.include_router(rbac_router, prefix=settings.API_V1_STR)
app.include_router(projects_router, prefix=settings.API_V1_STR)
app.include_router(tickets_router, prefix=settings.API_V1_STR)
app.include_router(email_ingestion_router, prefix=settings.API_V1_STR)
app.include_router(email_notifications_router, prefix=settings.API_V1_STR)
app.include_router(evidence_router, prefix=settings.API_V1_STR)
app.include_router(audit_router, prefix=settings.API_V1_STR)


async def _dependency_status() -> tuple[bool, bool, bool]:
    db_ok = redis_ok = worker_ok = False
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT 1"))
            db_ok = True
    except Exception as exc:
        logger.error("Health check: PostgreSQL unavailable: %s", type(exc).__name__)
    try:
        redis_ok = bool(await get_redis().ping())
        # The worker renews this key; it expires shortly after the worker stops
        worker_ok = bool(await get_redis().exists(default_queue_name + health_check_key_suffix))
    except Exception as exc:
        logger.error("Health check: Redis unavailable: %s", type(exc).__name__)
    return db_ok, redis_ok, worker_ok


@app.get(f"{settings.API_V1_STR}/health/live", tags=["Health"])
async def liveness():
    """The process is up. Does not touch dependencies."""
    return {"status": "alive"}


@app.get(f"{settings.API_V1_STR}/health", tags=["Health"])
async def health_check():
    """
    Readiness: answers 503 while PostgreSQL or Redis is unreachable. A stopped worker is only reported,
    because the site works without it; emails and automatic updates wait until it is back.
    """
    db_ok, redis_ok, worker_ok = await _dependency_status()
    ready = db_ok and redis_ok
    return JSONResponse(
        status_code=200 if ready else 503,
        content={
            "status": "healthy" if ready else "degraded",
            "service": settings.PROJECT_NAME,
            "version": settings.VERSION,
            "postgres": db_ok,
            "redis": redis_ok,
            "worker": worker_ok,
            "ai_enabled": False,
        },
    )
