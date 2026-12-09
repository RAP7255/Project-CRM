"""Shared password policy for account creation and password changes.

Development keeps a usable 8-character minimum so local fixtures stay simple.
Production (or an explicit ``PASSWORD_REQUIRE_COMPLEXITY`` opt-in) raises the
floor to 12 characters and requires at least three character classes.
"""

from __future__ import annotations

import re

from app.core.config import get_settings

UPPER = re.compile(r"[A-Z]")
LOWER = re.compile(r"[a-z]")
DIGIT = re.compile(r"\d")
SYMBOL = re.compile(r"[^A-Za-z0-9]")


def password_requirements() -> tuple[int, bool]:
    settings = get_settings()
    minimum = 12 if settings.is_production else max(8, settings.password_min_length)
    complexity = settings.is_production or settings.password_require_complexity
    return minimum, complexity


def validate_new_password(value: str) -> str:
    minimum, complexity = password_requirements()
    if len(value) < minimum:
        raise ValueError(f"Password must be at least {minimum} characters")
    if len(value) > 128:
        raise ValueError("Password must be at most 128 characters")
    if complexity:
        classes = sum(bool(pattern.search(value)) for pattern in (UPPER, LOWER, DIGIT, SYMBOL))
        if classes < 3:
            raise ValueError("Use at least three of: uppercase letters, lowercase letters, numbers, symbols")
    return value
