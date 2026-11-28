from datetime import datetime

from pydantic import BaseModel, Field

from app.models.activity import ActivityType


class ActivityCreate(BaseModel):
    type: ActivityType
    subject: str = Field(min_length=1, max_length=255)
    description: str | None = None
    due_at: datetime | None = None
    lead_id: int | None = None
    contact_id: int | None = None
    opportunity_id: int | None = None
    owner_id: int | None = None


class ActivityUpdate(BaseModel):
    subject: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    due_at: datetime | None = None
    is_completed: bool | None = None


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
    owner_id: int
    created_at: datetime

    model_config = {"from_attributes": True}
