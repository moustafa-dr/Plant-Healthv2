"""AI provider unit tests — HTTP layer simulated with httpx MockTransport.

No network access and no real credentials are used.
"""

import asyncio
import json

import httpx
import pytest

from app.core.config import Settings
from app.core.exceptions import (
    ProviderAuthError,
    ProviderMalformedResponseError,
    ProviderRateLimitedError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.services.ai_provider.base import ChatMessage
from app.services.ai_provider.factory import build_provider
from app.services.ai_provider.mock_provider import MockProvider
from app.services.ai_provider.openai_compatible_provider import OpenAICompatibleProvider

MESSAGES = [
    ChatMessage(role="system", content="You are helpful."),
    ChatMessage(role="user", content="How do I treat tomato early blight?"),
]


def make_provider(handler) -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        api_key="test-key-not-real",
        base_url="https://provider.example/v1",
        model="test-model",
        timeout_seconds=5,
        transport=httpx.MockTransport(handler),
    )


def run(provider, messages=MESSAGES):
    return asyncio.run(provider.complete(messages))


def test_successful_completion_parses_content_and_sends_auth_header():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization")
        seen["path"] = request.url.path
        payload = json.loads(request.content)
        seen["model"] = payload["model"]
        seen["messages"] = payload["messages"]
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "  Remove infected leaves.  "}}]},
        )

    reply = run(make_provider(handler))
    assert reply == "Remove infected leaves."
    assert seen["auth"] == "Bearer test-key-not-real"
    assert seen["path"] == "/v1/chat/completions"
    assert seen["model"] == "test-model"
    assert seen["messages"][0]["role"] == "system"


@pytest.mark.parametrize(
    "status,exc_type",
    [
        (401, ProviderAuthError),
        (403, ProviderAuthError),
        (429, ProviderRateLimitedError),
        (500, ProviderUnavailableError),
        (503, ProviderUnavailableError),
        (408, ProviderTimeoutError),
    ],
)
def test_http_status_mapping(status, exc_type):
    provider = make_provider(lambda request: httpx.Response(status, json={}))
    with pytest.raises(exc_type):
        run(provider)


def test_timeout_mapping():
    def handler(request):
        raise httpx.ConnectTimeout("timed out", request=request)

    with pytest.raises(ProviderTimeoutError):
        run(make_provider(handler))


def test_connection_error_mapping():
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(ProviderUnavailableError):
        run(make_provider(handler))


def test_malformed_json_mapping():
    provider = make_provider(lambda request: httpx.Response(200, text="not json"))
    with pytest.raises(ProviderMalformedResponseError):
        run(provider)


def test_missing_choices_mapping():
    provider = make_provider(lambda request: httpx.Response(200, json={"id": "x"}))
    with pytest.raises(ProviderMalformedResponseError):
        run(provider)


def test_empty_content_mapping():
    provider = make_provider(
        lambda request: httpx.Response(
            200, json={"choices": [{"message": {"content": "   "}}]}
        )
    )
    with pytest.raises(ProviderMalformedResponseError):
        run(provider)


# --- Factory ------------------------------------------------------------------


def test_factory_mock_default():
    provider = build_provider(Settings(ai_provider="mock"))
    assert isinstance(provider, MockProvider)


def test_factory_openai_without_key_falls_back_to_mock():
    provider = build_provider(Settings(ai_provider="openai_compatible", ai_api_key=None))
    assert isinstance(provider, MockProvider)


def test_factory_openai_with_key_builds_http_provider():
    provider = build_provider(
        Settings(ai_provider="openai_compatible", ai_api_key="sk-test", ai_model="m1")
    )
    assert isinstance(provider, OpenAICompatibleProvider)
    assert provider.provider_name == "openai_compatible"


def test_factory_unknown_provider_rejected():
    with pytest.raises(ValueError):
        build_provider(Settings(ai_provider="carrier-pigeon"))


def test_mock_provider_direct_context_reply():
    messages = [
        ChatMessage(
            role="system",
            content="LANGUAGE_CODE=en\nDISEASE=Early Blight\nCROP=Tomato\nCONFIDENCE=0.94\n",
        ),
        ChatMessage(role="user", content="How can I treat it?"),
    ]
    reply = asyncio.run(MockProvider().complete(messages))
    assert "Tomato" in reply and "Early Blight" in reply and "94%" in reply
