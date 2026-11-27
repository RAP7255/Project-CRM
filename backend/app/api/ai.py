import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.lead import Lead, LeadStatus
from app.models.user import User, UserRole
from app.schemas.ai import ConversationSummaryRequest, ConversationSummaryResponse, EmailDraftRequest, EmailDraftResponse, LeadScoreResponse

router = APIRouter(prefix="/ai")


def accessible_lead(lead_id: int, db: Session, user: User) -> Lead:
    query = db.query(Lead).filter(Lead.id == lead_id, Lead.is_archived.is_(False))
    if user.role not in (UserRole.ADMIN, UserRole.SALES_MANAGER): query = query.filter(Lead.owner_id == user.id)
    lead = query.first()
    if not lead: raise HTTPException(status_code=404, detail="Lead not found")
    return lead


@router.get("/leads/{lead_id}/score", response_model=LeadScoreResponse)
def score_lead(lead_id: int, db: Annotated[Session, Depends(get_db)], current_user: Annotated[User, Depends(get_current_user)]):
    lead = accessible_lead(lead_id, db, current_user)
    score, reasons = 25, ["Baseline score for a new prospect"]
    if lead.email: score += 15; reasons.append("Email address is available")
    if lead.phone: score += 15; reasons.append("Phone number is available")
    if lead.source: score += 10; reasons.append("Lead source is recorded")
    if lead.status == LeadStatus.CONTACTED: score += 10; reasons.append("Initial contact has been made")
    if lead.status == LeadStatus.QUALIFIED: score += 30; reasons.append("Lead has been qualified")
    score = min(score, 100)
    classification = "hot" if score >= 70 else "warm" if score >= 45 else "cold"
    recommendation = "Contact within 24 hours" if classification == "hot" else "Schedule a discovery follow-up" if classification == "warm" else "Enrich contact details before outreach"
    return LeadScoreResponse(score=score, classification=classification, reasons=reasons, recommendation=recommendation)


@router.post("/email-draft", response_model=EmailDraftResponse)
def draft_email(payload: EmailDraftRequest, _: Annotated[User, Depends(get_current_user)]):
    subject = f"Following up: {payload.purpose[:70]}"
    body = f"Hi {payload.recipient_name},\n\nI hope you are doing well. I wanted to follow up regarding {payload.purpose}. Please let me know a convenient time to discuss this further or if there is any additional information I can share.\n\nBest regards,\n{payload.sender_name}"
    return EmailDraftResponse(subject=subject, body=body)


@router.post("/conversation-summary", response_model=ConversationSummaryResponse)
def summarize_conversation(payload: ConversationSummaryRequest, _: Annotated[User, Depends(get_current_user)]):
    sentences = re.split(r"(?<=[.!?])\s+", payload.transcript.strip())
    summary = " ".join(sentences[:3])
    actions = [sentence.strip() for sentence in sentences if re.search(r"\b(follow up|send|schedule|call|share|next step)\b", sentence, re.IGNORECASE)]
    return ConversationSummaryResponse(summary=summary, next_actions=actions[:5] or ["Review the conversation and define the next follow-up."])
