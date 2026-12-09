from datetime import datetime

from pydantic import BaseModel, Field


class NotificationResponse(BaseModel):
    id: int
    user_id: int
    title: str
    body: str | None
    kind: str
    event: str
    channel: str
    severity: str
    entity_type: str | None
    entity_id: int | None
    link: str | None
    is_read: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class NotificationPreferenceItem(BaseModel):
    event: str = Field(min_length=2, max_length=80)
    channel: str = Field(default="in_app", pattern="^(in_app|email)$")
    enabled: bool = True


class NotificationPreferenceResponse(NotificationPreferenceItem):
    label: str | None = None
    model_config = {"from_attributes": True}


class ReminderCreate(BaseModel):
    subject: str = Field(min_length=1, max_length=255)
    message: str | None = None
    due_at: datetime
    owner_id: int | None = None
    lead_id: int | None = None
    contact_id: int | None = None
    opportunity_id: int | None = None


class DigestResult(BaseModel):
    period: str
    recipients: int
    notifications_created: int


class ScanResult(BaseModel):
    overdue_reminders: int
    stalled_deals: int
    renewal_alerts: int = 0
    tender_alerts: int = 0
    notifications_created: int
