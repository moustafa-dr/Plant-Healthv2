"""Shared test fixtures.

Tests always inject settings/provider explicitly, so they never require
real credentials, a ``.env`` file, or internet access.
"""

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.ai_provider.base import AIProvider
from app.services.ai_provider.mock_provider import MockProvider


def make_settings(**overrides) -> Settings:
    defaults = {
        "ai_provider": "mock",
        "ai_api_key": None,
        # In-memory SQLite keeps tests isolated and creates no files.
        "database_url": "sqlite:///:memory:",
        "rate_limit_requests": 30,
        "rate_limit_window_seconds": 60,
        "max_request_bytes": 262_144,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def make_client(provider: AIProvider | None = None, **setting_overrides) -> TestClient:
    app = create_app(
        settings=make_settings(**setting_overrides),
        provider=provider or MockProvider(),
    )
    return TestClient(app)


@pytest.fixture
def client():
    with make_client() as test_client:
        yield test_client


CHAT_URL = "/api/v1/assistant/chat"
HEALTH_URL = "/api/v1/health"
SCANS_URL = "/api/v1/scans"
SCANS_SYNC_URL = "/api/v1/scans/sync"
