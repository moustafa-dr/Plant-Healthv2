"""Response schemas shared across endpoints (success/error envelopes)."""

from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T")


class ApiResponse(BaseModel, Generic[T]):
    """Success envelope: ``{"success": true, "data": {...}}``."""

    model_config = ConfigDict(extra="forbid")

    success: bool = True
    data: T


class ErrorDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    details: object | None = None


class ErrorResponse(BaseModel):
    """Error envelope: ``{"success": false, "error": {...}}``."""

    model_config = ConfigDict(extra="forbid")

    success: bool = False
    error: ErrorDetail
