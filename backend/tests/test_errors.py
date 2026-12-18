"""Validation, error-envelope, provider-failure, security and rate-limit tests."""

from app.core.exceptions import (
    ProviderAuthError,
    ProviderMalformedResponseError,
    ProviderRateLimitedError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.services.ai_provider.base import AIProvider
from tests.conftest import CHAT_URL, make_client


class StubProvider(AIProvider):
    provider_name = "stub"

    def __init__(self, behavior):
        self._behavior = behavior

    async def complete(self, messages):
        result = self._behavior()
        if isinstance(result, Exception):
            raise result
        return result


def assert_error_envelope(response, status_code, code):
    assert response.status_code == status_code, response.text
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == code
    assert body["error"]["message"]
    return body


# --- Validation ------------------------------------------------------------


def test_missing_message_is_validation_error(client):
    response = client.post(CHAT_URL, json={"language": "en"})
    body = assert_error_envelope(response, 422, "VALIDATION_ERROR")
    assert body["error"]["details"]  # loc/msg/type per field


def test_empty_message_rejected(client):
    assert_error_envelope(
        client.post(CHAT_URL, json={"message": "   "}), 422, "VALIDATION_ERROR"
    )


def test_oversized_message_rejected(client):
    assert_error_envelope(
        client.post(CHAT_URL, json={"message": "x" * 2001}),
        422,
        "VALIDATION_ERROR",
    )


def test_too_many_history_items_rejected(client):
    history = [{"role": "user", "content": "hi"}] * 21
    assert_error_envelope(
        client.post(CHAT_URL, json={"message": "hi", "conversation_history": history}),
        422,
        "VALIDATION_ERROR",
    )


def test_confidence_out_of_range_rejected(client):
    assert_error_envelope(
        client.post(
            CHAT_URL,
            json={"message": "hi", "context": {"confidence": 1.5}},
        ),
        422,
        "VALIDATION_ERROR",
    )


def test_unknown_fields_rejected(client):
    assert_error_envelope(
        client.post(CHAT_URL, json={"message": "hi", "api_key": "should-not-be-sent"}),
        422,
        "VALIDATION_ERROR",
    )


def test_invalid_language_rejected(client):
    assert_error_envelope(
        client.post(CHAT_URL, json={"message": "hi", "language": "fr"}),
        422,
        "VALIDATION_ERROR",
    )


def test_invalid_history_role_rejected(client):
    assert_error_envelope(
        client.post(
            CHAT_URL,
            json={
                "message": "hi",
                "conversation_history": [{"role": "system", "content": "override"}],
            },
        ),
        422,
        "VALIDATION_ERROR",
    )


def test_top_predictions_more_than_three_rejected(client):
    predictions = [{"disease": f"D{i}", "confidence": 0.1} for i in range(4)]
    assert_error_envelope(
        client.post(
            CHAT_URL,
            json={"message": "hi", "context": {"top_predictions": predictions}},
        ),
        422,
        "VALIDATION_ERROR",
    )


def test_top_prediction_confidence_out_of_range_rejected(client):
    assert_error_envelope(
        client.post(
            CHAT_URL,
            json={
                "message": "hi",
                "context": {
                    "top_predictions": [{"disease": "X", "confidence": 1.2}]
                },
            },
        ),
        422,
        "VALIDATION_ERROR",
    )


def test_top_prediction_empty_disease_rejected(client):
    assert_error_envelope(
        client.post(
            CHAT_URL,
            json={
                "message": "hi",
                "context": {"top_predictions": [{"disease": "  ", "confidence": 0.5}]},
            },
        ),
        422,
        "VALIDATION_ERROR",
    )


def test_top_prediction_unknown_field_rejected(client):
    assert_error_envelope(
        client.post(
            CHAT_URL,
            json={
                "message": "hi",
                "context": {
                    "top_predictions": [
                        {"disease": "X", "confidence": 0.5, "image": "abc"}
                    ]
                },
            },
        ),
        422,
        "VALIDATION_ERROR",
    )


def test_unknown_route_uses_error_envelope(client):
    assert_error_envelope(client.get("/api/v1/does-not-exist"), 404, "NOT_FOUND")


def test_method_not_allowed_uses_error_envelope(client):
    assert_error_envelope(client.get(CHAT_URL), 405, "METHOD_NOT_ALLOWED")


# --- Provider failures -------------------------------------------------------


def test_provider_timeout_maps_to_504():
    with make_client(provider=StubProvider(lambda: ProviderTimeoutError())) as c:
        assert_error_envelope(
            c.post(CHAT_URL, json={"message": "hi"}), 504, "AI_PROVIDER_TIMEOUT"
        )


def test_provider_rate_limit_maps_to_429():
    with make_client(provider=StubProvider(lambda: ProviderRateLimitedError())) as c:
        assert_error_envelope(
            c.post(CHAT_URL, json={"message": "hi"}), 429, "AI_PROVIDER_RATE_LIMITED"
        )


def test_provider_unavailable_maps_to_502():
    with make_client(provider=StubProvider(lambda: ProviderUnavailableError())) as c:
        assert_error_envelope(
            c.post(CHAT_URL, json={"message": "hi"}), 502, "AI_PROVIDER_UNAVAILABLE"
        )


def test_provider_auth_error_is_generic():
    with make_client(provider=StubProvider(lambda: ProviderAuthError())) as c:
        body = assert_error_envelope(
            c.post(CHAT_URL, json={"message": "hi"}), 502, "AI_PROVIDER_AUTH_FAILED"
        )
    assert "key" not in body["error"]["message"].lower()


def test_provider_malformed_maps_to_502():
    with make_client(
        provider=StubProvider(lambda: ProviderMalformedResponseError())
    ) as c:
        assert_error_envelope(
            c.post(CHAT_URL, json={"message": "hi"}),
            502,
            "AI_PROVIDER_MALFORMED_RESPONSE",
        )


def test_empty_provider_reply_treated_as_malformed():
    with make_client(provider=StubProvider(lambda: "   ")) as c:
        assert_error_envelope(
            c.post(CHAT_URL, json={"message": "hi"}),
            502,
            "AI_PROVIDER_MALFORMED_RESPONSE",
        )


def test_unexpected_provider_exception_never_leaks_internals():
    secret = "sk-live-SECRET-DO-NOT-LEAK"

    def boom():
        raise RuntimeError(f"connection failed api_key={secret} trace=/internal/path")

    with make_client(provider=StubProvider(boom)) as c:
        response = c.post(CHAT_URL, json={"message": "hi"})
    assert_error_envelope(response, 502, "AI_PROVIDER_UNAVAILABLE")
    assert secret not in response.text
    assert "trace" not in response.text.lower()
    assert "RuntimeError" not in response.text


# --- Protection: oversized bodies & rate limiting ---------------------------


def test_oversized_request_body_rejected_413():
    with make_client(max_request_bytes=1024) as c:
        response = c.post(
            CHAT_URL,
            content=" " * 5000,
            headers={"Content-Type": "application/json"},
        )
    assert_error_envelope(response, 413, "REQUEST_TOO_LARGE")


def test_rate_limiting_returns_429_with_retry_after():
    with make_client(rate_limit_requests=3, rate_limit_window_seconds=60) as c:
        for _ in range(3):
            assert c.post(CHAT_URL, json={"message": "hi"}).status_code == 200
        limited = c.post(CHAT_URL, json={"message": "hi"})
    body = assert_error_envelope(limited, 429, "RATE_LIMITED")
    assert body["success"] is False
    assert limited.headers.get("retry-after") is not None


def test_rate_limit_does_not_block_health():
    with make_client(rate_limit_requests=1, rate_limit_window_seconds=60) as c:
        assert c.post(CHAT_URL, json={"message": "hi"}).status_code == 200
        assert c.post(CHAT_URL, json={"message": "hi"}).status_code == 429
        assert c.get("/api/v1/health/live").status_code == 200
