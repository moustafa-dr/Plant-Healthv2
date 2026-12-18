"""Health monitoring endpoints (``/api/v1/health*``)."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.api.v1.endpoints.dependencies import get_health_service
from app.schemas.health import HealthResponse, LiveResponse
from app.services.health_service import HealthService

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Overall health")
def health(request: Request, service: HealthService = Depends(get_health_service)):
    """Overall status. Returns 200 even when degraded — see ``status``.

    The body reports each check; ``/health/ready`` is the probe that
    returns 503 when a required dependency is unavailable.
    """
    return JSONResponse(
        content=service.get_health().model_dump(mode="json", exclude_none=True)
    )


@router.get("/health/ready", response_model=HealthResponse, summary="Readiness probe")
def ready(request: Request, service: HealthService = Depends(get_health_service)):
    """200 only when required (configured) dependencies are available."""
    health = service.get_health()
    status_code = 200 if service.is_ready(health) else 503
    return JSONResponse(
        status_code=status_code,
        content=health.model_dump(mode="json", exclude_none=True),
    )


@router.get("/health/live", response_model=LiveResponse, summary="Liveness probe")
def live(request: Request):
    """Process liveness only — never depends on external services."""
    settings = request.app.state.settings
    return LiveResponse(
        service=settings.app_name,
        version=settings.app_version,
        timestamp=datetime.now(timezone.utc),
    )


# Convenience root aliases (`/health`, `/health/ready`, `/health/live`) for manual
# and local probes. Hidden from OpenAPI; the canonical routes stay under `/api/v1`.
alias_router = APIRouter(include_in_schema=False)
alias_router.add_api_route("/health", health, methods=["GET"], response_model=HealthResponse)
alias_router.add_api_route("/health/ready", ready, methods=["GET"], response_model=HealthResponse)
alias_router.add_api_route("/health/live", live, methods=["GET"], response_model=LiveResponse)
