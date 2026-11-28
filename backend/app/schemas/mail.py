from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.sanitized import SanitizedModel


class EmailSendRequest(SanitizedModel):
    recipient_email: str = Field(min_length=5, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    cc: str | None = Field(default=None, max_length=500)
    bcc: str | None = Field(default=None, max_length=500)
    subject: str = Field(min_length=1, max_length=255)
    body: str = Field(min_length=1, max_length=20000)
    lead_id: int | None = None
    opportunity_id: int | None = None


class EmailMessageResponse(BaseModel):
    id: int
    owner_id: int
    recipient_email: str
    cc: str | None = None
    bcc: str | None = None
    subject: str
    body: str
    status: str
    provider_message_id: str | None = None
    error: str | None = None
    lead_id: int | None = None
    opportunity_id: int | None = None
    created_at: datetime
    sent_at: datetime | None = None

    model_config = {"from_attributes": True}


class EmailList(BaseModel):
    items: list[EmailMessageResponse]
    limit: int
    offset: int
