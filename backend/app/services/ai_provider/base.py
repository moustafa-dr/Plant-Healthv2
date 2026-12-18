"""Provider-independent AI provider interface.

Routes and services depend only on this abstraction, so the concrete
provider (mock, OpenAI-compatible, or any future one) can be swapped via
configuration without touching API code.
"""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class ChatMessage:
    role: str  # "system" | "user" | "assistant"
    content: str


class AIProvider(ABC):
    """Interface every AI provider must implement."""

    provider_name: str = "base"

    @abstractmethod
    async def complete(self, messages: Sequence[ChatMessage]) -> str:
        """Return the assistant's reply text for the given messages.

        Implementations must raise the typed ``Provider*Error`` exceptions
        from :mod:`app.core.exceptions` on failure; raw provider errors
        (including any credentials or response bodies) must never escape.
        """
        raise NotImplementedError

    async def aclose(self) -> None:
        """Release provider resources on shutdown (no-op by default)."""
        return None
