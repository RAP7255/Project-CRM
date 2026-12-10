"""Symmetric encryption for secrets that must be replayed, such as SMTP passwords.

The key is derived from ``SECRET_KEY`` with a domain-separated hash. Rotating the
application secret therefore invalidates stored mailbox passwords, which then
need to be re-entered in Settings.
"""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


def _fernet() -> Fernet:
    digest = hashlib.sha256(f"clarity-mail-account:{get_settings().secret_key}".encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_secret(value: str | None) -> str:
    if not value:
        return ""
    try:
        return _fernet().decrypt(value.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, TypeError):
        return ""
