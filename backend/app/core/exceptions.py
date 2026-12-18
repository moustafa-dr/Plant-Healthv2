"""Centralized exception types.

Every error that reaches a client uses the envelope::

    {"success": false, "error": {"code": "...", "message": "..."}}

Messages defined here are client-safe: they never contain provider details,
secrets, stack traces, or internal server information.
"""

from __future__ import annotations


class AppError(Exception):
    """Base class for all expected, client-safe application errors."""

    code: str = "INTERNAL_ERROR"
    status_code: int = 500
    message: str = "An unexpected error occurred. Please try again later."

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        status_code: int | None = None,
    ) -> None:
        if message is not None:
            self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        super().__init__(self.message)


def error_body(code: str, message: str, details: object = None) -> dict:
    error: dict[str, object] = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return {"success": False, "error": error}


# ---------------------------------------------------------------------------
# AI provider errors (mapped from external provider failures; the original
# provider error text is logged server-side only, never sent to clients).
# ---------------------------------------------------------------------------


class ProviderError(AppError):
    code = "AI_PROVIDER_UNAVAILABLE"
    status_code = 502
    message = "The assistant is temporarily unavailable. Please try again later."


class ProviderUnavailableError(ProviderError):
    code = "AI_PROVIDER_UNAVAILABLE"
    status_code = 502


class ProviderTimeoutError(ProviderError):
    code = "AI_PROVIDER_TIMEOUT"
    status_code = 504
    message = "The assistant took too long to respond. Please try again."


class ProviderRateLimitedError(ProviderError):
    code = "AI_PROVIDER_RATE_LIMITED"
    status_code = 429
    message = "The assistant is busy right now. Please try again in a moment."


class ProviderAuthError(ProviderError):
    code = "AI_PROVIDER_AUTH_FAILED"
    status_code = 502
    # Deliberately generic: never reveal credential problems to clients.
    message = "The assistant is temporarily unavailable. Please try again later."


class ProviderMalformedResponseError(ProviderError):
    code = "AI_PROVIDER_MALFORMED_RESPONSE"
    status_code = 502
    message = "The assistant returned an unexpected response. Please try again."


# ---------------------------------------------------------------------------
# Persistence errors
# ---------------------------------------------------------------------------


class DatabaseUnavailableError(AppError):
    code = "DATABASE_UNAVAILABLE"
    status_code = 503
    message = "Scan history storage is temporarily unavailable. Please try again later."
