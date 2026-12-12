import asyncio
import os
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

import pytest
from fastapi import HTTPException
from starlette.responses import PlainTextResponse

import app.main as main_module
from app.core import docs_auth
from app.core.config import docs_enabled_for, normalize_route_path
from app.core.docs_auth import (
    DOCS_CSRF_COOKIE,
    DOCS_SESSION_COOKIE,
    DocsAuthMiddleware,
    create_csrf_token,
    create_docs_session_token,
    credentials_match,
    docs_login_page,
    docs_login_submit,
    docs_logout,
    register_docs_auth_routes,
    verify_csrf_token,
    verify_docs_session_token,
)

SECRET = "test-secret-key-that-is-long-enough-for-hs256"
PATHS = ("/docs", "/redoc", "/openapi.json")


def test_docs_are_disabled_without_credentials():
    # Fail closed: no username/password means no docs, in every environment.
    assert docs_enabled_for("production", "true") is False
    assert docs_enabled_for("development", None) is False
    assert docs_enabled_for("development", "true", "admin", "") is False
    assert docs_enabled_for("development", "true", "", "secret") is False


def test_docs_require_credentials_and_follow_the_flag():
    assert docs_enabled_for("development", None, "admin", "secret") is True
    assert docs_enabled_for("development", "true", "admin", "secret") is True
    assert docs_enabled_for("development", "false", "admin", "secret") is False
    assert docs_enabled_for("staging", "yes", "admin", "secret") is True
    # Production defaults to off, but an explicit enable is allowed when protected.
    assert docs_enabled_for("production", None, "admin", "secret") is False
    assert docs_enabled_for("production", "true", "admin", "secret") is True


def test_credentials_match():
    assert credentials_match("admin", "secret", "admin", "secret") is True
    assert credentials_match("admin", "wrong", "admin", "secret") is False
    assert credentials_match("other", "secret", "admin", "secret") is False


def test_route_path_normalisation():
    assert normalize_route_path("internal/docs", "/docs") == "/internal/docs"
    assert normalize_route_path("  /internal/docs/  ", "/docs") == "/internal/docs"
    assert normalize_route_path("", "/docs") == "/docs"
    assert normalize_route_path(None, "/docs") == "/docs"
    assert normalize_route_path("/", "/docs") == "/docs"


def test_session_token_round_trip_and_credential_binding():
    token = create_docs_session_token("admin", "secret", SECRET, 30)
    assert verify_docs_session_token(token, "admin", "secret", SECRET) is True
    assert verify_docs_session_token(token, "admin", "changed", SECRET) is False
    assert verify_docs_session_token(token, "other", "secret", SECRET) is False
    assert verify_docs_session_token(token, "admin", "secret", "wrong-secret-key-that-is-long-enough") is False
    assert verify_docs_session_token(token + "x", "admin", "secret", SECRET) is False
    assert verify_docs_session_token(None, "admin", "secret", SECRET) is False
    # Expired tokens are rejected by PyJWT.
    expired = create_docs_session_token("admin", "secret", SECRET, -1)
    assert verify_docs_session_token(expired, "admin", "secret", SECRET) is False


def test_csrf_token_validation():
    token = create_csrf_token(SECRET)
    assert verify_csrf_token(token, SECRET) is True
    assert verify_csrf_token(token, "wrong-secret-key-that-is-long-enough") is False
    assert verify_csrf_token(token + "x", SECRET) is False
    assert verify_csrf_token(None, SECRET) is False


def test_db_test_is_hidden_in_production(monkeypatch):
    monkeypatch.setattr(main_module, "settings", SimpleNamespace(is_production=True))
    with pytest.raises(HTTPException) as error:
        main_module.database_test()
    assert error.value.status_code == 404


def _documentation_settings():
    return SimpleNamespace(
        app_name="AI CRM API",
        secret_key=SECRET,
        docs_username="admin",
        docs_password="secret",
        docs_path="/docs",
        redoc_path="/redoc",
        openapi_path="/openapi.json",
        docs_login_path="/docs-login",
        docs_logout_path="/docs-logout",
        docs_session_minutes=480,
        docs_login_rate_limit=5,
        docs_login_window_seconds=300,
        cookie_secure=False,
    )


def _request(cookies: dict[str, str] | None = None, scheme: str = "http", path: str = "/docs-login"):
    return SimpleNamespace(
        url=SimpleNamespace(scheme=scheme, path=path),
        headers={},
        cookies=cookies or {},
        client=SimpleNamespace(host="127.0.0.1"),
        method="POST",
    )


async def _run_docs(
    path: str,
    *,
    cookie: str | None = None,
    accept: str = "*/*",
    method: str = "GET",
    protected_paths: tuple[str, ...] = PATHS,
    secret_key: str = SECRET,
) -> list[dict]:
    async def inner(scope, receive, send):
        await PlainTextResponse("ok")(scope, receive, send)

    guarded = DocsAuthMiddleware(
        inner,
        "admin",
        "secret",
        secret_key,
        "/docs-login",
        protected_paths,
    )
    messages: list[dict] = []
    headers = [(b"accept", accept.encode())]
    if cookie:
        headers.append((b"cookie", cookie.encode()))

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "https",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 1234),
        "server": ("testserver", 443),
        "root_path": "",
        "extensions": {},
        "state": {},
    }
    await guarded(scope, receive, send)
    return messages


def test_docs_middleware_redirects_html_visitors_to_branded_login():
    response = asyncio.run(_run_docs("/docs", accept="text/html"))
    assert response[0]["status"] == 303
    headers = {key.lower(): value for key, value in response[0]["headers"]}
    assert headers[b"location"].startswith(b"/docs-login?next=%2Fdocs")
    assert b"no-store" in headers[b"cache-control"]
    assert b"noindex" in headers[b"x-robots-tag"]


def test_docs_middleware_denies_non_html_without_a_session():
    response = asyncio.run(_run_docs("/openapi.json"))
    assert response[0]["status"] == 401
    headers = {key.lower(): value for key, value in response[0]["headers"]}
    assert headers[b"www-authenticate"] == b'Cookie realm="API documentation"'
    assert b"Authentication required" in response[-1]["body"]


def test_docs_middleware_allows_a_valid_session_and_public_paths():
    token = create_docs_session_token("admin", "secret", SECRET, 30)
    cookie = f"{DOCS_SESSION_COOKIE}={token}"
    allowed = asyncio.run(_run_docs("/docs", cookie=cookie, accept="text/html"))
    assert allowed[0]["status"] == 200
    assert b"".join(
        message.get("body", b"") for message in allowed if message["type"] == "http.response.body"
    ) == b"ok"

    public = asyncio.run(_run_docs("/api/v1/leads"))
    assert public[0]["status"] == 200


def test_docs_middleware_rejects_tampered_or_foreign_sessions():
    wrong_password = create_docs_session_token("admin", "changed", SECRET, 30)
    blocked = asyncio.run(
        _run_docs("/docs", cookie=f"{DOCS_SESSION_COOKIE}={wrong_password}", accept="text/html")
    )
    assert blocked[0]["status"] == 303

    wrong_secret = create_docs_session_token("admin", "secret", "another-secret-key-that-is-long-enough", 30)
    blocked = asyncio.run(
        _run_docs("/openapi.json", cookie=f"{DOCS_SESSION_COOKIE}={wrong_secret}")
    )
    assert blocked[0]["status"] == 401


def test_docs_middleware_protects_custom_paths_only():
    paths = ("/internal/api-docs", "/internal/openapi.json")
    blocked = asyncio.run(_run_docs("/internal/api-docs", accept="text/html", protected_paths=paths))
    assert blocked[0]["status"] == 303

    token = create_docs_session_token("admin", "secret", SECRET, 30)
    allowed = asyncio.run(
        _run_docs(
            "/internal/api-docs",
            cookie=f"{DOCS_SESSION_COOKIE}={token}",
            accept="text/html",
            protected_paths=paths,
        )
    )
    assert allowed[0]["status"] == 200

    # The old default path is not guarded because it is no longer registered.
    old = asyncio.run(_run_docs("/docs", protected_paths=paths))
    assert old[0]["status"] == 200


def _cookie_value(set_cookie: str) -> str:
    return set_cookie.split(";", 1)[0].split("=", 1)[1]


def test_login_page_uses_csrf_and_hides_password(monkeypatch):
    monkeypatch.setattr(docs_auth, "get_settings", _documentation_settings)
    monkeypatch.setattr(docs_auth.limiter, "check", lambda *args, **kwargs: (True, 0.0, 1))

    csrf = create_csrf_token(SECRET)
    response = docs_login_submit(
        _request({DOCS_CSRF_COOKIE: csrf}),
        username="admin",
        password="secret",
        csrf_token=csrf,
        next_path="/docs",
    )
    assert response.status_code == 303
    cookies = response.headers.getlist("set-cookie")
    session_cookie = next(cookie for cookie in cookies if cookie.startswith(DOCS_SESSION_COOKIE))
    assert "HttpOnly" in session_cookie
    assert "SameSite=strict" in session_cookie
    session_token = _cookie_value(session_cookie)
    assert verify_docs_session_token(session_token, "admin", "secret", SECRET) is True


def test_login_page_omits_extra_security_copy(monkeypatch):
    monkeypatch.setattr(docs_auth, "get_settings", _documentation_settings)
    response = docs_login_page(_request(), next="/docs")
    body = response.body.decode()
    assert "Clarity" in body
    assert "API documentation" in body
    for unwanted in (
        "Access is rate limited",
        "Unauthorized access is prohibited",
        "protected OpenAPI reference",
        "Restricted area",
        "Customer operations",
    ):
        assert unwanted not in body


def test_login_rejects_bad_credentials_without_echoing_the_password(monkeypatch):
    monkeypatch.setattr(docs_auth, "get_settings", _documentation_settings)
    monkeypatch.setattr(docs_auth.limiter, "check", lambda *args, **kwargs: (True, 0.0, 1))

    csrf = create_csrf_token(SECRET)
    response = docs_login_submit(
        _request({DOCS_CSRF_COOKIE: csrf}),
        username="admin",
        password="super-secret-wrong-password",
        csrf_token=csrf,
        next_path="/docs",
    )
    assert response.status_code == 401
    body = response.body.decode()
    assert "Invalid username or password." in body
    assert "super-secret-wrong-password" not in body
    assert not any(
        cookie.startswith(f"{DOCS_SESSION_COOKIE}=")
        for cookie in response.headers.getlist("set-cookie")
    )


def test_login_rejects_missing_or_mismatched_csrf(monkeypatch):
    monkeypatch.setattr(docs_auth, "get_settings", _documentation_settings)
    monkeypatch.setattr(docs_auth.limiter, "check", lambda *args, **kwargs: (True, 0.0, 1))

    csrf = create_csrf_token(SECRET)
    response = docs_login_submit(
        _request({DOCS_CSRF_COOKIE: csrf}),
        username="admin",
        password="secret",
        csrf_token="not-the-cookie-token",
        next_path="/docs",
    )
    assert response.status_code == 403

    missing = docs_login_submit(
        _request(),
        username="admin",
        password="secret",
        csrf_token=csrf,
        next_path="/docs",
    )
    assert missing.status_code == 403


def test_login_is_rate_limited(monkeypatch):
    monkeypatch.setattr(docs_auth, "get_settings", _documentation_settings)
    monkeypatch.setattr(docs_auth.limiter, "check", lambda *args, **kwargs: (False, 42.0, 5))

    response = docs_login_submit(
        _request(),
        username="admin",
        password="secret",
        csrf_token="irrelevant",
        next_path="/docs",
    )
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "43"


def test_authenticated_login_page_redirects_to_docs(monkeypatch):
    monkeypatch.setattr(docs_auth, "get_settings", _documentation_settings)
    token = create_docs_session_token("admin", "secret", SECRET, 30)
    response = docs_login_page(_request({DOCS_SESSION_COOKIE: token}), next="/docs")
    assert response.status_code == 303
    assert response.headers["location"] == "/docs"


def test_login_redirect_rejects_open_redirects(monkeypatch):
    monkeypatch.setattr(docs_auth, "get_settings", _documentation_settings)
    token = create_docs_session_token("admin", "secret", SECRET, 30)
    response = docs_login_page(
        _request({DOCS_SESSION_COOKIE: token}),
        next="//evil.example/steal",
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/docs"


def test_auth_paths_cannot_overlap_registered_docs_paths(monkeypatch):
    settings = _documentation_settings()
    settings.docs_login_path = "/docs/login"
    monkeypatch.setattr(docs_auth, "get_settings", lambda: settings)
    with pytest.raises(ValueError):
        register_docs_auth_routes(SimpleNamespace(add_api_route=lambda *args, **kwargs: None), settings)


def test_logout_clears_the_session_cookie(monkeypatch):
    monkeypatch.setattr(docs_auth, "get_settings", _documentation_settings)
    response = docs_logout(_request())
    assert response.status_code == 303
    cookies = response.headers.getlist("set-cookie")
    session_cookie = next(cookie for cookie in cookies if cookie.startswith(DOCS_SESSION_COOKIE))
    assert "Max-Age=0" in session_cookie
    assert "HttpOnly" in session_cookie
