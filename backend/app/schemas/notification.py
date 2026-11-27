from datetime import datetime

from pydantic import BaseModel


class NotificationResponse(BaseModel):
    id: int
    title: str
    body: str | None
    kind: str
    is_read: bool
    created_at: datetime
    model_config = {"from_attributes": True}
