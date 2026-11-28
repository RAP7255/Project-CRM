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


class ConversationSummaryRequest(SanitizedModel):
    transcript: str = Field(min_length=20, max_length=20000)


class ConversationSummaryResponse(BaseModel):
    summary: str
    next_actions: list[str]
