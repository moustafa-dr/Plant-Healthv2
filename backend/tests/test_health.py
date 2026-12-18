"""Health endpoint tests."""

from app.core.exceptions import ProviderUnavailableError
from app.services.ai_provider.base import AIProvider, ChatMessage
from tests.conftest import HEALTH_URL, make_client


class ExplodingProvider(AIProvider):
    """Provider that always fails — health checks must not depend on it."""

    provider_name = "exploding"

    async def complete(self, messages):  # pragma: no cover - must not be called by health
        raise ProviderUnavailableError()


def test_app_startup_and_docs(client):
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    assert "/api/v1/health" in paths
    assert "/api/v1/health/ready" in paths
    assert "/api/v1/health/live" in paths
    assert "/api/v1/assistant/chat" in paths
    assert "/api/v1/scans/sync" in paths
    assert "/api/v1/scans" in paths


def test_root_health_aliases(client):
    for path in ("/health", "/health/live", "/health/ready"):
        assert client.get(path).status_code == 200
    assert "/health" not in client.get("/openapi.json").json()["paths"]


def test_live_endpoint(client):
    response = client.get(f"{HEALTH_URL}/live")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"]
    assert body["timestamp"]


def test_health_ok_structure(client):
    response = client.get(HEALTH_URL)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "Plant Health Backend"
    assert body["version"] == "1.0.0"
    # ISO-8601 timestamp with timezone
    assert body["timestamp"].endswith(("Z", "+00:00")) or "T" in body["timestamp"]
    assert body["checks"]["api"]["status"] == "ok"
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["ai_provider"]["status"] == "ok"
    assert "mock" in body["checks"]["ai_provider"]["detail"]


def test_ready_ok_when_dependencies_fine(client):
    response = client.get(f"{HEALTH_URL}/ready")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_health_does_not_depend_on_ai_provider():
    with make_client(provider=ExplodingProvider()) as test_client:
        assert test_client.get(f"{HEALTH_URL}/live").status_code == 200
        body = test_client.get(HEALTH_URL).json()
        assert body["status"] == "ok"
        assert test_client.get(f"{HEALTH_URL}/ready").status_code == 200


def test_ready_degraded_when_configured_database_unavailable(tmp_path):
    # A regular file where the database directory should be makes the SQLite
    # path unusable (without creating anything).
    blocker = tmp_path / "not_a_directory"
    blocker.write_text("x", encoding="utf-8")
    with make_client(
        database_url=f"sqlite:///{blocker / 'backend.db'}"
    ) as test_client:
        # Liveness is unaffected...
        assert test_client.get(f"{HEALTH_URL}/live").status_code == 200
        # ...overall health reports degraded but still responds...
        health = test_client.get(HEALTH_URL)
        assert health.status_code == 200
        assert health.json()["status"] == "degraded"
        assert health.json()["checks"]["database"]["status"] == "unavailable"
        # ...and readiness fails with 503.
        ready = test_client.get(f"{HEALTH_URL}/ready")
        assert ready.status_code == 503
        assert ready.json()["status"] == "degraded"
