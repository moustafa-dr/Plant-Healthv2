"""Application entry point.

Run locally from the ``backend/`` directory::

    uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

Swagger UI is then available at ``/docs`` and OpenAPI JSON at
``/openapi.json``. All business endpoints are versioned under ``/api/v1``.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.endpoints.health import alias_router as health_alias_router
from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError, error_body
from app.core.logging import setup_logging
from app.core.middleware import RequestProtectionMiddleware
from app.services.ai_provider.base import AIProvider
from app.services.ai_provider.factory import build_provider
from app.services.assistant_service import AssistantService
from app.services.health_service import HealthService
from app.services.scan_service import ScanService
from app.services.scan_store import ScanStore

logger = logging.getLogger("app.main")

_HTTP_ERROR_MAP: dict[int, tuple[str, str]] = {
    400: ("BAD_REQUEST", "The request could not be understood."),
    401: ("UNAUTHORIZED", "Authentication is required."),
    403: ("FORBIDDEN", "Access to this resource is forbidden."),
    404: ("NOT_FOUND", "The requested resource was not found."),
    405: ("METHOD_NOT_ALLOWED", "This method is not allowed for the requested resource."),
    413: ("REQUEST_TOO_LARGE", "The request is too large."),
    429: ("RATE_LIMITED", "Too many requests. Please try again shortly."),
    500: ("INTERNAL_ERROR", "An unexpected error occurred. Please try again later."),
    503: ("SERVICE_UNAVAILABLE", "The service is temporarily unavailable."),
}


def create_app(
    settings: Settings | None = None,
    provider: AIProvider | None = None,
) -> FastAPI:
    """Build a configured FastAPI application.

    ``settings`` and ``provider`` are injectable for testing (mock/failing
    providers, low rate limits, …) without touching environment variables.
    """
    settings = settings or get_settings()
    setup_logging(settings.log_level)
    provider = provider or build_provider(settings)
    scan_store = ScanStore(settings.database_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info(
            "Starting %s v%s (environment=%s, ai_provider=%s)",
            settings.app_name,
            settings.app_version,
            settings.environment,
            provider.provider_name,
        )
        if not scan_store.initialize():
            logger.warning(
                "SQLite scan store could not be initialized; scan sync endpoints "
                "will return 503 until the database becomes reachable."
            )
        try:
            yield
        finally:
            await provider.aclose()
            scan_store.close()
            logger.info("Shutting down %s", settings.app_name)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
        docs_url="/docs",
        openapi_url="/openapi.json",
    )
    app.state.settings = settings
    app.state.ai_provider = provider
    app.state.assistant_service = AssistantService(provider)
    app.state.scan_store = scan_store
    app.state.scan_service = ScanService(scan_store)
    app.state.health_service = HealthService(
        settings, provider.provider_name, scan_store=scan_store
    )

    # Request protection (size limit + rate limiting) is added first so CORS
    # wraps it and error responses still carry CORS headers.
    app.add_middleware(
        RequestProtectionMiddleware,
        protected_path=f"{settings.api_v1_prefix}/assistant/chat",
        additional_protected_paths=(f"{settings.api_v1_prefix}/scans/sync",),
        rate_limit_requests=settings.rate_limit_requests,
        rate_limit_window_seconds=settings.rate_limit_window_seconds,
        max_request_bytes=settings.max_request_bytes,
        trust_proxy_headers=settings.trust_proxy_headers,
    )

    origins = settings.cors_origin_list
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        # Credentialed CORS is invalid with a wildcard origin; mobile apps
        # do not need cookies here, so keep credentials off when wildcarded.
        allow_credentials="*" not in origins,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    _register_exception_handlers(app)

    app.include_router(api_router, prefix=settings.api_v1_prefix)
    app.include_router(health_alias_router)

    @app.get("/", include_in_schema=False)
    def root():
        return {
            "service": settings.app_name,
            "version": settings.app_version,
            "docs": "/docs",
            "health": f"{settings.api_v1_prefix}/health",
        }

    return app


def _register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        # Only the client-safe code/message are exposed; internal provider
        # details stay in server logs (type name only, never secrets).
        logger.warning(
            "AppError %s (%s) on %s %s",
            exc.code,
            type(exc).__name__,
            request.method,
            request.url.path,
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=error_body(exc.code, exc.message),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = [
            {
                "loc": ".".join(str(part) for part in err.get("loc", ())),
                "msg": err.get("msg", "Invalid value"),
                "type": err.get("type", "value_error"),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content=error_body(
                "VALIDATION_ERROR", "Request validation failed.", details=details
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code, message = _HTTP_ERROR_MAP.get(
            exc.status_code,
            ("HTTP_ERROR", "The request could not be completed."),
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=error_body(code, message),
            headers=getattr(exc, "headers", None) or {},
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        code, message = _HTTP_ERROR_MAP[500]
        return JSONResponse(
            status_code=500,
            content=error_body(code, message),
        )


app = create_app()
