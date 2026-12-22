"""Explainable sales insights built from CRM data.

Every recommendation is computed with simple rules first. An optional LLM can
add a short coaching note, but it never decides the action, so the CRM keeps
working without a model and every recommendation stays auditable.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.access import apply_activity_visibility, apply_owner_scope, visible_owner_ids
from app.models.activity import Activity
from app.models.lead import Lead, LeadStatus
from app.models.opportunity import Opportunity, OpportunityStage
from app.models.user import User
from app.schemas.ai import (
    DealRiskResponse,
    LeadScoreResponse,
    NextBestActionResponse,
    TodayCounts,
    TodayItem,
    TodayResponse,
)
from app.services.ai_provider import generate_text
from app.services.local_models import (
    score_deal_risk_model,
    score_lead_model,
)

OPEN_STAGES = [OpportunityStage.QUALIFICATION, OpportunityStage.PROPOSAL, OpportunityStage.NEGOTIATION]
PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}
CHANNELS = {
    "call": "call",
    "email": "email",
    "meeting": "meeting",
    "whatsapp": "whatsapp",
    "demo": "meeting",
    "task": "task",
    "follow_up": "call",
    "note": "call",
    "attachment": "call",
}


def iso_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    aware = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    return aware.isoformat(timespec="seconds").replace("+00:00", "Z")


def _status_value(value) -> str:
    return value.value if hasattr(value, "value") else str(value)


def scoped_leads(db: Session, user: User):
    return apply_owner_scope(db.query(Lead).filter(Lead.is_archived.is_(False)), Lead.owner_id, db, user)


def scoped_opportunities(db: Session, user: User):
    return apply_owner_scope(db.query(Opportunity), Opportunity.owner_id, db, user)


def visible_activities(db: Session, user: User):
    query = apply_owner_scope(db.query(Activity), Activity.owner_id, db, user)
    return apply_activity_visibility(query, Activity, user)


def last_activity_map(db: Session, user: User, column, ids: list[int]) -> dict[int, datetime]:
    if not ids:
        return {}
    rows = (
        visible_activities(db, user)
        .with_entities(column, func.max(func.coalesce(Activity.interaction_at, Activity.created_at)))
        .filter(column.in_(ids))
        .group_by(column)
        .all()
    )
    return {row[0]: row[1] for row in rows if row[0] is not None and row[1] is not None}


def owner_names(db: Session, deals: list[Opportunity]) -> dict[int, str]:
    ids = [deal.owner_id for deal in deals if deal.owner_id]
    if not ids:
        return {}
    return {row[0]: row[1] for row in db.query(User.id, User.full_name).filter(User.id.in_(ids)).all()}


def _ai_note(system: str, prompt: str) -> tuple[str | None, str | None]:
    text, provider = generate_text(system, prompt, max_tokens=120)
    if not text:
        return None, None
    cleaned = " ".join(text.split())
    return cleaned[:400], provider


def _lead_score_features(lead: Lead, activities: list[Activity], now: datetime) -> dict[str, float]:
    status = _status_value(lead.status)
    latest = max(
        (activity.interaction_at or activity.created_at for activity in activities),
        default=None,
    )
    recent = latest is not None and (now - latest).days <= 14
    return {
        "has_email": float(bool(lead.email)),
        "is_contacted": float(
            status in {LeadStatus.CONTACTED.value, LeadStatus.QUALIFIED.value, LeadStatus.CONVERTED.value}
            or bool(activities)
        ),
        "is_qualified": float(status in {LeadStatus.QUALIFIED.value, LeadStatus.CONVERTED.value}),
        "recent_activity": float(recent),
        "has_activity": float(bool(activities)),
        "activity_depth": min(len(activities), 5) / 5.0,
    }


def score_lead_record(
    db: Session,
    lead: Lead,
    user: User,
    *,
    activities: list[Activity] | None = None,
    now: datetime | None = None,
) -> LeadScoreResponse:
    """Explainable lead score with a real-data-trained local model blend.

    Rules always produce the base score. When the local model artifact is
    present it contributes 20% of the final score and reports its probability
    and version; when it is missing or corrupt the rules score is returned.
    """

    now = now or datetime.utcnow()
    if activities is None:
        activities = visible_activities(db, user).filter(Activity.lead_id == lead.id).all()
    rules_score = 25
    reasons = ["Baseline score for a new prospect"]
    if lead.email:
        rules_score += 15
        reasons.append("Email address is available")
    if lead.phone:
        rules_score += 15
        reasons.append("Phone number is available")
    if lead.source:
        rules_score += 10
        reasons.append("Lead source is recorded")
    status = _status_value(lead.status)
    if status == LeadStatus.CONTACTED.value:
        rules_score += 10
        reasons.append("Initial contact has been made")
    elif status == LeadStatus.QUALIFIED.value:
        rules_score += 30
        reasons.append("Lead has been qualified")
    rules_score = min(rules_score, 100)

    features = _lead_score_features(lead, activities, now)
    model = score_lead_model(features)
    source = "rules"
    provider: str | None = None
    model_version: str | None = None
    model_probability: float | None = None
    score = rules_score
    if model:
        blended = round(0.8 * rules_score + 0.2 * float(model["score"]))
        score = max(0, min(100, blended))
        source = "rules+model"
        provider = str(model["provider"])
        model_version = str(model["model_version"])
        model_probability = round(float(model["probability"]), 4)
        reasons.append(
            f"Local lead model estimates a {int(model['score'])}% fit-to-convert likelihood."
        )

    classification = "hot" if score >= 70 else "warm" if score >= 45 else "cold"
    recommendation = (
        "Contact within 24 hours"
        if classification == "hot"
        else "Schedule a discovery follow-up"
        if classification == "warm"
        else "Enrich contact details before outreach"
    )
    return LeadScoreResponse(
        score=score,
        classification=classification,
        reasons=reasons,
        recommendation=recommendation,
        source=source,
        provider=provider,
        model_version=model_version,
        model_probability=model_probability,
    )


def next_action_for_lead(
    db: Session,
    lead: Lead,
    user: User,
    *,
    now: datetime | None = None,
    with_ai: bool = True,
) -> NextBestActionResponse:
    now = now or datetime.utcnow()
    lead_name = f"{lead.first_name} {lead.last_name}".strip()
    status = _status_value(lead.status)
    activities = (
        visible_activities(db, user)
        .filter(Activity.lead_id == lead.id)
        .order_by(Activity.created_at.desc())
        .all()
    )
    last_activity = max(
        (activity.interaction_at or activity.created_at for activity in activities),
        default=None,
    )
    days_since = max((now - last_activity).days, 0) if last_activity else None
    overdue = next(
        (
            activity
            for activity in activities
            if not activity.is_completed and activity.due_at is not None and activity.due_at < now
        ),
        None,
    )
    upcoming = next(
        (
            activity
            for activity in activities
            if not activity.is_completed and activity.due_at is not None and activity.due_at >= now
        ),
        None,
    )
    reasons: list[str] = []

    if status in {LeadStatus.LOST.value, LeadStatus.CONVERTED.value}:
        action, channel, priority, reason = "No action needed", "none", "low", f"The lead is marked {status}."
        reasons.append(reason)
        due_at = None
    elif overdue is not None:
        overdue_days = max((now - overdue.due_at).days, 0)
        action = "Complete the overdue follow-up"
        channel = CHANNELS.get(_status_value(overdue.type), "call")
        priority = "high"
        reason = f"'{overdue.subject}' is {overdue_days} day(s) overdue."
        reasons.extend([reason, "An open follow-up is already scheduled."])
        due_at = now
    elif last_activity is None and (now - lead.created_at).days >= 2:
        action = "Make first contact"
        channel = "call" if lead.phone else "email" if lead.email else "call"
        priority = "high"
        reason = "No interaction has been logged since this lead was created."
        reasons.extend([reason, "Fresh leads lose value quickly."])
        due_at = now
    elif status == LeadStatus.NEW.value:
        action = "Qualify the lead"
        channel = "call" if lead.phone else "email"
        priority = "medium"
        reason = "The lead is still in the new stage."
        reasons.extend([reason, "Confirm budget, need, and decision maker."])
        due_at = now + timedelta(days=1)
    elif days_since is not None and days_since >= 14:
        action = "Re-engage the lead"
        channel = "call" if lead.phone else "email"
        priority = "high" if status == LeadStatus.QUALIFIED.value else "medium"
        reason = f"No interaction has been logged for {days_since} days."
        reasons.extend([reason, "A short check-in keeps the relationship warm."])
        due_at = now + timedelta(days=1)
    elif status == LeadStatus.CONTACTED.value and upcoming is None:
        action = "Schedule the next follow-up"
        channel = "call"
        priority = "medium"
        reason = "The lead has been contacted, but no next step is scheduled."
        reasons.extend([reason, "Every active lead should have a dated next step."])
        due_at = now + timedelta(days=2)
    elif status == LeadStatus.QUALIFIED.value:
        action = "Confirm budget and decision maker"
        channel = "meeting"
        priority = "medium"
        reason = "The lead is qualified; confirm the buying path before quoting."
        reasons.extend([reason, "Qualified leads convert faster with a clear next meeting."])
        due_at = now + timedelta(days=2)
    else:
        action = "Keep the momentum"
        channel = "call"
        priority = "low"
        reason = "The lead is active and has a recent interaction."
        reasons.append(reason)
        due_at = now + timedelta(days=3)

    note, provider = (None, None)
    if with_ai and action != "No action needed":
        note, provider = _ai_note(
            "You are a concise sales coach. Reply with one short sentence of practical advice. "
            "Do not repeat the action, do not add a greeting, and never invent customer facts.",
            (
                f"Lead: {lead_name}. Status: {status}. Source: {lead.source or 'unknown'}. "
                f"Last interaction: {days_since if days_since is not None else 'never'} day(s) ago. "
                f"Recommended action: {action}. Reason: {reason}."
            ),
        )

    return NextBestActionResponse(
        lead_id=lead.id,
        lead_name=lead_name,
        action=action,
        channel=channel,
        priority=priority,
        reason=reason,
        reasons=reasons,
        suggested_due_at=iso_utc(due_at),
        status=status,
        days_since_activity=days_since,
        source="rules+llm" if note else "rules",
        provider=provider,
        model_version=None,
        ai_note=note,
    )


def _deal_source_group(source: str | None) -> str:
    text = (source or "").strip().lower()
    if not text:
        return "unknown"
    if any(token in text for token in ("tender", "rfp", "government")):
        return "tender"
    if any(token in text for token in ("partner", "customer referral", "existing", "account", "renewal")):
        return "relationship"
    if any(
        token in text
        for token in (
            "inbound",
            "web",
            "campaign",
            "cold",
            "outreach",
            "email",
            "form",
            "media",
            "mail",
            "social",
            "trade show",
            "webinar",
        )
    ):
        return "marketing"
    if any(token in text for token in ("unknown", "other")):
        return "unknown"
    return "other"


def _deal_risk_features(db: Session, deal: Opportunity, user: User) -> dict[str, float]:
    source_group = _deal_source_group(deal.source)
    solution_type = (deal.solution_type or "").strip().lower()
    existing_client = 0.0
    if deal.company_id:
        won_query = db.query(Opportunity.id).filter(
            Opportunity.company_id == deal.company_id,
            Opportunity.id != deal.id,
            Opportunity.stage == OpportunityStage.WON,
        )
        won_query = apply_owner_scope(won_query, Opportunity.owner_id, db, user)
        existing_client = 1.0 if won_query.first() is not None else 0.0
    return {
        "budget_unknown": float(deal.amount is None or float(deal.amount) <= 0),
        "formal_tender": float(
            deal.tender_due_date is not None
            or source_group == "tender"
            or "tender" in (deal.source or "").lower()
            or "rfp" in (deal.source or "").lower()
        ),
        "source_relationship": float(source_group == "relationship"),
        "source_marketing": float(source_group == "marketing"),
        "source_unknown": float(source_group == "unknown"),
        "deal_type_solution": float(solution_type in {"cloud", "software_licensing"}),
        "deal_type_maintenance": float(solution_type in {"managed_services", "maintenance", "support"}),
        "existing_client": existing_client,
    }


def deal_risk_for_opportunity(
    db: Session,
    deal: Opportunity,
    user: User,
    *,
    now: datetime | None = None,
    last_activity: datetime | None = None,
    owner_name: str | None = None,
    with_ai: bool = True,
) -> DealRiskResponse:
    now = now or datetime.utcnow()
    stage = _status_value(deal.stage)
    days_since_update = max((now - deal.updated_at).days, 0)
    reasons: list[str] = []
    score = 0
    risk_features = _deal_risk_features(db, deal, user)

    if stage in {OpportunityStage.WON.value, OpportunityStage.LOST.value}:
        return DealRiskResponse(
            opportunity_id=deal.id,
            name=deal.name,
            amount=float(deal.amount or 0),
            stage=stage,
            owner_name=owner_name,
            risk_level="low",
            risk_score=0,
            reasons=[f"The deal is already {stage}."],
            recommended_action="No action needed",
            days_since_update=days_since_update,
            expected_close_date=iso_utc(deal.expected_close_date),
            link=f"/pipeline?deal={deal.id}",
        )

    if deal.expected_close_date is not None and deal.expected_close_date < now:
        overdue_days = (now - deal.expected_close_date).days
        score += 35
        reasons.append(f"The close date passed {overdue_days} day(s) ago.")
    elif deal.expected_close_date is not None and deal.expected_close_date <= now + timedelta(days=7) and (deal.probability or 0) < 60:
        score += 10
        reasons.append("The close date is within a week and confidence is below 60%.")
    elif deal.expected_close_date is None:
        score += 10
        reasons.append("No expected close date is set.")

    if days_since_update >= 21:
        score += 30
        reasons.append(f"No update for {days_since_update} days.")
    elif days_since_update >= 14:
        score += 20
        reasons.append(f"No update for {days_since_update} days.")

    activity_days: int | None = None
    if last_activity is None:
        score += 25
        reasons.append("No customer interaction is logged for this deal.")
    else:
        activity_days = max((now - last_activity).days, 0)
        if activity_days >= 14:
            score += 20
            reasons.append(f"No customer interaction for {activity_days} days.")
        elif activity_days >= 7:
            score += 10
            reasons.append(f"No customer interaction for {activity_days} days.")

    if deal.amount is None or float(deal.amount) <= 0:
        score += 10
        reasons.append("Deal value is not set.")

    if stage == OpportunityStage.NEGOTIATION.value and (deal.probability or 0) < 50:
        score += 10
        reasons.append("Negotiation confidence is below 50%.")

    # IT distribution signals: renewal urgency, tender deadlines, and margin.
    # These only apply when the corresponding metadata is captured, so general
    # CRM opportunities keep their original scoring behaviour.
    renewal_urgency: str | None = None
    if deal.renewal_date is not None:
        renewal_days = (deal.renewal_date.date() - now.date()).days
        if renewal_days < 0:
            score += 25
            renewal_urgency = "overdue"
            reasons.append(f"The renewal date passed {abs(renewal_days)} day(s) ago and the renewal is still open.")
        elif renewal_days <= 30:
            score += 20
            renewal_urgency = "30"
            reasons.append(f"The renewal is due in {renewal_days} day(s).")
        elif renewal_days <= 90:
            score += 10
            renewal_urgency = "90"
            reasons.append(f"The renewal is due in {renewal_days} day(s).")

    tender_urgency: str | None = None
    if deal.tender_due_date is not None and stage in {
        OpportunityStage.QUALIFICATION.value,
        OpportunityStage.PROPOSAL.value,
        OpportunityStage.NEGOTIATION.value,
    }:
        tender_days = (deal.tender_due_date.date() - now.date()).days
        if tender_days < 0:
            score += 30
            tender_urgency = "overdue"
            reasons.append(f"The tender deadline passed {abs(tender_days)} day(s) ago and the bid is still open.")
        elif tender_days <= 14:
            score += 20
            tender_urgency = "14"
            reasons.append(f"The tender deadline is in {tender_days} day(s).")
        elif tender_days <= 30:
            score += 10
            tender_urgency = "30"
            reasons.append(f"The tender deadline is in {tender_days} day(s).")

    margin: float | None = None
    if deal.gross_margin_percent is not None:
        margin = float(deal.gross_margin_percent)
        if margin < 10:
            score += 10
            reasons.append(f"Gross margin is {margin:.1f}%, below the 10% floor.")
        elif margin < 15:
            score += 5
            reasons.append(f"Gross margin is {margin:.1f}%, close to the 10% floor.")

    if (
        deal.solution_type is not None
        and stage in {OpportunityStage.PROPOSAL.value, OpportunityStage.NEGOTIATION.value}
        and not (deal.quote_reference or "").strip()
    ):
        score += 5
        reasons.append("No quote or SKU reference is recorded for this late-stage solution deal.")

    rules_score = min(score, 100)
    model = score_deal_risk_model(risk_features)
    score = rules_score
    model_provider: str | None = None
    model_version: str | None = None
    model_probability: float | None = None
    if model:
        score = max(0, min(100, round(0.8 * rules_score + 0.2 * float(model["score"]))))
        model_provider = str(model["provider"])
        model_version = str(model["model_version"])
        model_probability = round(float(model["probability"]), 4)
    risk_level = "high" if score >= 55 else "medium" if score >= 25 else "low"

    if risk_level == "low" and not reasons:
        recommended = "Keep the next step booked and log the outcome."
        reasons.append("The deal has recent movement and no blocking signals.")
    elif tender_urgency == "overdue":
        recommended = "Escalate the tender: confirm submission status and mandatory documents today"
    elif tender_urgency in {"14", "30"}:
        recommended = "Complete tender compliance, BOQ, and submission before the deadline"
    elif renewal_urgency == "overdue":
        recommended = "Confirm the renewal order, true-up quantity, and PO with the customer"
    elif renewal_urgency in {"30", "90"}:
        recommended = "Start the renewal conversation and lock the licence or AMC quantity"
    elif margin is not None and margin < 10:
        recommended = "Re-price the deal or request OEM/distributor margin support"
    elif deal.expected_close_date is not None and deal.expected_close_date < now:
        recommended = "Reconfirm the close date or move the stage forward"
    elif last_activity is None or (now - last_activity).days >= 14:
        recommended = "Call the account and book the next step today"
    elif (deal.probability or 0) < 50:
        recommended = "Find the decision maker and confirm budget"
    else:
        recommended = "Log the next step and keep the deal moving"

    if model:
        reasons.append(f"Local risk model estimates a {int(model['score'])}% chance of slippage.")

    note, note_provider = (None, None)
    if with_ai and risk_level != "low":
        note, note_provider = _ai_note(
            "You are a concise sales coach. Reply with one short sentence of practical advice. "
            "Do not repeat the risk, do not add a greeting, and never invent customer facts.",
            (
                f"Deal: {deal.name}. Stage: {stage}. Value: {float(deal.amount or 0):.0f}. "
                f"Risk: {risk_level}. Reasons: {' '.join(reasons)}. "
                f"Recommended action: {recommended}."
            ),
        )

    if note and model:
        source = "rules+model+llm"
    elif note:
        source = "rules+llm"
    elif model:
        source = "rules+model"
    else:
        source = "rules"
    response_provider = note_provider or model_provider

    return DealRiskResponse(
        opportunity_id=deal.id,
        name=deal.name,
        amount=float(deal.amount or 0),
        stage=stage,
        owner_name=owner_name,
        risk_level=risk_level,
        risk_score=score,
        reasons=reasons,
        recommended_action=recommended,
        days_since_update=days_since_update,
        expected_close_date=iso_utc(deal.expected_close_date),
        link=f"/pipeline?deal={deal.id}",
        source=source,
        provider=response_provider,
        ai_note=note,
        model_version=model_version,
        model_probability=model_probability,
    )


def build_today(db: Session, user: User, *, now: datetime | None = None, limit: int = 25) -> TodayResponse:
    now = now or datetime.utcnow()
    owners = visible_owner_ids(db, user)
    items: list[TodayItem] = []

    activity_query = (
        apply_activity_visibility(db.query(Activity), Activity, user)
        .filter(
            Activity.owner_id.in_(owners),
            Activity.is_completed.is_(False),
            Activity.due_at.is_not(None),
            Activity.due_at <= now + timedelta(days=1),
        )
        .order_by(Activity.due_at)
        .limit(20)
    )
    overdue_count = 0
    due_soon_count = 0
    for activity in activity_query.all():
        is_overdue = activity.due_at < now
        if is_overdue:
            overdue_count += 1
        else:
            due_soon_count += 1
        items.append(
            TodayItem(
                key=f"activity-{activity.id}",
                kind="overdue_follow_up" if is_overdue else "due_soon",
                title=("Overdue: " if is_overdue else "Due soon: ") + activity.subject,
                detail=activity.next_action or f"{_status_value(activity.type).replace('_', ' ')} needs attention.",
                priority="high" if is_overdue else "medium",
                link=f"/activities?activity={activity.id}",
                due_at=iso_utc(activity.due_at),
            )
        )

    lead_candidates = (
        scoped_leads(db, user)
        .filter(
            Lead.status.in_([LeadStatus.NEW, LeadStatus.CONTACTED, LeadStatus.QUALIFIED]),
            or_(Lead.created_at <= now - timedelta(days=2), Lead.status != LeadStatus.NEW),
        )
        .order_by(Lead.updated_at.asc())
        .limit(60)
        .all()
    )
    lead_last_activity = last_activity_map(db, user, Activity.lead_id, [lead.id for lead in lead_candidates])
    leads_need_attention = 0
    for lead in lead_candidates:
        last = lead_last_activity.get(lead.id)
        days_since = max((now - last).days, 0) if last else None
        if last is not None and days_since is not None and days_since < 7:
            continue
        insight = next_action_for_lead(db, lead, user, now=now, with_ai=False)
        if insight.priority == "low":
            continue
        leads_need_attention += 1
        detail = insight.reason
        if insight.days_since_activity is not None:
            detail = f"{detail} Last interaction {insight.days_since_activity} day(s) ago."
        else:
            detail = f"{detail} No interaction logged yet."
        items.append(
            TodayItem(
                key=f"lead-{lead.id}",
                kind="lead_follow_up",
                title=insight.action,
                detail=f"{insight.lead_name} · {detail}",
                priority=insight.priority,
                link=f"/leads/{lead.id}",
                due_at=insight.suggested_due_at,
            )
        )
        if leads_need_attention >= 10:
            break

    deals = (
        scoped_opportunities(db, user)
        .filter(Opportunity.stage.in_(OPEN_STAGES))
        .order_by(Opportunity.amount.desc())
        .limit(80)
        .all()
    )
    deal_last_activity = last_activity_map(db, user, Activity.opportunity_id, [deal.id for deal in deals])
    names = owner_names(db, deals)
    at_risk_count = 0
    model_provider: str | None = None
    model_version: str | None = None
    for deal in deals:
        risk = deal_risk_for_opportunity(
            db,
            deal,
            user,
            now=now,
            last_activity=deal_last_activity.get(deal.id),
            owner_name=names.get(deal.owner_id),
            with_ai=False,
        )
        if risk.model_version and risk.provider:
            model_provider = model_provider or risk.provider
            model_version = model_version or risk.model_version
        if risk.risk_level not in {"high", "medium"}:
            continue
        at_risk_count += 1
        items.append(
            TodayItem(
                key=f"deal-{deal.id}",
                kind="deal_risk",
                title=f"{'At risk' if risk.risk_level == 'high' else 'Watch'}: {deal.name}",
                detail=f"{risk.recommended_action}. {risk.reasons[0] if risk.reasons else ''}".strip(),
                priority="high" if risk.risk_level == "high" else "medium",
                link=risk.link,
                due_at=risk.expected_close_date,
            )
        )
        if at_risk_count >= 8:
            break

    items.sort(key=lambda item: (PRIORITY_ORDER.get(item.priority, 3), item.due_at or "9999"))
    return TodayResponse(
        role=user.role,
        role_label=user.role_label,
        date=now.date().isoformat(),
        counts=TodayCounts(
            overdue=overdue_count,
            due_soon=due_soon_count,
            at_risk_deals=at_risk_count,
            leads_need_attention=leads_need_attention,
        ),
        items=items[:limit],
        source="rules+model" if model_version else "rules",
        provider=model_provider,
        model_version=model_version,
    )


def deal_risks(db: Session, user: User, *, limit: int = 20, now: datetime | None = None) -> list[DealRiskResponse]:
    now = now or datetime.utcnow()
    deals = (
        scoped_opportunities(db, user)
        .filter(Opportunity.stage.in_(OPEN_STAGES))
        .order_by(Opportunity.amount.desc())
        .limit(200)
        .all()
    )
    last_activity = last_activity_map(db, user, Activity.opportunity_id, [deal.id for deal in deals])
    names = owner_names(db, deals)
    results = [
        deal_risk_for_opportunity(
            db,
            deal,
            user,
            now=now,
            last_activity=last_activity.get(deal.id),
            owner_name=names.get(deal.owner_id),
            with_ai=False,
        )
        for deal in deals
    ]
    results = [item for item in results if item.risk_level in {"high", "medium"}]
    results.sort(key=lambda item: item.risk_score, reverse=True)
    return results[:limit]
