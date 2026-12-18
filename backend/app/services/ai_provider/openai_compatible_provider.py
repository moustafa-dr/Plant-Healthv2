"""OpenAI-compatible chat-completions provider.

Works with any endpoint that implements ``POST /chat/completions``
(OpenAI, OpenRouter, Groq, a local Ollama ``/v1`` server, …). Everything is
configured through environment variables; the API key lives only on the
backend. Provider failures are translated into typed, client-safe errors —
response bodies and credentials are never propagated to callers.
"""

import logging
from collections.abc import Sequence

import httpx

from app.core.exceptions import (
    ProviderAuthError,
    ProviderMalformedResponseError,
    ProviderRateLimitedError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.services.ai_provider.base import AIProvider, ChatMessage

logger = logging.getLogger("app.ai_provider")


class OpenAICompatibleProvider(AIProvider):
    provider_name = "openai_compatible"

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        timeout_seconds: float = 30.0,
        max_tokens: int = 800,
        temperature: float = 0.3,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._max_tokens = max_tokens
        self._temperature = temperature
        self._transport = transport
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            headers = {
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            }
            self._client = httpx.AsyncClient(
                base_url=self._base_url,
                timeout=httpx.Timeout(self._timeout_seconds),
                transport=self._transport,
                headers=headers,
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    async def complete(self, messages: Sequence[ChatMessage]) -> str:
        payload = {
            "model": self._model,
            "messages": [
                {"role": message.role, "content": message.content}
                for message in messages
            ],
            "max_tokens": self._max_tokens,
            "temperature": self._temperature,
        }
        try:
            response = await self._get_client().post("/chat/completions", json=payload)
        except httpx.TimeoutException:
            logger.warning("AI provider request timed out (model=%s)", self._model)
            raise ProviderTimeoutError() from None
        except httpx.HTTPError:
            logger.warning("AI provider connection/request failed (model=%s)", self._model)
            raise ProviderUnavailableError() from None

        if response.status_code in (401, 403):
            logger.warning("AI provider rejected credentials (status=%s)", response.status_code)
            raise ProviderAuthError()
        if response.status_code == 429:
            logger.warning("AI provider rate limit hit (status=429)")
            raise ProviderRateLimitedError()
        if response.status_code == 408:
            raise ProviderTimeoutError()
        if response.status_code >= 400:
            logger.warning("AI provider returned error status=%s", response.status_code)
            raise ProviderUnavailableError()

        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            logger.warning("AI provider returned a malformed response")
            raise ProviderMalformedResponseError() from None

        if not isinstance(content, str) or not content.strip():
            raise ProviderMalformedResponseError()
        return content.strip()
