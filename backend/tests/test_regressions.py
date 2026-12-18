"""Regression tests for language detection, proxy rate-limiting, body cap, and HTTP pooling."""

import asyncio

import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.ai_provider.base import ChatMessage
from app.services.ai_provider.openai_compatible_provider import OpenAICompatibleProvider
from app.utils.language import detect_language


def test_urdu_auto_detection_distinguished_from_arabic():
    assert detect_language("ٹماٹر کے پتوں کو صحت مند کیسے رکھوں؟") == "ur"
    assert detect_language("ما هو علاج مرض اللفحة المبكرة في الطماطم؟") == "ar"
    assert detect_language("টমেটোর পাতা কীভাবে সুস্থ রাখব?") == "bn"
    assert detect_language("How do I treat early blight?") == "en"


def test_x_forwarded_for_uses_rightmost_proxy_ip_for_rate_limit():
    settings = Settings(
        database_url="sqlite:///:memory:",
        ai_provider="mock",
        rate_limit_requests=2,
        rate_limit_window_seconds=60,
        trust_proxy_headers=True,
    )
    app = create_app(settings=settings)
    with TestClient(app) as client:
        # Attacker rotates the leftmost spoofed IP, but the proxy-appended rightmost IP is constant.
        r1 = client.post(
            "/api/v1/assistant/chat",
            json={"message": "hello 1"},
            headers={"X-Forwarded-For": "1.1.1.1, 203.0.113.9"},
        )
        r2 = client.post(
            "/api/v1/assistant/chat",
            json={"message": "hello 2"},
            headers={"X-Forwarded-For": "2.2.2.2, 203.0.113.9"},
        )
        r3 = client.post(
            "/api/v1/assistant/chat",
            json={"message": "hello 3"},
            headers={"X-Forwarded-For": "3.3.3.3, 203.0.113.9"},
        )
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r3.status_code == 429
        assert r3.json()["error"]["code"] == "RATE_LIMITED"


def test_openai_compatible_provider_reuses_pooled_client_and_closes():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": f"reply-{calls}"}}]},
        )

    async def _run():
        provider = OpenAICompatibleProvider(
            api_key="test-key",
            base_url="https://api.example.com/v1",
            model="test-model",
            transport=httpx.MockTransport(handler),
        )
        r1 = await provider.complete([ChatMessage(role="user", content="hi 1")])
        first_client = provider._client
        r2 = await provider.complete([ChatMessage(role="user", content="hi 2")])
        assert r1 == "reply-1"
        assert r2 == "reply-2"
        assert first_client is not None
        assert provider._client is first_client
        await provider.aclose()
        assert provider._client is None
        assert first_client.is_closed

    asyncio.run(_run())


def test_oversized_streaming_body_without_content_length_returns_413():
    settings = Settings(
        database_url="sqlite:///:memory:",
        ai_provider="mock",
        max_request_bytes=128,
    )
    app = create_app(settings=settings)
    with TestClient(app) as client:
        def body_chunks():
            yield b'{"message": "'
            yield b"a" * 200
            yield b'"}'

        response = client.post(
            "/api/v1/assistant/chat",
            content=body_chunks(),
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "REQUEST_TOO_LARGE"
