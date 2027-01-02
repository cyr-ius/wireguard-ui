"""HTTP middlewares: body size limit, rate limiting, CSRF protection and security headers."""

import secrets

from fastapi import HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .auth import ACCESS_COOKIE, CSRF_COOKIE, CSRF_HEADER
from .config import app_settings
from .database import AsyncSessionLocal
from .proxy import client_ip
from .services import rate_limit

# Endpoints that accept credentials and therefore warrant the stricter bucket.
AUTH_PATHS = frozenset({"/api/auth/login", "/api/auth/token"})


# The API only receives small JSON documents and forms, never a file.
MAX_BODY_BYTES = 1024 * 1024


class BodySizeLimitMiddleware:
    """Refuse (413) a request body larger than MAX_BODY_BYTES, before it is stored.

    The bytes are counted as they arrive, so a missing or false Content-Length
    does not get around the limit. Added first in main.py: it must run right
    around the application, whose handlers turn the exception into a response.
    """

    def __init__(self, app: ASGIApp) -> None:
        """Wrap ``app``."""
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Count the body of an HTTP request while the application reads it."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > MAX_BODY_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="Request body too large"
                )
            return message

        await self.app(scope, limited_receive, send)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Per-IP request throttle for the API surface, in two tiers.

    Every ``/api`` request (except the health check) is counted against a
    fixed-window counter, shared by every worker through the database and keyed
    on the trusted-proxy aware client IP, so a
    client behind a declared reverse proxy is throttled on its real address and
    cannot escape it by forging ``X-Forwarded-For``. Authentication endpoints
    use a separate, stricter bucket to slow credential brute-force without
    starving the rest of the API. Disabled entirely when RATE_LIMIT_ENABLED is
    false.
    """

    async def dispatch(self, request: Request, call_next):
        """Count the request and answer 429 once its client is over the limit."""
        path = request.url.path
        if app_settings.rate_limit_enabled and path.startswith("/api") and path != "/api/health":
            if path in AUTH_PATHS:
                scope, limit = "auth", app_settings.rate_limit_auth_max
            else:
                scope, limit = "global", app_settings.rate_limit_max
            async with AsyncSessionLocal() as db:
                retry_after = await rate_limit.hit(
                    db,
                    f"{scope}:{rate_limit.client_key(client_ip(request))}",
                    limit,
                    app_settings.rate_limit_window,
                )
            if retry_after is not None:
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={"detail": "Too many attempts. Please try again later."},
                    headers={"Retry-After": str(retry_after)},
                )
        return await call_next(request)


class CsrfMiddleware(BaseHTTPMiddleware):
    """Double-submit-cookie CSRF protection for cookie-authenticated requests.

    For unsafe methods on /api routes, when the session is carried by the
    HttpOnly cookie, require the ``X-CSRF-Token`` header to match the readable
    ``csrf_token`` cookie. Requests authenticated purely via the Bearer header
    (no session cookie) are not vulnerable to CSRF and are left untouched.
    """

    SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})

    async def dispatch(self, request: Request, call_next):
        """Reject an unsafe cookie-authenticated request without a matching CSRF token."""
        if (
            request.method not in self.SAFE_METHODS
            and request.url.path.startswith("/api")
            and request.cookies.get(ACCESS_COOKIE)
        ):
            header_token = request.headers.get(CSRF_HEADER, "")
            cookie_token = request.cookies.get(CSRF_COOKIE, "")
            if (
                not header_token
                or not cookie_token
                or not secrets.compare_digest(header_token, cookie_token)
            ):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "CSRF token missing or invalid"},
                )
        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add security headers to every HTTP response."""

    # One directive per list entry, auditable. Swagger UI assets are self-hosted
    # (see main.py), so no third-party CDN is allowed in script-src/style-src.
    # "{nonce}" is replaced by a fresh value on every response.
    _CSP_DIRECTIVES: list[str] = [
        "default-src 'self'",
        # No inline script: Angular builds without critical CSS inlining (its
        # loader is an inline script) and Swagger UI starts from a static file.
        "script-src 'self'",
        # No 'unsafe-inline': the <style> elements Angular adds (component styles,
        # inlined fonts) carry the nonce served in index.html (ngCspNonce).
        "style-src 'self' 'nonce-{nonce}'",
        "img-src 'self' data:",  # QR codes base64
        "font-src 'self' data:",  # Bootstrap Icons embedded font
        "connect-src 'self'",  # API calls + Azure endpoints
        "worker-src 'self'",  # Angular Service Worker (PWA)
        "frame-ancestors 'none'",  # replaces X-Frame-Options
        # Not covered by default-src (base-uri, form-action), or no use at all.
        "base-uri 'self'",
        "form-action 'self'",
        "object-src 'none'",
    ]
    _CSP: str = "; ".join(_CSP_DIRECTIVES) + ";"

    async def dispatch(self, request: Request, call_next):
        """Add the security headers to the response."""
        # Read by the SPA route to put the same nonce in index.html.
        nonce = secrets.token_urlsafe(18)
        request.state.csp_nonce = nonce
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=(), payment=()"
        )
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        response.headers["Content-Security-Policy"] = self._CSP.replace("{nonce}", nonce)
        return response
