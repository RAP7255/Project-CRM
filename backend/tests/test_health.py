import asyncio
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.api.health import health_check
from app.main import app, health_alias


def test_root_health_alias_matches_api_health():
    assert health_alias() == health_check() == {"status": "healthy"}


async def _get(path: str) -> int:
    messages: list[dict] = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [],
        "client": ("127.0.0.1", 1234),
        "server": ("testserver", 80),
        "root_path": "",
        "extensions": {},
        "state": {},
    }
    await app(scope, receive, send)
    return messages[0]["status"]


def test_both_health_routes_respond():
    assert asyncio.run(_get("/health")) == 200
    assert asyncio.run(_get("/api/v1/health")) == 200
    assert asyncio.run(_get("/health/nope")) == 404
