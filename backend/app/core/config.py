"""Application configuration.

All settings are read from environment variables (optionally via a local
``.env`` file). Secrets (``AI_API_KEY``) must only ever be set here on the
backend — never in the Flutter app.
"""

from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.database import DEFAULT_DATABASE_URL, normalize_database_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Application ---
    app_name: str = "Plant Health Backend"
    app_version: str = "1.0.0"
    environment: str = "development"
    debug: bool = False
    host: str = "0.0.0.0"
    port: int = 8000
    api_v1_prefix: str = "/api/v1"
    # Comma-separated list of allowed CORS origins. "*" is convenient for
    # local development; restrict it in production.
    cors_origins: str = "*"
    log_level: str = "INFO"

    # --- SQLite scan-history store ---
    # Persists synced scan metadata (never images). Only SQLite URLs are
    # supported; the default keeps a local file under ``backend/data/``.
    # Docker/production example: sqlite:////data/plant_health.db
    database_url: str = DEFAULT_DATABASE_URL

    # --- AI provider ---
    # "mock" (default, offline, for dev/tests) or "openai_compatible"
    # (any OpenAI-compatible chat-completions endpoint).
    ai_provider: str = "mock"
    ai_api_key: SecretStr | None = None
    ai_base_url: str = "https://api.openai.com/v1"
    ai_model: str = "gpt-4o-mini"
    ai_timeout_seconds: float = 30.0
    ai_max_tokens: int = 800
    ai_temperature: float = 0.3

    # --- Protection ---
    rate_limit_requests: int = Field(default=30, ge=0)  # per IP, per window, assistant + scan-sync endpoints
    rate_limit_window_seconds: int = Field(default=60, ge=1)
    max_request_bytes: int = Field(default=262_144, ge=1)  # 256 KiB hard cap on protected requests
    trust_proxy_headers: bool = False  # set True only behind a trusted reverse proxy

    @field_validator("api_v1_prefix", mode="before")
    @classmethod
    def _normalize_prefix(cls, value: object) -> object:
        if isinstance(value, str):
            return "/" + value.strip().strip("/") if value.strip() else "/api/v1"
        return value

    @field_validator("ai_provider", mode="before")
    @classmethod
    def _normalize_provider(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower() or "mock"
        return value

    @field_validator("ai_api_key", mode="before")
    @classmethod
    def _empty_key_is_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: object) -> object:
        return normalize_database_url(value)

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        return origins or ["*"]

    @property
    def ai_api_key_value(self) -> str | None:
        if self.ai_api_key is None:
            return None
        value = self.ai_api_key.get_secret_value()
        return value or None


@lru_cache
def get_settings() -> Settings:
    return Settings()
