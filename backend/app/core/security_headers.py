"""Security response headers applied to every API response."""

from __future__ import annotations

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import get_settings

API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        settings = get_settings()
        if not settings.security_headers_enabled:
            return response

        headers = {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
            "Cross-Origin-Opener-Policy": "same-origin",
            "Cross-Origin-Resource-Policy": "same-site",
            "X-Permitted-Cross-Domain-Policies": "none",
        }
        if request.url.path.startswith(settings.api_prefix):
            headers["Content-Security-Policy"] = API_CSP
            # API responses can contain customer data and tokens; never let a
            # browser or intermediary cache them.
            headers["Cache-Control"] = "no-store"
            headers["Pragma"] = "no-cache"

        forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip()
        is_https = request.url.scheme == "https" or (
            settings.trust_proxy_headers and forwarded_proto == "https"
        )
        if settings.is_production and is_https:
            headers["Strict-Transport-Security"] = f"max-age={settings.hsts_seconds}; includeSubDomains; preload"

        for name, value in headers.items():
            response.headers[name] = value
        return response
