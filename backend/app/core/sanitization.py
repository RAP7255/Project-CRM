"""Input sanitisation shared by all API schemas.

Rules: normalise Unicode, remove control characters, trim whitespace, and
reject script-like markup. Length limits remain declared on fields with
Pydantic ``Field`` so validation errors stay descriptive.
"""

from __future__ import annotations

import re
import unicodedata

CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
SCRIPT_LIKE_MARKUP = re.compile(
    r"<\s*(script|iframe|object|embed|link|meta|style|svg|img)\b|javascript:|on(error|load|click|focus)\s*=",
    re.IGNORECASE,
)


def sanitize_text(value: object) -> object:
    if not isinstance(value, str):
        return value
    text = unicodedata.normalize("NFKC", value)
    text = CONTROL_CHARACTERS.sub("", text)
    text = text.strip()
    if SCRIPT_LIKE_MARKUP.search(text):
        raise ValueError("HTML tags and script-like content are not allowed")
    return text


def sanitize_mapping(values: dict) -> dict:
    result: dict = {}
    for key, value in values.items():
        if isinstance(value, str):
            result[key] = sanitize_text(value)
        elif isinstance(value, dict):
            result[key] = sanitize_mapping(value)
        elif isinstance(value, list):
            result[key] = [sanitize_mapping(item) if isinstance(item, dict) else sanitize_text(item) for item in value]
        else:
            result[key] = value
    return result
