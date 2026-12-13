"""Regression tests for credential exposure and token hardening."""

import asyncio
import json
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

import pytest
from fastapi.exceptions import RequestValidationError

from app.core.config import DEFAULT_SECRET_KEY, assert_production_secret
from app.core.security import create_access_token, decode_access_token
from app.main import validation_error_handler


def test_access_token_carries_no_personal_identifiers():
    token = create_access_token(42, session_id=7, expires_minutes=5)
    payload = decode_access_token(token)

    assert payload["sub"] == "42"
    assert payload["sid"] == 7
    assert "email" not in payload
    assert "password" not in payload
    assert "clarity.com" not in token


def test_validation_errors_do_not_echo_the_submitted_password():
    weak_value = "weakpassword"  # 12 characters, one class: rejected by policy
    exc = RequestValidationError(
        [
            {
                "type": "value_error",
                "loc": ("body", "new_password"),
                "msg": "Value error, Use at least three character classes",
                "input": weak_value,
                "ctx": {"error": {}},
            }
        ]
    )

    response = asyncio.run(validation_error_handler(None, exc))
    payload = json.loads(response.body)
    body = response.body.decode()

    assert response.status_code == 422
    assert payload["detail"][0]["loc"] == ["body", "new_password"]
    assert "input" not in payload["detail"][0]
    assert "ctx" not in payload["detail"][0]
    assert weak_value not in body
    assert "Use at least three character classes" in body


def test_production_rejects_default_or_empty_secret_key():
    with pytest.raises(RuntimeError):
        assert_production_secret("production", DEFAULT_SECRET_KEY)
    with pytest.raises(RuntimeError):
        assert_production_secret("production", "   ")

    # Development and an explicit production secret are allowed.
    assert_production_secret("development", DEFAULT_SECRET_KEY)
    assert_production_secret("production", "a-unique-random-production-secret-value")
