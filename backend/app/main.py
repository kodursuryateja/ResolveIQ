"""ResolveIQ API entrypoint."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import settings
from .routers import (
    admin,
    approvals,
    assistant,
    audit,
    auth,
    billing,
    evaluations,
    integrations,
    investigations,
    knowledge,
    notifications,
    system,
)
from .seed import bootstrap
from .security import rate_limiter

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s :: %(message)s",
)
logger = logging.getLogger("resolveiq")

_PLACEHOLDER_SECRETS = {
    "dev-only-insecure-secret-change-me",
    "change-me-before-deploying",
    "change-me-to-a-long-random-string",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("starting %s (env=%s, llm_configured=%s)", settings.app_name, settings.environment,
                settings.llm_configured)
    if settings.is_production and (
        settings.secret_key in _PLACEHOLDER_SECRETS or len(settings.secret_key) < 32
    ):
        logger.warning(
            "SECRET_KEY is a placeholder or too short. Generate a unique value before "
            "exposing this deployment: python -c \"import secrets; print(secrets.token_urlsafe(48))\""
        )
    if settings.is_production and settings.seed_demo_users and settings.allow_demo_seeding_in_production:
        logger.warning(
            "Demonstration accounts are explicitly enabled in production "
            "(ALLOW_DEMO_SEEDING_IN_PRODUCTION=true). This stack must never handle real data."
        )
    bootstrap()

    # Workflow state must survive a restart on an ephemeral cloud filesystem.
    from .agents.graph import (
        close_checkpoint_pool,
        setup_checkpoint_tables,
        using_postgres_checkpoints,
    )

    setup_checkpoint_tables()
    logger.info(
        "workflow checkpoints: %s",
        "postgresql" if using_postgres_checkpoints() else "sqlite",
    )

    yield
    # Graceful shutdown: give in-flight workflows a bounded window to checkpoint.
    from .agents.workflow import active_count, shutdown_worker_pool

    for _ in range(20):
        if active_count() == 0:
            break
        await asyncio.sleep(0.25)
    shutdown_worker_pool(wait=False)
    close_checkpoint_pool()
    logger.info("shutting down %s (active workflows=%s)", settings.app_name, active_count())


app = FastAPI(
    title="ResolveIQ API",
    description=(
        "Agentic AI for enterprise IT incident investigation and resolution. "
        "Stateful LangGraph workflow with enterprise RAG, real external tools, "
        "human-in-the-loop approval, claim verification and measured evaluation."
    ),
    version=system.VERSION,
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "Last-Event-ID"],
    expose_headers=["X-Request-ID"],
)


@app.middleware("http")
async def observability_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    started = time.perf_counter()
    path = request.url.path

    # Coarse global rate limit (auth endpoints have their own stricter limit).
    client_ip = request.client.host if request.client else "unknown"
    if path.startswith("/api") and not path.startswith("/api/health") and not path.startswith("/api/ready"):
        if not rate_limiter.allow(f"http:{client_ip}"):
            return JSONResponse(
                status_code=429,
                content={"error": {"code": "rate_limited", "message": "Too many requests. Slow down."},
                         "request_id": request_id},
            )

    response = await call_next(request)
    duration = int((time.perf_counter() - started) * 1000)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Response-Time-ms"] = str(duration)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    # The SPA loads only same-origin bundles/assets.  Inline styles are required
    # by the design system's runtime style attributes; no inline scripts or
    # third-party origins are permitted.  FastAPI's generated Swagger/ReDoc
    # pages load their own CDN assets, so they are exempt from this policy.
    if not (path.startswith("/api/docs") or path.startswith("/api/redoc")):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'self'; frame-ancestors 'none'; "
            "img-src 'self' data:; font-src 'self' data:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "connect-src 'self'; object-src 'none'; form-action 'self'"
        )
    if path.startswith("/api"):
        logger.info("%s %s -> %s in %sms", request.method, path, response.status_code, duration)
    return response


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    detail = exc.detail
    if isinstance(detail, dict):
        message = detail.get("message", "Request failed")
        extra = detail
    else:
        message = str(detail)
        extra = None
    payload = {
        "error": {
            "code": f"http_{exc.status_code}",
            "message": message,
        },
        "request_id": request.headers.get("X-Request-ID"),
    }
    if extra:
        payload["error"]["detail"] = extra
    return JSONResponse(status_code=exc.status_code, content=payload, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    errors = exc.errors()[:10]
    fields = [
        {"loc": ".".join(str(p) for p in e.get("loc", [])), "msg": e.get("msg")}
        for e in errors
    ]

    field_labels = {
        "name": "Full name",
        "email": "Work email",
        "password": "Password",
        "organization_code": "Organisation",
        "job_title_id": "Job title",
        "custom_job_title": "Job title",
        "title": "Job title",
    }

    def friendly(e: dict) -> str:
        loc = ".".join(str(p) for p in e.get("loc", []))
        key = loc.split(".")[-1]
        label = field_labels.get(key, key.replace("_", " ").capitalize() or "Request")
        msg = str(e.get("msg") or "is invalid")
        if e.get("type") == "missing":
            return f"{label} is required."
        if e.get("type") == "string_too_short":
            limit = (e.get("ctx") or {}).get("min_length")
            if limit is not None:
                return f"{label} must be at least {limit} characters long."
        if e.get("type") == "string_too_long":
            limit = (e.get("ctx") or {}).get("max_length")
            if limit is not None:
                return f"{label} must be {limit} characters or fewer."
        if e.get("type") == "string_type":
            return f"{label} must be text."
        return f"{label}: {msg[0].lower() + msg[1:] if msg else 'is invalid'}."

    message = friendly(errors[0]) if errors else "The request payload is invalid."

    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "validation_error",
                "message": message,
                "fields": fields,
            },
            "request_id": request.headers.get("X-Request-ID"),
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("unhandled error on %s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "internal_error",
                "message": "An internal error occurred. The operation may be retried safely.",
            },
            "request_id": request.headers.get("X-Request-ID"),
        },
    )


api = settings.api_prefix
app.include_router(system.router, prefix=api)
app.include_router(auth.router, prefix=api)
app.include_router(admin.router, prefix=api)
app.include_router(investigations.router, prefix=api)
app.include_router(approvals.router, prefix=api)
app.include_router(knowledge.router, prefix=api)
app.include_router(notifications.router, prefix=api)
app.include_router(billing.router, prefix=api)
app.include_router(evaluations.router, prefix=api)
app.include_router(audit.router, prefix=api)
app.include_router(integrations.router, prefix=api)
app.include_router(assistant.router, prefix=api)

class SPAStaticFiles(StaticFiles):
    """Serve the React build with client-side routing fallback.

    Real asset requests keep their honest 404; only extension-less paths fall
    back to ``index.html`` so a hard refresh on ``/investigations/:id`` works.
    """

    async def get_response(self, path: str, scope):
        request_path = str(scope.get("path", ""))
        is_api = request_path == "/api" or request_path.startswith("/api/")
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code == 404 and "." not in Path(path).name and not is_api:
                return await super().get_response("index.html", scope)
            raise
        if response.status_code == 404 and "." not in Path(path).name and not is_api:
            return await super().get_response("index.html", scope)
        return response


# Serve the built frontend when it exists (single-image deployment).
_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if _dist.exists():
    app.mount("/", SPAStaticFiles(directory=str(_dist), html=True), name="frontend")
