"""Health-check response schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

CheckStatus = Literal["ok", "unavailable", "not_configured", "skipped"]


class HealthCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: CheckStatus
    detail: str | None = None


class HealthResponse(BaseModel):
    """Returned by ``GET /health`` and ``GET /health/ready``."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok", "degraded"]
    service: str
    version: str
    timestamp: datetime
    checks: dict[str, HealthCheck]


class LiveResponse(BaseModel):
    """Returned by ``GET /health/live`` (process liveness only)."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = "ok"
    service: str
    version: str
    timestamp: datetime
