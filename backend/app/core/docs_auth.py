"""Authentication for the OpenAPI documentation endpoints.

FastAPI serves Swagger UI, ReDoc, and the OpenAPI JSON whenever docs are
enabled. They describe the whole API surface, so they must never be public.

The docs are protected by a branded sign-in page backed by a signed, HttpOnly
session cookie. Login attempts are rate limited, forms carry a signed CSRF
token, and the session is invalidated automatically when the configured
credentials change. There is deliberately no HTTP Basic auth fallback.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import jwt
from fastapi import Form, Query, Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from app.core.audit import client_ip
from app.core.config import get_settings
from app.core.rate_limit import limiter
from app.core.security import ALGORITHM

DEFAULT_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")

DOCS_SESSION_COOKIE = "clarity_docs_session"
DOCS_CSRF_COOKIE = "clarity_docs_csrf"
DOCS_SESSION_SCOPE = "docs-session"
DOCS_CSRF_SCOPE = "docs-csrf"
DOCS_CSRF_MINUTES = 10
MAX_CREDENTIAL_LENGTH = 200

LOGIN_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; "
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
)

# Swagger UI and ReDoc load their bundles from CDNs and bootstrap with inline
# scripts, so the docs CSP must allow exactly those sources.
DOCS_CSP = (
    "default-src 'none'; "
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://cdn.redoc.ly; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://cdn.redoc.ly; "
    "img-src 'self' data: https://fastapi.tiangolo.com https://cdn.jsdelivr.net https://cdn.redoc.ly; "
    "font-src 'self' data: https://cdn.jsdelivr.net https://cdn.redoc.ly; "
    "connect-src 'self'; worker-src 'self' blob:; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)


def credentials_match(
    username: str,
    password: str,
    expected_username: str,
    expected_password: str,
) -> bool:
    """Constant-time comparison of supplied and configured credentials."""
    user_ok = secrets.compare_digest(username.encode("utf-8"), expected_username.encode("utf-8"))
    pass_ok = secrets.compare_digest(password.encode("utf-8"), expected_password.encode("utf-8"))
    return user_ok and pass_ok


def _credential_fingerprint(username: str, password: str, secret_key: str) -> str:
    """Bind a docs session to the configured credentials.

    Changing DOCS_USERNAME or DOCS_PASSWORD produces a new fingerprint, so every
    existing docs cookie stops validating without needing a session store.
    """
    message = f"{username}\x00{password}".encode("utf-8")
    return hmac.new(secret_key.encode("utf-8"), message, hashlib.sha256).hexdigest()


def create_docs_session_token(
    username: str,
    password: str,
    secret_key: str,
    minutes: int,
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "scope": DOCS_SESSION_SCOPE,
        "sub": username,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
        "fp": _credential_fingerprint(username, password, secret_key),
    }
    return jwt.encode(payload, secret_key, algorithm=ALGORITHM)


def verify_docs_session_token(
    token: str | None,
    username: str,
    password: str,
    secret_key: str,
) -> bool:
    if not token:
        return False
    try:
        payload = jwt.decode(token, secret_key, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return False
    if payload.get("scope") != DOCS_SESSION_SCOPE:
        return False
    subject = payload.get("sub")
    fingerprint = payload.get("fp")
    if not isinstance(subject, str) or not isinstance(fingerprint, str):
        return False
    expected_subject = username.encode("utf-8")
    expected_fingerprint = _credential_fingerprint(username, password, secret_key)
    return secrets.compare_digest(subject.encode("utf-8"), expected_subject) and secrets.compare_digest(
        fingerprint, expected_fingerprint
    )


def create_csrf_token(secret_key: str, minutes: int = DOCS_CSRF_MINUTES) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "scope": DOCS_CSRF_SCOPE,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
        "nonce": secrets.token_urlsafe(24),
    }
    return jwt.encode(payload, secret_key, algorithm=ALGORITHM)


def verify_csrf_token(token: str | None, secret_key: str) -> bool:
    if not token:
        return False
    try:
        payload = jwt.decode(token, secret_key, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return False
    return payload.get("scope") == DOCS_CSRF_SCOPE


def _request_is_https(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return forwarded_proto == "https"


def _cookie_is_secure(request: Request) -> bool:
    return bool(get_settings().cookie_secure or _request_is_https(request))


def _apply_docs_headers(response: Response, csp: str = DOCS_CSP) -> Response:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
    response.headers["Content-Security-Policy"] = csp
    return response


def _set_session_cookie(response: Response, request: Request, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        DOCS_SESSION_COOKIE,
        token,
        max_age=max(1, settings.docs_session_minutes) * 60,
        httponly=True,
        secure=_cookie_is_secure(request),
        samesite="strict",
        path="/",
    )


def _clear_session_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        DOCS_SESSION_COOKIE,
        path="/",
        secure=_cookie_is_secure(request),
        httponly=True,
        samesite="strict",
    )


def _set_csrf_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(
        DOCS_CSRF_COOKIE,
        token,
        max_age=DOCS_CSRF_MINUTES * 60,
        httponly=True,
        secure=_cookie_is_secure(request),
        samesite="strict",
        path=get_settings().docs_login_path,
    )


def _clear_csrf_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        DOCS_CSRF_COOKIE,
        path=get_settings().docs_login_path,
        secure=_cookie_is_secure(request),
        httponly=True,
        samesite="strict",
    )


def _session_is_valid(request: Request) -> bool:
    settings = get_settings()
    return verify_docs_session_token(
        request.cookies.get(DOCS_SESSION_COOKIE),
        settings.docs_username,
        settings.docs_password,
        settings.secret_key,
    )


def _safe_next_path(candidate: str | None) -> str:
    """Allow only the registered documentation paths as post-login targets."""
    settings = get_settings()
    cleaned = (candidate or "").strip()
    for path in (settings.docs_path, settings.redoc_path, settings.openapi_path):
        if cleaned == path or cleaned.startswith(f"{path}/"):
            return cleaned
    return settings.docs_path


def render_docs_login(
    *,
    login_path: str,
    csrf_token: str,
    next_path: str,
    error: str = "",
    username: str = "",
) -> str:
    error_markup = (
        f'<div class="alert" role="alert">{html.escape(error)}</div>' if error else ""
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex, nofollow, noarchive">
  <meta name="color-scheme" content="light dark">
  <title>Documentation sign in · Clarity</title>
  <style>
    :root {{
      color-scheme: light;
      --bg: #f4faf7;
      --panel: #ffffff;
      --panel-soft: #f0f8f4;
      --text: #10221e;
      --muted: #5d736d;
      --border: #d7e7df;
      --brand: #047857;
      --brand-strong: #065f46;
      --brand-soft: #d1fae5;
      --danger-bg: #fff1f2;
      --danger-border: #fecdd3;
      --danger-text: #9f1239;
      --ring: rgba(5, 150, 105, .24);
      --shadow: 0 28px 70px -30px rgba(6, 95, 70, .45);
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        color-scheme: dark;
        --bg: #07120f;
        --panel: #0d1f1a;
        --panel-soft: #103a2e;
        --text: #ecfdf5;
        --muted: #9fb8b0;
        --border: #16513f;
        --brand: #34d399;
        --brand-strong: #6ee7b7;
        --brand-soft: #103a2e;
        --danger-bg: #3b0d1a;
        --danger-border: #881337;
        --danger-text: #fda4af;
        --ring: rgba(52, 211, 153, .3);
        --shadow: 0 28px 70px -30px rgba(0, 0, 0, .8);
      }}
    }}
    * {{ box-sizing: border-box; }}
    html, body {{ min-height: 100%; }}
    body {{
      margin: 0;
      display: grid;
      place-items: center;
      padding: 24px;
      background:
        radial-gradient(circle at 16% 12%, rgba(16, 185, 129, .18), transparent 28rem),
        radial-gradient(circle at 84% 86%, rgba(5, 150, 105, .14), transparent 26rem),
        var(--bg);
      color: var(--text);
      font-family: "Segoe UI", system-ui, -apple-system, Arial, Helvetica, sans-serif;
      line-height: 1.5;
    }}
    .card {{
      width: min(100%, 430px);
      padding: 34px;
      border: 1px solid var(--border);
      border-radius: 24px;
      background: var(--panel);
      box-shadow: var(--shadow);
    }}
    .brand {{ display: flex; align-items: center; gap: 12px; }}
    .brand svg {{ width: 46px; height: 46px; flex: none; }}
    .brand-name {{ margin: 0; font-size: 1.05rem; font-weight: 700; letter-spacing: -.01em; }}
    h1 {{ margin: 28px 0 0; font-size: clamp(1.55rem, 4vw, 1.9rem); line-height: 1.15; letter-spacing: -.035em; }}
    .alert {{
      margin-top: 20px;
      padding: 11px 13px;
      border: 1px solid var(--danger-border);
      border-radius: 12px;
      background: var(--danger-bg);
      color: var(--danger-text);
      font-size: .86rem;
    }}
    form {{ margin-top: 24px; display: grid; gap: 16px; }}
    label {{ display: grid; gap: 7px; font-size: .82rem; font-weight: 600; }}
    input {{
      width: 100%;
      padding: 12px 13px;
      border: 1px solid var(--border);
      border-radius: 11px;
      outline: none;
      background: var(--panel-soft);
      color: var(--text);
      font: inherit;
      font-size: .94rem;
      transition: border-color .15s ease, box-shadow .15s ease;
    }}
    input:focus {{ border-color: var(--brand); box-shadow: 0 0 0 4px var(--ring); }}
    button {{
      margin-top: 4px;
      width: 100%;
      padding: 12px 16px;
      border: 0;
      border-radius: 11px;
      background: linear-gradient(135deg, var(--brand), var(--brand-strong));
      color: #fff;
      font: inherit;
      font-size: .92rem;
      font-weight: 700;
      cursor: pointer;
      transition: transform .15s ease, filter .15s ease;
    }}
    button:hover {{ filter: brightness(1.05); transform: translateY(-1px); }}
    button:active {{ transform: translateY(0); }}
    @media (max-width: 480px) {{ .card {{ padding: 26px 22px; border-radius: 20px; }} }}
  </style>
</head>
<body>
  <main class="card" aria-labelledby="docs-title">
    <div class="brand">
      <svg viewBox="0 0 64 64" role="img" aria-label="Clarity">
        <rect width="64" height="64" rx="15" fill="#047857"></rect>
        <circle cx="32" cy="32" r="18.5" fill="none" stroke="#ffffff" stroke-width="5"></circle>
        <path d="M32 19.5Q34 30 44.5 32Q34 34 32 44.5Q30 34 19.5 32Q30 30 32 19.5Z" fill="#ffffff"></path>
      </svg>
      <p class="brand-name">Clarity</p>
    </div>
    <h1 id="docs-title">API documentation</h1>
    {error_markup}
    <form method="post" action="{html.escape(login_path, quote=True)}" autocomplete="on">
      <input type="hidden" name="csrf_token" value="{html.escape(csrf_token, quote=True)}">
      <input type="hidden" name="next_path" value="{html.escape(next_path, quote=True)}">
      <label>
        Username
        <input name="username" type="text" autocomplete="username" autocapitalize="none"
               spellcheck="false" maxlength="{MAX_CREDENTIAL_LENGTH}" value="{html.escape(username, quote=True)}"
               required autofocus>
      </label>
      <label>
        Password
        <input name="password" type="password" autocomplete="current-password"
               maxlength="{MAX_CREDENTIAL_LENGTH}" required>
      </label>
      <button type="submit">Sign in</button>
    </form>
  </main>
</body>
</html>"""


def _login_response(
    request: Request,
    *,
    status_code: int = 200,
    error: str = "",
    username: str = "",
    next_path: str = "",
    extra_headers: dict[str, str] | None = None,
) -> HTMLResponse:
    settings = get_settings()
    csrf_token = create_csrf_token(settings.secret_key)
    body = render_docs_login(
        login_path=settings.docs_login_path,
        csrf_token=csrf_token,
        next_path=_safe_next_path(next_path),
        error=error,
        username=username,
    )
    response = HTMLResponse(body, status_code=status_code, headers=extra_headers)
    _set_csrf_cookie(response, request, csrf_token)
    return _apply_docs_headers(response, LOGIN_CSP)


def docs_login_page(request: Request, next: str = Query(default="")) -> Response:
    if _session_is_valid(request):
        return _apply_docs_headers(
            RedirectResponse(_safe_next_path(next), status_code=303)
        )
    return _login_response(request, next_path=next)


def docs_login_submit(
    request: Request,
    username: str = Form(default=""),
    password: str = Form(default=""),
    csrf_token: str = Form(default=""),
    next_path: str = Form(default=""),
) -> Response:
    settings = get_settings()
    identity = client_ip(request) or "unknown"
    allowed, retry_after, _ = limiter.check(
        f"docs-login:{identity}",
        settings.docs_login_rate_limit,
        settings.docs_login_window_seconds,
    )
    if not allowed:
        return _login_response(
            request,
            status_code=429,
            error="Too many sign-in attempts. Please wait before trying again.",
            username=username[:MAX_CREDENTIAL_LENGTH],
            next_path=next_path,
            extra_headers={"Retry-After": str(max(1, int(retry_after) + 1))},
        )

    cookie_token = request.cookies.get(DOCS_CSRF_COOKIE)
    csrf_ok = (
        bool(csrf_token)
        and bool(cookie_token)
        and secrets.compare_digest(csrf_token, cookie_token)
        and verify_csrf_token(csrf_token, settings.secret_key)
    )
    if not csrf_ok:
        return _login_response(
            request,
            status_code=403,
            error="Your sign-in form expired. Please try again.",
            username=username[:MAX_CREDENTIAL_LENGTH],
            next_path=next_path,
        )

    if (
        len(username) > MAX_CREDENTIAL_LENGTH
        or len(password) > MAX_CREDENTIAL_LENGTH
        or not credentials_match(
            username,
            password,
            settings.docs_username,
            settings.docs_password,
        )
    ):
        return _login_response(
            request,
            status_code=401,
            error="Invalid username or password.",
            username=username[:MAX_CREDENTIAL_LENGTH],
            next_path=next_path,
        )

    session_token = create_docs_session_token(
        settings.docs_username,
        settings.docs_password,
        settings.secret_key,
        settings.docs_session_minutes,
    )
    response = RedirectResponse(_safe_next_path(next_path), status_code=303)
    _set_session_cookie(response, request, session_token)
    _clear_csrf_cookie(response, request)
    return _apply_docs_headers(response)


def docs_logout(request: Request) -> Response:
    response = RedirectResponse(get_settings().docs_login_path, status_code=303)
    _clear_session_cookie(response, request)
    _clear_csrf_cookie(response, request)
    return _apply_docs_headers(response)


def register_docs_auth_routes(app, settings) -> None:
    """Register the docs sign-in/out routes when documentation is enabled."""
    protected_paths = (settings.docs_path, settings.redoc_path, settings.openapi_path)

    def is_within(path: str, prefix: str) -> bool:
        return path == prefix or path.startswith(f"{prefix}/")

    for auth_path in (settings.docs_login_path, settings.docs_logout_path):
        if any(is_within(auth_path, protected) for protected in protected_paths):
            raise ValueError(
                "DOCS_LOGIN_PATH and DOCS_LOGOUT_PATH must not overlap the docs paths."
            )
    if settings.docs_login_path == settings.docs_logout_path:
        raise ValueError("DOCS_LOGIN_PATH and DOCS_LOGOUT_PATH must be different.")

    app.add_api_route(settings.docs_login_path, docs_login_page, methods=["GET"], include_in_schema=False)
    app.add_api_route(settings.docs_login_path, docs_login_submit, methods=["POST"], include_in_schema=False)
    app.add_api_route(settings.docs_logout_path, docs_logout, methods=["POST"], include_in_schema=False)


class DocsAuthMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app,
        username: str,
        password: str,
        secret_key: str,
        login_path: str,
        protected_paths: tuple[str, ...] = DEFAULT_DOCS_PATHS,
    ):
        super().__init__(app)
        self.username = username
        self.password = password
        self.secret_key = secret_key
        self.login_path = login_path
        self.protected_paths = tuple(protected_paths)

    def _is_protected(self, path: str) -> bool:
        return any(
            path == protected_path or path.startswith(f"{protected_path}/")
            for protected_path in self.protected_paths
        )

    def _session_valid(self, request: Request) -> bool:
        return verify_docs_session_token(
            request.cookies.get(DOCS_SESSION_COOKIE),
            self.username,
            self.password,
            self.secret_key,
        )

    def _login_redirect(self, request: Request) -> RedirectResponse:
        target = f"{self.login_path}?next={quote(request.url.path, safe='')}"
        response = RedirectResponse(target, status_code=303)
        if request.cookies.get(DOCS_SESSION_COOKIE):
            _clear_session_cookie(response, request)
        return _apply_docs_headers(response)

    def _unauthorized(self, request: Request) -> Response:
        accepts_html = "text/html" in request.headers.get("accept", "").lower()
        if request.method in {"GET", "HEAD"} and accepts_html:
            return self._login_redirect(request)
        response = JSONResponse(
            {"detail": "Authentication required."},
            status_code=401,
            headers={
                "WWW-Authenticate": 'Cookie realm="API documentation"',
                "Cache-Control": "no-store",
            },
        )
        return _apply_docs_headers(response)

    async def dispatch(self, request: Request, call_next):
        if not self._is_protected(request.url.path):
            return await call_next(request)

        if not self._session_valid(request):
            return self._unauthorized(request)

        response = await call_next(request)
        return _apply_docs_headers(response)
