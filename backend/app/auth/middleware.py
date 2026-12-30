"""
Authentication and rate-limiting middleware — FEAT-041.

Middleware:
1. JWT bearer token validation for protected routes
2. In-memory rate limiting (per IP, configurable)

Protected routes require Bearer token in Authorization header.
Public routes (health, /auth/token, /auth/register) are exempted.

SECURITY_ACCESS §3, §5, §7.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
import uuid

import structlog
from fastapi import HTTPException, Request, status
from app.registry.safe_spec import MAX_BYTES
from app.config import get_settings
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Receive, Scope, Send
from fastapi.responses import JSONResponse

logger = structlog.get_logger(__name__)

# Routes that don't require authentication
_PUBLIC_PATHS = frozenset({
    "/health",
    "/health/ready",
    "/api/v1/auth/token",
    "/api/v1/auth/register",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/favicon.ico",
})

# Rate limit: max requests per window per IP
_RATE_LIMIT_REQUESTS = 100
_RATE_LIMIT_WINDOW_SECONDS = 60


class RateLimiter:
    """
    Simple in-memory sliding window rate limiter.

    Not suitable for multi-process deployments — use Redis for production.
    Acceptable for MVP (single-process uvicorn).
    """

    def __init__(
        self,
        max_requests: int = _RATE_LIMIT_REQUESTS,
        window_seconds: int = _RATE_LIMIT_WINDOW_SECONDS,
    ):
        self._max = max_requests
        self._window = window_seconds
        self._buckets: dict[str, deque] = defaultdict(deque)

    def is_allowed(self, client_ip: str) -> tuple[bool, int]:
        """
        Check if the client is within rate limits.

        Returns (allowed, remaining_requests).
        """
        now = time.monotonic()
        window_start = now - self._window
        if client_ip not in self._buckets and len(self._buckets) >= 10000:
            self._buckets = defaultdict(deque, {ip: q for ip, q in self._buckets.items() if q and q[-1] >= window_start})
            if len(self._buckets) >= 10000:
                return False, 0
        bucket = self._buckets[client_ip]

        # Evict expired timestamps
        while bucket and bucket[0] < window_start:
            bucket.popleft()

        if len(bucket) >= self._max:
            return False, 0

        bucket.append(now)
        return True, self._max - len(bucket)


# Module-level rate limiter instance
_rate_limiter = RateLimiter()


def is_public_path(path: str) -> bool:
    """Return True if the path is exempt from authentication."""
    if path in _PUBLIC_PATHS:
        return True
    # Also allow root
    if path == "/":
        return True
    return False


class CorrelationMiddleware:
    """Pass response frames directly, including preflight and early rejections."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = Request(scope)
        correlation = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        request.state.correlation_id = correlation

        async def respond(message):
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["X-Correlation-ID"] = correlation
            await send(message)

        await self.app(scope, receive, respond)


class AuthMiddleware:
    """Enforce rate limits and bearer presence without buffering response streams."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http" or scope["method"] == "OPTIONS":
            return await self.app(scope, receive, send)
        request = Request(scope)
        client_ip = request.client.host if request.client else "unknown"
        path = scope["path"]
        allowed, remaining = _rate_limiter.is_allowed(client_ip)
        if not allowed:
            logger.warning("rate_limit_exceeded", client_ip=client_ip, path=path)
            response = JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"detail": "Rate limit exceeded. Please retry after 60 seconds."},
                headers={"Retry-After": "60", "X-RateLimit-Limit": str(_RATE_LIMIT_REQUESTS),
                         "X-RateLimit-Remaining": "0"},
            )
            return await response(scope, receive, send)

        public = is_public_path(path)
        if not public:
            values = request.headers.getlist("authorization")
            if len(values) != 1 or not values[0].lower().startswith("bearer "):
                response = JSONResponse(status_code=401, content={"detail": "Authentication required"},
                                        headers={"WWW-Authenticate": "Bearer"})
                return await response(scope, receive, send)

        async def respond(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-RateLimit-Remaining"] = str(remaining)
                if not public:
                    headers["Cache-Control"] = "private, no-store"
                elif path.startswith("/api/v1/auth/"):
                    headers["Cache-Control"] = "no-store"
            await send(message)

        if scope["method"] in ("POST", "PUT", "PATCH", "DELETE"):
            # Bound the multipart envelope before Starlette spools the upload,
            # including requests that arrive without a Content-Length.
            remaining_bytes = (MAX_BYTES + 65536 if path.startswith("/api/v1/integrations/import/")
                               else get_settings().request_max_bytes)
            length = request.headers.get("content-length", "")
            if length and (not length.isdigit() or len(length) > 12 or int(length) > remaining_bytes):
                return await JSONResponse({"detail": "Request too large"}, status_code=413)(scope, receive, respond)

            async def limited_receive():
                nonlocal remaining_bytes
                message = await receive()
                remaining_bytes -= len(message.get("body", b""))
                if remaining_bytes < 0:
                    raise HTTPException(413, "Request too large")
                return message

            return await self.app(scope, limited_receive, respond)
        await self.app(scope, receive, respond)
