from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.sanitized import SanitizedModel


class LeadScoreResponse(BaseModel):
    score: int
    classification: str
    reasons: list[str]
    recommendation: str


class EmailDraftRequest(SanitizedModel):
    recipient_name: str = Field(min_length=1, max_length=100)
    purpose: str = Field(min_length=3, max_length=500)
    sender_name: str = Field(min_length=1, max_length=100)


class EmailDraftResponse(BaseModel):
    subject: str
    body: str
    source: str = "rules"


class ConversationSummaryRequest(SanitizedModel):
    transcript: str = Field(min_length=20, max_length=20000)


class ConversationSummaryResponse(BaseModel):
    summary: str
    next_actions: list[str]
    source: str = "rules"


class MeetingSummaryRequest(SanitizedModel):
    transcript: str = Field(min_length=20, max_length=20000)
    lead_id: int | None = None
    opportunity_id: int | None = None
    create_tasks: bool = False
    task_due_at: datetime | None = None


class TaskLink(BaseModel):
    id: int
    subject: str
    due_at: str | None = None
    link: str
    created: bool = True


class MeetingSummaryResponse(BaseModel):
    summary: str
    key_points: list[str] = []
    objections: list[str] = []
    next_actions: list[str] = []
    recommended_follow_up: str
    tasks: list[TaskLink] = []
    lead_id: int | None = None
    opportunity_id: int | None = None
    source: str = "rules"
    provider: str | None = None


class NextBestActionResponse(BaseModel):
    lead_id: int
    lead_name: str
    action: str
    channel: str
    priority: str
    reason: str
    reasons: list[str] = []
    suggested_due_at: str | None = None
    status: str
    days_since_activity: int | None = None
    source: str = "rules"
    provider: str | None = None
    ai_note: str | None = None


class DealRiskResponse(BaseModel):
    opportunity_id: int
    name: str
    amount: float
    stage: str
    owner_name: str | None = None
    risk_level: str
    risk_score: int
    reasons: list[str] = []
    recommended_action: str
    days_since_update: int
    expected_close_date: str | None = None
    link: str
    source: str = "rules"
    provider: str | None = None
    ai_note: str | None = None


class DealRiskList(BaseModel):
    items: list[DealRiskResponse]
    limit: int


class TodayItem(BaseModel):
    key: str
    kind: str
    title: str
    detail: str
    priority: str
    link: str
    due_at: str | None = None


class TodayCounts(BaseModel):
    overdue: int = 0
    due_soon: int = 0
    at_risk_deals: int = 0
    leads_need_attention: int = 0


class TodayResponse(BaseModel):
    role: str
    role_label: str
    date: str
    counts: TodayCounts
    items: list[TodayItem]
