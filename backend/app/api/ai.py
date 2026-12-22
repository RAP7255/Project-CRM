from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.access import apply_owner_scope
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.activity import Activity
from app.models.company import Company
from app.models.lead import Lead
from app.models.opportunity import Opportunity
from app.models.user import User
from app.schemas.ai import (
    AIModelStatus,
    AISearchResponse,
    AIStatusResponse,
    ConversationSummaryRequest,
    ConversationSummaryResponse,
    CopilotRequest,
    CopilotResponse,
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
from app.services.ai_copilot import ask_copilot
from app.services.ai_insights import (
    build_today,
    deal_risk_for_opportunity,
    deal_risks,
    last_activity_map,
    next_action_for_lead,
    score_lead_record,
    visible_activities,
)
from app.services.ai_provider import generate_json, get_ai_provider
from app.services.ai_search import search_records
from app.services.local_embeddings import embedding_status
from app.services.local_models import (
    LOCAL_DRAFT_PROVIDER,
    LOCAL_DRAFT_VERSION,
    LOCAL_NLP_PROVIDER,
    LOCAL_NLP_VERSION,
    local_model_status,
)
from app.services.meeting_summary import analyze_call_transcript, summarize_call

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


@router.get("/status", response_model=AIStatusResponse)
def ai_status(_: Annotated[User, Depends(get_current_user)]):
    models = [AIModelStatus(**item) for item in local_model_status()]
    models.append(AIModelStatus(**embedding_status()))
    return AIStatusResponse(
        external_provider_configured=get_ai_provider() is not None,
        fallback="rules",
        models=models,
    )


@router.post("/copilot", response_model=CopilotResponse)
def copilot(
    payload: CopilotRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return ask_copilot(db, current_user, payload.question)


@router.get("/search", response_model=AISearchResponse)
def ai_search(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    q: str = Query(min_length=2, max_length=200),
    limit: int = Query(8, ge=1, le=20),
):
    return search_records(db, current_user, q, limit=limit)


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
def score_lead(
    lead_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    lead = accessible_lead(lead_id, db, current_user)
    return score_lead_record(db, lead, current_user)


def _latest_shared_interaction(db: Session, user: User, column, record_id: int) -> Activity | None:
    """Prefer the latest shared interaction with an explicit next step."""

    base = visible_activities(db, user).filter(column == record_id, Activity.visibility != "private")
    ordering = func.coalesce(Activity.interaction_at, Activity.created_at).desc()
    latest = base.filter(Activity.next_action.is_not(None)).order_by(ordering).first()
    if latest is None:
        latest = base.order_by(ordering).first()
    return latest


def _email_context(
    db: Session | None,
    user: User | None,
    payload: EmailDraftRequest,
) -> tuple[dict[str, str], list[str]]:
    if db is None or user is None:
        return {}, []
    facts: dict[str, str] = {}
    used: list[str] = []
    lead = accessible_lead(payload.lead_id, db, user) if payload.lead_id else None
    deal = accessible_opportunity(payload.opportunity_id, db, user) if payload.opportunity_id else None
    if lead:
        facts["lead_name"] = f"{lead.first_name} {lead.last_name}".strip()
        used.append("lead")
        status = lead.status.value if hasattr(lead.status, "value") else str(lead.status)
        facts["lead_status"] = status
        used.append("lead_status")
        if lead.source:
            facts["lead_source"] = lead.source
        if lead.company_id:
            company = db.get(Company, lead.company_id)
            if company:
                facts["company_name"] = company.name
                used.append("company")
        latest = _latest_shared_interaction(db, user, Activity.lead_id, lead.id)
        if latest:
            follow_up = (latest.next_action or latest.subject or "").strip()
            if follow_up:
                facts["follow_up"] = follow_up[:200]
                used.append("recent_activity")
    if deal:
        facts["deal_name"] = deal.name
        used.append("opportunity")
        stage = deal.stage.value if hasattr(deal.stage, "value") else str(deal.stage)
        facts["deal_stage"] = stage
        used.append("deal_stage")
        if deal.expected_close_date:
            facts["deal_close_date"] = deal.expected_close_date.date().isoformat()
            used.append("expected_close_date")
        if deal.amount is not None:
            facts["deal_amount"] = f"{float(deal.amount):.0f}"
            used.append("deal_amount")
        if not lead:
            latest = _latest_shared_interaction(db, user, Activity.opportunity_id, deal.id)
            if latest:
                follow_up = (latest.next_action or latest.subject or "").strip()
                if follow_up:
                    facts["follow_up"] = follow_up[:200]
                    used.append("recent_activity")
    return facts, used


def _local_email_draft(
    payload: EmailDraftRequest,
    facts: dict[str, str],
    context_used: list[str],
) -> EmailDraftResponse:
    intent = (payload.intent or "follow_up").strip().lower()
    purpose = payload.purpose.strip()
    if intent in {"proposal", "quote"}:
        subject = f"Proposal: {purpose[:70]}"
    elif intent in {"meeting", "schedule"}:
        subject = f"Meeting follow-up: {purpose[:70]}"
    elif intent in {"reminder"}:
        subject = f"Quick reminder: {purpose[:70]}"
    elif intent in {"thank_you", "thanks"}:
        subject = f"Thank you: {purpose[:70]}"
    else:
        subject = f"Following up: {purpose[:70]}"

    lines = [f"Hi {payload.recipient_name},", ""]
    lead_name = facts.get("lead_name")
    company_name = facts.get("company_name")
    if lead_name and company_name:
        lines.append(f"I'm reaching out about {lead_name} at {company_name}.")
    elif lead_name:
        lines.append(f"I'm reaching out about {lead_name}.")
    elif company_name:
        lines.append(f"I'm reaching out about {company_name}.")
    if facts.get("deal_name"):
        deal_line = f"For the {facts['deal_name']} opportunity"
        if facts.get("deal_stage"):
            deal_line += f", currently at the {facts['deal_stage']} stage"
        if facts.get("deal_close_date"):
            deal_line += f" with an expected close date of {facts['deal_close_date']}"
        lines.append(deal_line + ".")

    if intent in {"proposal", "quote"}:
        lines.append(
            f"I'd like to share the proposal regarding {purpose}. Please review it and let me know if you have any questions or would like to discuss it."
        )
    elif intent in {"meeting", "schedule"}:
        lines.append(
            f"I wanted to follow up on our meeting regarding {purpose} and confirm the next step."
        )
    elif intent in {"reminder"}:
        lines.append(f"This is a gentle reminder regarding {purpose}.")
    elif intent in {"thank_you", "thanks"}:
        lines.append(f"Thank you for your time regarding {purpose}.")
    else:
        lines.append(
            f"I wanted to follow up regarding {purpose}. Please let me know a convenient time to discuss this further or if there is any additional information I can share."
        )
    if facts.get("follow_up"):
        lines.append(f"Next step: {facts['follow_up']}")
    lines.extend(["", "Best regards,", payload.sender_name])
    return EmailDraftResponse(
        subject=subject[:255],
        body="\n".join(lines)[:20000],
        source="rules+context",
        provider=LOCAL_DRAFT_PROVIDER,
        model_version=LOCAL_DRAFT_VERSION,
        context_used=context_used,
    )


@router.post("/email-draft", response_model=EmailDraftResponse)
def draft_email(
    payload: EmailDraftRequest,
    current_user: User | None = Depends(get_current_user),
    db: Session | None = Depends(get_db),
):
    # Direct unit calls pass only the payload; FastAPI always injects both
    # dependencies in production. Only query context when a real Session exists.
    active_db = db if isinstance(db, Session) else None
    active_user = current_user if isinstance(current_user, User) else None
    facts, context_used = _email_context(active_db, active_user, payload)

    context_text = "; ".join(f"{key}={value}" for key, value in facts.items()) or "no linked CRM context"
    generated, provider = generate_json(
        "You are a professional sales assistant. Reply with JSON only: "
        '{"subject": "short subject", "body": "plain-text email body"}. '
        "Keep the email concise, warm, and grounded in the supplied CRM context. "
        "Never invent customer facts, dates, or promises.",
        (
            f"Recipient: {payload.recipient_name}. Purpose: {payload.purpose}. "
            f"Sender: {payload.sender_name}. Intent: {payload.intent}. Context: {context_text}."
        ),
        max_tokens=500,
    )
    if generated:
        subject = generated.get("subject")
        body = generated.get("body")
        if isinstance(subject, str) and isinstance(body, str) and subject.strip() and body.strip():
            return EmailDraftResponse(
                subject=subject.strip()[:255],
                body=body.strip()[:20000],
                source="rules+llm",
                provider=provider,
                context_used=context_used,
            )
    return _local_email_draft(payload, facts, context_used)


def _clean_list(value, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in value:
        text = " ".join(str(item).split()).strip()
        if len(text) < 3 or text.casefold() in seen:
            continue
        seen.add(text.casefold())
        cleaned.append(text[:300])
        if len(cleaned) >= limit:
            break
    return cleaned


@router.post("/conversation-summary", response_model=ConversationSummaryResponse)
def summarize_conversation(
    payload: ConversationSummaryRequest,
    _: Annotated[User, Depends(get_current_user)],
):
    local = analyze_call_transcript(payload.transcript)
    summary = local["summary"]
    next_actions = list(local["next_actions"])
    key_points = list(local["key_points"])
    objections = list(local["objections"])
    sentiment = local["sentiment"]
    source = "rules"
    provider: str | None = LOCAL_NLP_PROVIDER
    model_version: str | None = LOCAL_NLP_VERSION

    generated, external_provider = generate_json(
        "You are a sales conversation analyst. Reply with JSON only: "
        '{"summary": "two or three sentences", "key_points": ["short fact"], '
        '"objections": ["customer concern"], "next_actions": ["action one", "action two"]}. '
        "Use only facts present in the transcript. Keep actions short and practical.",
        payload.transcript,
        max_tokens=700,
    )
    if generated:
        model_summary = generated.get("summary")
        actions = _clean_list(generated.get("next_actions"), 5)
        if isinstance(model_summary, str) and model_summary.strip() and actions:
            summary = model_summary.strip()[:4000]
            next_actions = actions
            model_points = _clean_list(generated.get("key_points"), 4)
            model_objections = _clean_list(generated.get("objections"), 5)
            if model_points:
                key_points = model_points
            if model_objections:
                objections = model_objections
            source = "rules+llm"
            provider = external_provider
            model_version = None

    return ConversationSummaryResponse(
        summary=summary,
        next_actions=next_actions,
        key_points=key_points,
        objections=objections,
        sentiment=sentiment,
        source=source,
        provider=provider,
        model_version=model_version,
    )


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
