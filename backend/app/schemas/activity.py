from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.activity import ActivityType, ActivityVisibility
from app.schemas.sanitized import SanitizedModel


class ActivityCreate(SanitizedModel):
    type: ActivityType
    subject: str = Field(min_length=1, max_length=255)
    description: str | None = None
    due_at: datetime | None = None
    lead_id: int | None = None
    contact_id: int | None = None
    opportunity_id: int | None = None
    company_id: int | None = None
    owner_id: int | None = None
    visibility: ActivityVisibility = ActivityVisibility.SHARED
    outcome: str | None = Field(default=None, max_length=120)
    pain_points: str | None = None
    objections: str | None = None
    budget_signal: str | None = Field(default=None, max_length=120)
    decision_maker: str | None = Field(default=None, max_length=255)
    next_action: str | None = None
    follow_up_at: datetime | None = None
    interaction_at: datetime | None = None


class ActivityUpdate(SanitizedModel):
    type: ActivityType | None = None
    subject: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    due_at: datetime | None = None
    is_completed: bool | None = None
    lead_id: int | None = None
    contact_id: int | None = None
    opportunity_id: int | None = None
    company_id: int | None = None
    owner_id: int | None = None
    visibility: ActivityVisibility | None = None
    outcome: str | None = Field(default=None, max_length=120)
    pain_points: str | None = None
    objections: str | None = None
    budget_signal: str | None = Field(default=None, max_length=120)
    decision_maker: str | None = Field(default=None, max_length=255)
    next_action: str | None = None
    follow_up_at: datetime | None = None
    interaction_at: datetime | None = None


class ActivityResponse(BaseModel):
    id: int
    type: ActivityType
    subject: str
    description: str | None
    due_at: datetime | None
    completed_at: datetime | None
    is_completed: bool
    lead_id: int | None
    contact_id: int | None
    opportunity_id: int | None
    company_id: int | None
    owner_id: int
    visibility: str
    outcome: str | None
    pain_points: str | None
    objections: str | None
    budget_signal: str | None
    decision_maker: str | None
    next_action: str | None
    follow_up_at: datetime | None
    interaction_at: datetime | None
    attachment_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class AttachmentResponse(BaseModel):
    id: int
    activity_id: int
    uploaded_by_id: int
    original_name: str
    content_type: str | None
    size_bytes: int
    checksum: str
    created_at: datetime

    model_config = {"from_attributes": True}


class TimelineEvent(BaseModel):
    kind: str
    type: str
    title: str
    description: str | None = None
    occurred_at: datetime
    visibility: str = "shared"
    owner_id: int | None = None
    owner_name: str | None = None
    activity_id: int | None = None
    attachment_count: int = 0
    metadata: dict[str, Any] = {}


class TimelineResponse(BaseModel):
    entity_type: str
    entity_id: int
    events: list[TimelineEvent]
