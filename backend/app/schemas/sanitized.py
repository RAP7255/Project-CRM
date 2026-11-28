from pydantic import BaseModel, field_validator

from app.core.sanitization import sanitize_text


class SanitizedModel(BaseModel):
    """Base model that sanitises every incoming string field."""

    @field_validator("*", mode="before")
    @classmethod
    def sanitize_strings(cls, value):
        return sanitize_text(value)
