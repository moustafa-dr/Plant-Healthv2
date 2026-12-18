"""Provider factory: builds the configured :class:`AIProvider`.

Selection happens once at startup. If ``AI_PROVIDER=openai_compatible`` but
no ``AI_API_KEY`` is configured, the mock provider is used (with a log
warning) so local development works out of the box.
"""

import logging

from app.core.config import Settings
from app.services.ai_provider.base import AIProvider
from app.services.ai_provider.mock_provider import MockProvider
from app.services.ai_provider.openai_compatible_provider import (
    OpenAICompatibleProvider,
)

logger = logging.getLogger("app.ai_provider")


def build_provider(settings: Settings) -> AIProvider:
    name = (settings.ai_provider or "mock").lower()
    if name == "mock":
        return MockProvider()
    if name in {"openai", "openai_compatible", "openai-compatible"}:
        api_key = settings.ai_api_key_value
        if not api_key:
            logger.warning(
                "AI_PROVIDER=openai_compatible but AI_API_KEY is not set; "
                "falling back to the mock provider."
            )
            return MockProvider()
        return OpenAICompatibleProvider(
            api_key=api_key,
            base_url=settings.ai_base_url,
            model=settings.ai_model,
            timeout_seconds=settings.ai_timeout_seconds,
            max_tokens=settings.ai_max_tokens,
            temperature=settings.ai_temperature,
        )
    raise ValueError(
        f"Unsupported AI_PROVIDER {name!r}. Use 'mock' or 'openai_compatible'."
    )
