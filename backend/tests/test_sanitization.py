import os

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from pydantic import ValidationError

from app.core.sanitization import sanitize_mapping, sanitize_text
from app.schemas.activity import ActivityCreate
from app.schemas.lead import LeadCreate
from app.schemas.admin import AdminUserCreate


def test_sanitize_text_normalises_and_strips_control_characters():
    assert sanitize_text("  Hello\x00 World\x07  ") == "Hello World"
    assert sanitize_text(None) is None
    assert sanitize_text(42) == 42


def test_sanitize_text_rejects_script_like_content():
    for value in ("<script>alert(1)</script>", "javascript:alert(1)", "x onclick=alert(1)"):
        with pytest.raises(ValueError):
            sanitize_text(value)


def test_schemas_apply_sanitisation():
    lead = LeadCreate(first_name="  Ada\x00", last_name="Lovelace", notes="  hello\x07 ")
    assert lead.first_name == "Ada"
    assert lead.notes == "hello"

    activity = ActivityCreate(type="call", subject="  Call\x00 Ada  ", description="Follow up")
    assert activity.subject == "Call Ada"

    with pytest.raises(ValidationError):
        LeadCreate(first_name="Ada", last_name="Lovelace", notes="<script>alert(1)</script>")

    with pytest.raises(ValidationError):
        AdminUserCreate(email="a@example.com", full_name="Admin<script>", password="password123")


def test_sanitize_mapping_handles_nested_values():
    result = sanitize_mapping({"name": "  Ada  ", "meta": {"tag": " x\x00y "}, "items": [" a ", 2]})
    assert result == {"name": "Ada", "meta": {"tag": "xy"}, "items": ["a", 2]}
