from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.access import apply_activity_visibility, apply_owner_scope
from app.core.config import get_settings
from app.models.activity import Activity, ActivityType
from app.models.lead import Lead, LeadStatus
from app.models.opportunity import Opportunity, OpportunityStage
from app.models.user import User
from app.services.analytics import (
    lead_funnel,
    money,
    scoped_activities,
    scoped_leads,
    scoped_opportunities,
    stalled_deals,
    team_members,
)

PERIODS = ("weekly", "monthly", "quarterly")
TARGET_FACTOR = {"weekly": 12 / 52, "monthly": 1.0, "quarterly": 3.0}


def period_bounds(period: str, now: datetime | None = None) -> tuple[datetime, datetime]:
    now = now or datetime.utcnow()
    if period == "weekly":
        return now - timedelta(days=7), now
    if period == "monthly":
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0), now
    if period == "quarterly":
        quarter_month = ((now.month - 1) // 3) * 3 + 1
        return now.replace(month=quarter_month, day=1, hour=0, minute=0, second=0, microsecond=0), now
    raise ValueError("Unsupported report period")


def period_label(period: str, start: datetime, end: datetime) -> str:
    return f"{period.capitalize()} report · {start:%d %b %Y} – {end:%d %b %Y}"


def _metric(key: str, label: str, value: float | int | str, fmt: str = "number", hint: str | None = None) -> dict[str, Any]:
    return {"key": key, "label": label, "value": value, "format": fmt, "hint": hint}


def _owner_names(db: Session, ids: set[int]) -> dict[int, str]:
    if not ids:
        return {}
    return {row[0]: row[1] for row in db.query(User.id, User.full_name).filter(User.id.in_(ids)).all()}


def _agent_rows(db: Session, user: User, start: datetime, end: datetime) -> list[dict[str, Any]]:
    members = team_members(db, user)
    member_ids = [member.id for member in members]
    if not member_ids:
        return []

    lead_counts = dict(
        db.query(Lead.owner_id, func.count(Lead.id))
        .filter(Lead.owner_id.in_(member_ids), Lead.created_at >= start, Lead.is_archived.is_(False))
        .group_by(Lead.owner_id)
        .all()
    )
    activity_query = apply_activity_visibility(
        db.query(Activity.owner_id, func.count(Activity.id)).filter(
            Activity.owner_id.in_(member_ids),
            Activity.is_completed.is_(True),
            Activity.completed_at >= start,
        ),
        Activity,
        user,
    )
    activity_counts = dict(activity_query.group_by(Activity.owner_id).all())
    won_rows = (
        db.query(Opportunity.owner_id, func.count(Opportunity.id), func.coalesce(func.sum(Opportunity.amount), 0))
        .filter(Opportunity.owner_id.in_(member_ids), Opportunity.stage == OpportunityStage.WON, Opportunity.updated_at >= start)
        .group_by(Opportunity.owner_id)
        .all()
    )
    lost_counts = dict(
        db.query(Opportunity.owner_id, func.count(Opportunity.id))
        .filter(Opportunity.owner_id.in_(member_ids), Opportunity.stage == OpportunityStage.LOST, Opportunity.updated_at >= start)
        .group_by(Opportunity.owner_id)
        .all()
    )
    won = {row[0]: {"count": row[1], "revenue": money(row[2])} for row in won_rows}

    rows: list[dict[str, Any]] = []
    for member in members:
        won_deals = won.get(member.id, {}).get("count", 0)
        lost_deals = lost_counts.get(member.id, 0)
        decided = won_deals + lost_deals
        rows.append(
            {
                "user_id": member.id,
                "name": member.full_name,
                "leads_created": lead_counts.get(member.id, 0),
                "activities_completed": activity_counts.get(member.id, 0),
                "won_deals": won_deals,
                "lost_deals": lost_deals,
                "won_revenue": round(won.get(member.id, {}).get("revenue", 0), 2),
                "win_rate": round(won_deals / decided * 100, 1) if decided else 0.0,
            }
        )
    rows.sort(key=lambda row: row["won_revenue"], reverse=True)
    return rows


def _source_rows(db: Session, user: User, start: datetime) -> list[dict[str, Any]]:
    lead_counts = dict(
        apply_owner_scope(db.query(Lead.source, func.count(Lead.id)).filter(Lead.created_at >= start, Lead.is_archived.is_(False)), Lead.owner_id, db, user)
        .group_by(Lead.source)
        .all()
    )
    won_rows = (
        apply_owner_scope(
            db.query(Opportunity.source, func.count(Opportunity.id), func.coalesce(func.sum(Opportunity.amount), 0)).filter(
                Opportunity.stage == OpportunityStage.WON,
                Opportunity.updated_at >= start,
            ),
            Opportunity.owner_id,
            db,
            user,
        )
        .group_by(Opportunity.source)
        .all()
    )
    sources = {source or "Unattributed" for source in lead_counts} | {row[0] or "Unattributed" for row in won_rows}
    won = {row[0] or "Unattributed": {"deals": row[1], "revenue": money(row[2])} for row in won_rows}
    rows = [
        {
            "source": source,
            "leads": lead_counts.get(source, 0) if source != "Unattributed" else lead_counts.get(None, 0),
            "won_deals": won.get(source, {}).get("deals", 0),
            "won_revenue": round(won.get(source, {}).get("revenue", 0), 2),
        }
        for source in sources
    ]
    rows.sort(key=lambda row: (row["won_revenue"], row["leads"]), reverse=True)
    return rows


def _lost_reasons(db: Session, user: User, start: datetime) -> list[dict[str, Any]]:
    rows = (
        apply_owner_scope(
            db.query(Opportunity).filter(Opportunity.stage == OpportunityStage.LOST, Opportunity.updated_at >= start),
            Opportunity.owner_id,
            db,
            user,
        )
        .all()
    )
    grouped: dict[str, dict[str, float]] = defaultdict(lambda: {"deals": 0, "value": 0.0})
    for opportunity in rows:
        reason = opportunity.lost_reason or "Not recorded"
        grouped[reason]["deals"] += 1
        grouped[reason]["value"] += money(opportunity.amount)
    result = [{"reason": reason, "deals": int(data["deals"]), "value": round(data["value"], 2)} for reason, data in grouped.items()]
    result.sort(key=lambda row: (row["deals"], row["value"]), reverse=True)
    return result


def _risks(db: Session, user: User) -> list[dict[str, Any]]:
    risks: list[dict[str, Any]] = []
    now = datetime.utcnow()
    for deal in stalled_deals(db, user, limit=5):
        risks.append(
            {
                "kind": "stalled_deal",
                "title": f"Stalled deal: {deal['name']}",
                "detail": f"{deal['days_since_update']} days without movement · {deal['stage']}",
                "owner": deal["owner"],
                "link": deal["link"],
            }
        )
    overdue = (
        scoped_activities(db, user)
        .filter(Activity.is_completed.is_(False), Activity.due_at.is_not(None), Activity.due_at < now)
        .order_by(Activity.due_at)
        .limit(5)
        .all()
    )
    names = _owner_names(db, {activity.owner_id for activity in overdue})
    for activity in overdue:
        risks.append(
            {
                "kind": "overdue_follow_up",
                "title": f"Overdue follow-up: {activity.subject}",
                "detail": f"Due {activity.due_at:%d %b %Y %H:%M}",
                "owner": names.get(activity.owner_id),
                "link": f"/activities?activity={activity.id}",
            }
        )
    return risks


def _recommendations(metrics: dict[str, Any], agents: list[dict[str, Any]], sources: list[dict[str, Any]], lost_reasons: list[dict[str, Any]], risks: list[dict[str, Any]]) -> list[str]:
    recommendations: list[str] = []
    if metrics["won_deals"] + metrics["lost_deals"] == 0:
        recommendations.append("No closed deals in this period. Prioritise advancing qualified opportunities and confirm close dates.")
    if metrics["win_rate"] < 30 and metrics["won_deals"] + metrics["lost_deals"] > 0:
        recommendations.append(f"Win rate is {metrics['win_rate']}%. Review qualification criteria and proposal quality before forecasting.")
    if metrics["follow_ups_missed"]:
        recommendations.append(f"{metrics['follow_ups_missed']} follow-ups were missed. Clear overdue tasks daily to protect conversion.")
    if metrics["attainment"] < 100:
        recommendations.append(f"Revenue is at {metrics['attainment']}% of target. Focus the team on the highest-probability late-stage deals.")
    if lost_reasons:
        top = lost_reasons[0]
        recommendations.append(f"Most lost deals cite “{top['reason']}” ({top['deals']} deals). Address this objection earlier in discovery.")
    if sources:
        top_source = next((row for row in sources if row["won_revenue"] > 0), None)
        if top_source:
            recommendations.append(f"“{top_source['source']}” produced the most won revenue. Increase qualified volume from this source.")
    if risks:
        stalled = sum(1 for risk in risks if risk["kind"] == "stalled_deal")
        if stalled:
            recommendations.append(f"{stalled} high-value deals are stalled. Schedule manager deal reviews this week.")
    if agents:
        leader = agents[0]
        if leader["won_revenue"] > 0:
            recommendations.append(f"{leader['name']} leads the leaderboard. Capture their approach in a short team playbook.")
        quiet = [agent for agent in agents if agent["activities_completed"] == 0]
        if quiet:
            recommendations.append(f"{len(quiet)} team member(s) logged no completed activity. Check workload and coaching needs.")
    if not recommendations:
        recommendations.append("Performance is steady. Keep follow-up discipline and review the pipeline for next week's priorities.")
    return recommendations


def build_report_payload(db: Session, user: User, period: str, now: datetime | None = None) -> dict[str, Any]:
    start, end = period_bounds(period, now)
    leads = scoped_leads(db, user)
    opportunities = scoped_opportunities(db, user)
    activities = scoped_activities(db, user)
    now = now or datetime.utcnow()

    won_query = opportunities.filter(Opportunity.stage == OpportunityStage.WON, Opportunity.updated_at >= start)
    lost_query = opportunities.filter(Opportunity.stage == OpportunityStage.LOST, Opportunity.updated_at >= start)
    won_deals = won_query.count()
    lost_deals = lost_query.count()
    won_revenue = money(won_query.with_entities(func.coalesce(func.sum(Opportunity.amount), 0)).scalar())
    lost_revenue = money(lost_query.with_entities(func.coalesce(func.sum(Opportunity.amount), 0)).scalar())
    pipeline_created = money(
        opportunities.filter(Opportunity.created_at >= start)
        .with_entities(func.coalesce(func.sum(Opportunity.amount), 0))
        .scalar()
    )
    decided = won_deals + lost_deals
    win_rate = round(won_deals / decided * 100, 1) if decided else 0.0
    avg_deal_size = round(won_revenue / won_deals, 2) if won_deals else 0.0
    won_rows = won_query.all()
    cycle_days = [max(0, (opportunity.updated_at - opportunity.created_at).days) for opportunity in won_rows]
    avg_cycle_days = round(sum(cycle_days) / len(cycle_days), 1) if cycle_days else 0.0

    follow_ups_missed = activities.filter(
        Activity.is_completed.is_(False),
        Activity.due_at.is_not(None),
        Activity.due_at >= start,
        Activity.due_at < now,
    ).count()
    overdue_total = activities.filter(Activity.is_completed.is_(False), Activity.due_at.is_not(None), Activity.due_at < now).count()
    meetings_completed = activities.filter(Activity.type == ActivityType.MEETING, Activity.is_completed.is_(True), Activity.completed_at >= start).count()
    follow_ups_completed = activities.filter(
        Activity.type.in_([ActivityType.FOLLOW_UP, ActivityType.TASK]),
        Activity.is_completed.is_(True),
        Activity.completed_at >= start,
    ).count()
    target = round(get_settings().monthly_revenue_target * TARGET_FACTOR[period], 2)
    attainment = round(won_revenue / target * 100, 1) if target else 0.0

    metrics = {
        "leads_created": leads.filter(Lead.created_at >= start).count(),
        "leads_contacted": leads.filter(Lead.updated_at >= start, Lead.status.in_([LeadStatus.CONTACTED, LeadStatus.QUALIFIED, LeadStatus.CONVERTED])).count(),
        "meetings_completed": meetings_completed,
        "follow_ups_completed": follow_ups_completed,
        "follow_ups_missed": follow_ups_missed,
        "overdue_follow_ups": overdue_total,
        "new_opportunities": opportunities.filter(Opportunity.created_at >= start).count(),
        "pipeline_created": pipeline_created,
        "won_deals": won_deals,
        "lost_deals": lost_deals,
        "won_revenue": round(won_revenue, 2),
        "lost_revenue": round(lost_revenue, 2),
        "win_rate": win_rate,
        "avg_deal_size": avg_deal_size,
        "avg_cycle_days": avg_cycle_days,
        "revenue_target": target,
        "attainment": attainment,
    }

    agents = _agent_rows(db, user, start, end)
    sources = _source_rows(db, user, start)
    lost_reasons = _lost_reasons(db, user, start)
    risks = _risks(db, user)

    return {
        "period": period,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "generated_at": datetime.utcnow().isoformat(),
        "scope": {"role": user.role, "user_id": user.id, "user_name": user.full_name},
        "metrics": metrics,
        "funnel": [stage.model_dump() for stage in lead_funnel(db, user)],
        "agents": agents,
        "sources": sources,
        "lost_reasons": lost_reasons,
        "risks": risks,
        "recommendations": _recommendations(metrics, agents, sources, lost_reasons, risks),
    }


def report_title(period: str, start: datetime, end: datetime) -> str:
    return period_label(period, start, end)


def report_csv(payload: dict[str, Any]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Section", "Key", "Value"])
    writer.writerow(["Meta", "period", payload["period"]])
    writer.writerow(["Meta", "period_start", payload["period_start"]])
    writer.writerow(["Meta", "period_end", payload["period_end"]])
    for key, value in payload["metrics"].items():
        writer.writerow(["Metrics", key, value])
    for stage in payload["funnel"]:
        writer.writerow(["Funnel", stage["label"], stage["count"]])
    for agent in payload["agents"]:
        writer.writerow(["Agents", agent["name"], f"leads={agent['leads_created']} activities={agent['activities_completed']} won={agent['won_deals']} lost={agent['lost_deals']} revenue={agent['won_revenue']} win_rate={agent['win_rate']}"])
    for source in payload["sources"]:
        writer.writerow(["Sources", source["source"], f"leads={source['leads']} won={source['won_deals']} revenue={source['won_revenue']}"])
    for reason in payload["lost_reasons"]:
        writer.writerow(["Lost reasons", reason["reason"], f"deals={reason['deals']} value={reason['value']}"])
    for risk in payload["risks"]:
        writer.writerow(["Risks", risk["kind"], f"{risk['title']} ({risk.get('owner') or 'Unassigned'})"])
    for recommendation in payload["recommendations"]:
        writer.writerow(["Recommendations", "", recommendation])
    return buffer.getvalue()
