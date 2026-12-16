"""FastAPI application factory."""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from agentforge import __version__
from agentforge.core.config import get_settings
from agentforge.core.db import check_database, dispose_engines
from agentforge.core.errors import AgentForgeError
from agentforge.core.logging import configure_logging, request_id_var
from agentforge.domain.states import IllegalTransitionError

log = logging.getLogger("agentforge")


def _error_body(
    request: Request, code: str, message: str, details: object | None = None
) -> dict[str, object]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
            "request_id": getattr(request.state, "request_id", None),
        }
    }


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        log.info("agentforge api starting", extra={"extra_fields": {"environment": settings.environment}})
        yield
        dispose_engines()

    app = FastAPI(
        title="AgentForge API",
        version=__version__,
        description="The Agentforce Implementation Factory — multi-tenant API.",
        lifespan=lifespan,
        docs_url="/api/docs" if settings.environment != "production" else None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Organization-Id",
            "Idempotency-Key",
            "X-Request-ID",
        ],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        if len(rid) > 64:
            rid = uuid.uuid4().hex
        request.state.request_id = rid
        token = request_id_var.set(rid)
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers["X-Request-ID"] = rid
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(AgentForgeError)
    async def handle_domain_error(request: Request, exc: AgentForgeError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code, content=_error_body(request, exc.code, exc.message, exc.details)
        )

    @app.exception_handler(IllegalTransitionError)
    async def handle_illegal_transition(request: Request, exc: IllegalTransitionError) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content=_error_body(request, "ILLEGAL_TRANSITION", str(exc), {"machine": exc.machine}),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        problems = [
            {"loc": [str(p) for p in e["loc"]], "message": e["msg"], "type": e["type"]} for e in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content=_error_body(
                request, "VALIDATION_FAILED", "The request is invalid.", {"errors": problems}
            ),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error", exc_info=exc)
        return JSONResponse(
            status_code=500, content=_error_body(request, "INTERNAL_ERROR", "An unexpected error occurred.")
        )

    health = APIRouter(prefix="/health", tags=["health"])

    @health.get("/live")
    def live() -> dict[str, str]:
        return {"status": "ok"}

    @health.get("/ready")
    def ready() -> JSONResponse:
        checks: dict[str, str] = {}
        try:
            check_database()
            checks["database"] = "ok"
        except Exception:
            checks["database"] = "unavailable"
        ok = all(v == "ok" for v in checks.values())
        return JSONResponse(
            status_code=200 if ok else 503, content={"status": "ok" if ok else "degraded", "checks": checks}
        )

    app.include_router(health)
    app.include_router(_api_router(), prefix="/api/v1")
    return app


def _api_router() -> APIRouter:
    from agentforge.modules.audit.router import router as audit_router
    from agentforge.modules.clients.router import router as clients_router
    from agentforge.modules.deployments.router import router as deployments_router
    from agentforge.modules.design.router import router as design_router
    from agentforge.modules.generation.router import router as generation_router
    from agentforge.modules.jobs.router import router as jobs_router
    from agentforge.modules.projects.router import router as projects_router
    from agentforge.modules.reports.router import router as reports_router
    from agentforge.modules.salesforce.router import router as salesforce_router
    from agentforge.modules.tenancy.router import router as tenancy_router
    from agentforge.modules.testing.router import router as testing_router
    from agentforge.modules.validation.router import router as validation_router

    api = APIRouter()
    for r in (
        tenancy_router,
        audit_router,
        jobs_router,
        clients_router,
        salesforce_router,
        projects_router,
        design_router,
        generation_router,
        validation_router,
        testing_router,
        deployments_router,
        reports_router,
    ):
        api.include_router(r)
    return api


app = create_app()
