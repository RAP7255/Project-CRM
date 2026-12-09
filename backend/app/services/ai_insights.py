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
    NextBestActionResponse,
    TodayCounts,
    TodayItem,
    TodayResponse,
)
from app.services.ai_provider import generate_text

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
    return apply_activity_visibility(db.query(Activity), Activity, user)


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
        ai_note=note,
    )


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

    score = min(score, 100)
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

    note, provider = (None, None)
    if with_ai and risk_level != "low":
        note, provider = _ai_note(
            "You are a concise sales coach. Reply with one short sentence of practical advice. "
            "Do not repeat the risk, do not add a greeting, and never invent customer facts.",
            (
                f"Deal: {deal.name}. Stage: {stage}. Value: {float(deal.amount or 0):.0f}. "
                f"Risk: {risk_level}. Reasons: {' '.join(reasons)}. "
                f"Recommended action: {recommended}."
            ),
        )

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
        source="rules+llm" if note else "rules",
        provider=provider,
        ai_note=note,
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
