"""Pure-ASGI protection middleware for the protected endpoints.

Two cheap, dependency-free protections applied to the protected routes
(``POST /api/v1/assistant/chat`` and ``POST /api/v1/scans/sync``):

1. **Request-size limit** — rejects bodies larger than ``max_request_bytes``
   (based on ``Content-Length``) with ``413 REQUEST_TOO_LARGE`` before any
   body parsing happens.
2. **Per-IP fixed-window rate limiting** — more than
   ``rate_limit_requests`` requests within ``rate_limit_window_seconds``
   gets ``429 RATE_LIMITED`` with a ``Retry-After`` header.

The request budget is shared across all protected paths for a given client
IP. Only POST requests are checked; read-only ``GET`` endpoints (health, scan
listing) are not rate-limited here.

Note: the rate-limit counters live in process memory, which is correct for
a single-instance deployment. If the backend is ever scaled horizontally,
replace this class with a shared store (e.g. Redis) — the constructor
signature is the only contract routes depend on indirectly.
"""

from collections.abc import Iterable
import json
import math
import time

from app.core.exceptions import error_body


class RequestProtectionMiddleware:
    def __init__(
        self,
        app,
        *,
        protected_path: str,
        rate_limit_requests: int,
        rate_limit_window_seconds: int,
        max_request_bytes: int,
        trust_proxy_headers: bool = False,
        max_tracked_clients: int = 1_000,
        additional_protected_paths: Iterable[str] = (),
    ) -> None:
        self.app = app
        self.protected_path = protected_path
        self.protected_paths = frozenset(
            path for path in (protected_path, *additional_protected_paths) if path
        )
        self.rate_limit_requests = rate_limit_requests
        self.rate_limit_window_seconds = rate_limit_window_seconds
        self.max_request_bytes = max_request_bytes
        self.trust_proxy_headers = trust_proxy_headers
        self._max_tracked_clients = max(1, max_tracked_clients)
        # client_ip -> (window_start_monotonic, request_count)
        self._clients: dict[str, tuple[float, int]] = {}

    async def __call__(self, scope, receive, send) -> None:
        if (
            scope.get("type") != "http"
            or scope.get("method") != "POST"
            or scope.get("path") not in self.protected_paths
        ):
            await self.app(scope, receive, send)
            return

        # --- request-size limit (header fast-path + actual body bytes) -----
        content_length, invalid_length = self._content_length(scope)
        if invalid_length:
            await self._send_error(
                send,
                status_code=400,
                code="BAD_REQUEST",
                message="Invalid Content-Length header.",
            )
            return
        if content_length is not None and content_length > self.max_request_bytes:
            await self._send_error(
                send,
                status_code=413,
                code="REQUEST_TOO_LARGE",
                message="The request is too large.",
            )
            return

        # --- per-IP fixed-window rate limit --------------------------------
        if self.rate_limit_requests > 0:
            retry_after = self._check_rate_limit(scope)
            if retry_after is not None:
                await self._send_error(
                    send,
                    status_code=429,
                    code="RATE_LIMITED",
                    message="Too many requests. Please slow down and try again shortly.",
                    extra_headers=[(b"retry-after", str(retry_after).encode())],
                )
                return

        # Read and bound actual body bytes so chunked or headerless requests
        # cannot bypass max_request_bytes.
        chunks: list[bytes] = []
        total_bytes = 0
        while True:
            message = await receive()
            if message.get("type") == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if chunk:
                total_bytes += len(chunk)
                if total_bytes > self.max_request_bytes:
                    await self._send_error(
                        send,
                        status_code=413,
                        code="REQUEST_TOO_LARGE",
                        message="The request is too large.",
                    )
                    return
                chunks.append(chunk)
            if not message.get("more_body", False):
                break

        buffered_body = b"".join(chunks)
        body_sent = False

        async def replay_receive():
            nonlocal body_sent
            if not body_sent:
                body_sent = True
                return {"type": "http.request", "body": buffered_body, "more_body": False}
            return await receive()

        await self.app(scope, replay_receive, send)

    # -- internals ----------------------------------------------------------

    @staticmethod
    def _content_length(scope) -> tuple[int | None, bool]:
        for name, value in scope.get("headers", []):
            if name == b"content-length":
                try:
                    parsed = int(value)
                except ValueError:
                    return None, True
                if parsed < 0:
                    return None, True
                return parsed, False
        return None, False

    def _client_ip(self, scope) -> str:
        if self.trust_proxy_headers:
            for name, value in scope.get("headers", []):
                if name == b"x-forwarded-for":
                    parts = [
                        part.strip()
                        for part in value.decode("latin-1", errors="ignore").split(",")
                        if part.strip()
                    ]
                    if parts:
                        # Behind a single trusted reverse proxy (nginx/Caddy),
                        # the proxy appends the real peer IP on the right;
                        # reading the leftmost entry allows header spoofing.
                        return parts[-1]
        client = scope.get("client")
        return client[0] if client else "unknown"

    def _evict_expired(self, now: float) -> None:
        expired = [
            key
            for key, (start, _) in self._clients.items()
            if now - start >= self.rate_limit_window_seconds
        ]
        for key in expired:
            del self._clients[key]

    def _check_rate_limit(self, scope) -> int | None:
        """Return seconds to retry after if limited, else None (and count)."""
        ip = self._client_ip(scope)
        now = time.monotonic()
        window_start, count = self._clients.get(ip, (now, 0))
        if now - window_start >= self.rate_limit_window_seconds:
            window_start, count = now, 0
        if count >= self.rate_limit_requests:
            return max(
                1, math.ceil(self.rate_limit_window_seconds - (now - window_start))
            )
        self._clients[ip] = (window_start, count + 1)
        if len(self._clients) > self._max_tracked_clients:
            self._evict_expired(now)
        return None

    @staticmethod
    async def _send_error(
        send, *, status_code: int, code: str, message: str, extra_headers=None
    ) -> None:
        body = json.dumps(error_body(code, message)).encode("utf-8")
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
        ]
        if extra_headers:
            headers.extend(extra_headers)
        await send(
            {
                "type": "http.response.start",
                "status": status_code,
                "headers": headers,
            }
        )
        await send({"type": "http.response.body", "body": body})
