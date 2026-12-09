"""In-process rate limiting for API endpoints.

A sliding-window counter is kept per client IP and bucket. This is deliberate
defence-in-depth for a single-node deployment; a multi-node deployment should
back the same interface with Redis so limits are shared.
"""

from __future__ import annotations

import math
import threading
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.audit import client_ip
from app.core.config import get_settings
from app.core.security import decode_access_token

AUTH_PATHS = {
    "/auth/login",
    "/auth/register",
    "/auth/accept-invite",
    "/auth/refresh",
    "/auth/change-password",
    "/auth/forgot-password",
    "/auth/reset-password",
}


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._last_cleanup = 0.0

    def check(self, key: str, limit: int, window_seconds: int) -> tuple[bool, float, int]:
        now = time.monotonic()
        with self._lock:
            if now - self._last_cleanup > 300:
                self._cleanup(now, window_seconds)
            bucket = self._hits[key]
            while bucket and now - bucket[0] >= window_seconds:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(0.0, window_seconds - (now - bucket[0]))
                return False, retry_after, len(bucket)
            bucket.append(now)
            return True, 0.0, len(bucket)

    def _cleanup(self, now: float, window_seconds: int) -> None:
        self._last_cleanup = now
        stale = [key for key, bucket in self._hits.items() if not bucket or now - bucket[-1] >= window_seconds]
        for key in stale:
            self._hits.pop(key, None)


limiter = SlidingWindowLimiter()


def request_identity(request: Request) -> str:
    """Limit authenticated traffic per account, not per shared office IP.

    Decoding only reads the signed ``sub`` claim; full revocation and account
    state are still enforced by the auth dependency on the route itself.
    """

    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        try:
            payload = decode_access_token(authorization[7:].strip())
            subject = payload.get("sub")
            if subject:
                return f"user:{subject}"
        except Exception:  # noqa: BLE001 - invalid tokens fall back to IP
            pass
    return f"ip:{client_ip(request) or 'unknown'}"


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        settings = get_settings()
        path = request.url.path
        if request.method == "OPTIONS" or not path.startswith(settings.api_prefix):
            return await call_next(request)

        suffix = path[len(settings.api_prefix):] or "/"
        if suffix in {"/health", "/"} or suffix.startswith("/health/"):
            return await call_next(request)

        is_auth = suffix in AUTH_PATHS
        limit = settings.auth_rate_limit_per_minute if is_auth else settings.rate_limit_per_minute
        window = settings.rate_limit_window_seconds
        identity = request_identity(request)
        bucket = "auth" if is_auth else "api"
        allowed, retry_after, used = limiter.check(f"{bucket}:{identity}", limit, window)

        headers = {
            "X-RateLimit-Limit": str(limit),
            "X-RateLimit-Remaining": str(max(0, limit - used)),
            "X-RateLimit-Window": str(window),
        }
        if not allowed:
            headers["Retry-After"] = str(max(1, math.ceil(retry_after)))
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Please slow down and try again shortly."},
                headers=headers,
            )

        response = await call_next(request)
        for name, value in headers.items():
            response.headers[name] = value
        return response
