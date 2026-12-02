import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.access import apply_owner_scope
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.activity import Activity
from app.models.lead import Lead, LeadStatus
from app.models.opportunity import Opportunity
from app.models.user import User
from app.schemas.ai import (
    ConversationSummaryRequest,
    ConversationSummaryResponse,
    DealRiskList,
    DealRiskResponse,
    EmailDraftRequest,
    EmailDraftResponse,
    LeadScoreResponse,
    MeetingSummaryRequest,
    MeetingSummaryResponse,
    NextBestActionResponse,
    TodayResponse,
)
from app.services.ai_insights import (
    build_today,
    deal_risk_for_opportunity,
    deal_risks,
    last_activity_map,
    next_action_for_lead,
)
from app.services.ai_provider import generate_json
from app.services.meeting_summary import summarize_call

router = APIRouter(prefix="/ai")


def accessible_lead(lead_id: int, db: Session, user: User) -> Lead:
    query = db.query(Lead).filter(Lead.id == lead_id, Lead.is_archived.is_(False))
    query = apply_owner_scope(query, Lead.owner_id, db, user)
    lead = query.first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    return lead


def accessible_opportunity(opportunity_id: int, db: Session, user: User) -> Opportunity:
    query = apply_owner_scope(db.query(Opportunity), Opportunity.owner_id, db, user)
    deal = query.filter(Opportunity.id == opportunity_id).first()
    if not deal:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    return deal


@router.get("/today", response_model=TodayResponse)
def today(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return build_today(db, current_user)


@router.get("/leads/{lead_id}/next-action", response_model=NextBestActionResponse)
def lead_next_action(
    lead_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    lead = accessible_lead(lead_id, db, current_user)
    return next_action_for_lead(db, lead, current_user)


@router.get("/deal-risks", response_model=DealRiskList)
def list_deal_risks(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    limit: int = Query(20, ge=1, le=100),
):
    return DealRiskList(items=deal_risks(db, current_user, limit=limit), limit=limit)


@router.get("/opportunities/{opportunity_id}/risk", response_model=DealRiskResponse)
def opportunity_risk(
    opportunity_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    deal = accessible_opportunity(opportunity_id, db, current_user)
    last_activity = last_activity_map(db, current_user, Activity.opportunity_id, [deal.id]).get(deal.id)
    return deal_risk_for_opportunity(db, deal, current_user, last_activity=last_activity)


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
    generated, _provider = generate_json(
        "You are a professional sales assistant. Reply with JSON only: "
        '{"subject": "short subject", "body": "plain-text email body"}. '
        "Keep the email concise, warm, and specific to the stated purpose.",
        f"Recipient: {payload.recipient_name}. Purpose: {payload.purpose}. Sender: {payload.sender_name}.",
        max_tokens=500,
    )
    if generated:
        subject = generated.get("subject")
        body = generated.get("body")
        if isinstance(subject, str) and isinstance(body, str) and subject.strip() and body.strip():
            return EmailDraftResponse(subject=subject.strip()[:255], body=body.strip()[:20000], source="rules+llm")

    subject = f"Following up: {payload.purpose[:70]}"
    body = f"Hi {payload.recipient_name},\n\nI hope you are doing well. I wanted to follow up regarding {payload.purpose}. Please let me know a convenient time to discuss this further or if there is any additional information I can share.\n\nBest regards,\n{payload.sender_name}"
    return EmailDraftResponse(subject=subject, body=body)


@router.post("/conversation-summary", response_model=ConversationSummaryResponse)
def summarize_conversation(payload: ConversationSummaryRequest, _: Annotated[User, Depends(get_current_user)]):
    generated, _provider = generate_json(
        "You are a sales conversation analyst. Reply with JSON only: "
        '{"summary": "two or three sentences", "next_actions": ["action one", "action two"]}. '
        "Use only facts present in the transcript. Keep actions short and practical.",
        payload.transcript,
        max_tokens=600,
    )
    if generated:
        summary = generated.get("summary")
        actions = generated.get("next_actions")
        if isinstance(summary, str) and summary.strip() and isinstance(actions, list):
            cleaned = [str(action).strip()[:300] for action in actions if str(action).strip()][:5]
            if cleaned:
                return ConversationSummaryResponse(summary=summary.strip()[:4000], next_actions=cleaned, source="rules+llm")

    sentences = re.split(r"(?<=[.!?])\s+", payload.transcript.strip())
    summary = " ".join(sentences[:3])
    actions = [sentence.strip() for sentence in sentences if re.search(r"\b(follow up|send|schedule|call|share|next step)\b", sentence, re.IGNORECASE)]
    return ConversationSummaryResponse(summary=summary, next_actions=actions[:5] or ["Review the conversation and define the next follow-up."])


@router.post("/meetings/summarize", response_model=MeetingSummaryResponse)
def summarize_meeting(
    payload: MeetingSummaryRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    lead = accessible_lead(payload.lead_id, db, current_user) if payload.lead_id else None
    opportunity = (
        accessible_opportunity(payload.opportunity_id, db, current_user)
        if payload.opportunity_id
        else None
    )
    result = summarize_call(
        db,
        current_user,
        payload.transcript,
        lead=lead,
        opportunity=opportunity,
        create_tasks=payload.create_tasks,
        task_due_at=payload.task_due_at,
    )
    if payload.create_tasks:
        db.commit()
    return result
