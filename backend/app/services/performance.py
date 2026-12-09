"""Personal performance for sales agents and managers.

Everything here is computed from the signed-in user's own records. A manager
can still use the team cockpit for a shared view; this page answers "how am I
doing?" without exposing anyone else's private notes.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.activity import Activity, ActivityType
from app.models.lead import Lead, LeadStatus
from app.models.opportunity import Opportunity, OpportunityStage
from app.models.user import User
from app.schemas.dashboard import AlertItem, ChartPoint, ChartSeries, DashboardCard, FunnelStage
from app.schemas.performance import MyPerformance, PerformanceWin

OPEN_STAGES = [OpportunityStage.QUALIFICATION, OpportunityStage.PROPOSAL, OpportunityStage.NEGOTIATION]
MONTHS = 6


def money(value) -> float:
    return float(value or 0)


def month_start(value: datetime) -> datetime:
    return datetime(value.year, value.month, 1)


def previous_months(now: datetime, count: int = MONTHS) -> list[tuple[int, int]]:
    keys: list[tuple[int, int]] = []
    year, month = now.year, now.month
    for _ in range(count):
        keys.append((year, month))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    return list(reversed(keys))


def activity_streak(db: Session, user_id: int, now: datetime) -> int:
    rows = (
        db.query(Activity.created_at)
        .filter(Activity.owner_id == user_id, Activity.created_at >= now - timedelta(days=90))
        .all()
    )
    days = {row[0].date() for row in rows if row[0]}
    today = now.date()
    if today in days:
        cursor = today
    elif today - timedelta(days=1) in days:
        cursor = today - timedelta(days=1)
    else:
        return 0
    streak = 0
    while cursor in days and streak < 365:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def revenue_trend(db: Session, user_id: int, now: datetime) -> ChartSeries:
    keys = previous_months(now)
    start = datetime(keys[0][0], keys[0][1], 1)
    rows = (
        db.query(Opportunity)
        .filter(
            Opportunity.owner_id == user_id,
            Opportunity.stage == OpportunityStage.WON,
            Opportunity.updated_at >= start,
        )
        .all()
    )
    revenue: dict[tuple[int, int], float] = defaultdict(float)
    counts: dict[tuple[int, int], int] = defaultdict(int)
    for opportunity in rows:
        key = (opportunity.updated_at.year, opportunity.updated_at.month)
        revenue[key] += money(opportunity.amount)
        counts[key] += 1
    return ChartSeries(
        key="my_revenue",
        label="Your won revenue by month",
        kind="bar",
        points=[
            ChartPoint(
                label=datetime(year, month, 1).strftime("%b %Y"),
                value=round(revenue[(year, month)], 2),
                secondary=counts[(year, month)],
            )
            for year, month in keys
        ],
    )


def build_my_performance(db: Session, user: User) -> MyPerformance:
    now = datetime.utcnow()
    start = month_start(now)
    leads = db.query(Lead).filter(Lead.owner_id == user.id, Lead.is_archived.is_(False))
    opportunities = db.query(Opportunity).filter(Opportunity.owner_id == user.id)
    activities = db.query(Activity).filter(Activity.owner_id == user.id)
    open_deals = opportunities.filter(Opportunity.stage.in_(OPEN_STAGES))
    won = opportunities.filter(Opportunity.stage == OpportunityStage.WON)
    lost = opportunities.filter(Opportunity.stage == OpportunityStage.LOST)

    won_count = won.count()
    lost_count = lost.count()
    win_rate = round(won_count / (won_count + lost_count) * 100, 1) if won_count + lost_count else 0
    won_revenue = money(won.with_entities(func.coalesce(func.sum(Opportunity.amount), 0)).scalar())
    open_pipeline = money(open_deals.with_entities(func.coalesce(func.sum(Opportunity.amount), 0)).scalar())
    weighted = money(
        open_deals.with_entities(
            func.coalesce(func.sum(Opportunity.amount * Opportunity.probability / 100), 0)
        ).scalar()
    )
    won_mtd = won.filter(Opportunity.updated_at >= start).count()
    revenue_mtd = money(
        won.filter(Opportunity.updated_at >= start)
        .with_entities(func.coalesce(func.sum(Opportunity.amount), 0))
        .scalar()
    )
    activities_mtd = activities.filter(Activity.created_at >= start).count()
    overdue = activities.filter(
        Activity.is_completed.is_(False),
        Activity.due_at.is_not(None),
        Activity.due_at < now,
    ).count()
    tasks_completed_mtd = activities.filter(
        Activity.type == ActivityType.TASK,
        Activity.is_completed.is_(True),
        Activity.completed_at.is_not(None),
        Activity.completed_at >= start,
    ).count()
    activities_last_7d = activities.filter(Activity.created_at >= now - timedelta(days=7)).count()
    streak = activity_streak(db, user.id, now)
    renewal_soon = opportunities.filter(
        Opportunity.renewal_date.is_not(None),
        Opportunity.renewal_date >= now,
        Opportunity.renewal_date <= now + timedelta(days=30),
        Opportunity.stage != OpportunityStage.LOST,
    ).all()
    tender_soon = open_deals.filter(
        Opportunity.tender_due_date.is_not(None),
        Opportunity.tender_due_date >= now,
        Opportunity.tender_due_date <= now + timedelta(days=14),
    ).all()

    average_deal = round(won_revenue / won_count, 2) if won_count else 0
    metrics = [
        DashboardCard(key="leads", label="Active leads", value=leads.count(), tone="indigo"),
        DashboardCard(key="activities", label="Interactions this month", value=activities_mtd, tone="sky"),
        DashboardCard(
            key="won_mtd",
            label="Won this month",
            value=revenue_mtd,
            format="currency",
            hint=f"{won_mtd} deal{'s' if won_mtd != 1 else ''}",
            tone="emerald",
        ),
        DashboardCard(key="pipeline", label="Open pipeline", value=round(open_pipeline, 2), format="currency", tone="violet"),
        DashboardCard(key="forecast", label="Weighted forecast", value=round(weighted, 2), format="currency", tone="indigo"),
        DashboardCard(key="win_rate", label="Win rate", value=win_rate, format="percent", tone="amber"),
        DashboardCard(key="avg_deal", label="Average deal", value=average_deal, format="currency", tone="sky"),
        DashboardCard(key="overdue", label="Overdue follow-ups", value=overdue, tone="rose"),
        DashboardCard(key="renewals_30d", label="Renewals due (30d)", value=len(renewal_soon), tone="amber"),
        DashboardCard(key="tenders_14d", label="Tenders due (14d)", value=len(tender_soon), tone="rose"),
    ]

    mix_definitions = [
        (ActivityType.CALL, "Calls"),
        (ActivityType.MEETING, "Meetings"),
        (ActivityType.NOTE, "Notes"),
        (ActivityType.TASK, "Tasks"),
        (ActivityType.FOLLOW_UP, "Follow-ups"),
        (ActivityType.DEMO, "Demos"),
        (ActivityType.EMAIL, "Emails"),
    ]
    activity_mix = [
        FunnelStage(
            key=activity_type.value,
            label=label,
            count=activities.filter(Activity.type == activity_type, Activity.created_at >= start).count(),
        )
        for activity_type, label in mix_definitions
    ]

    stage_definitions = [
        (OpportunityStage.QUALIFICATION, "Qualification"),
        (OpportunityStage.PROPOSAL, "Proposal"),
        (OpportunityStage.NEGOTIATION, "Negotiation"),
        (OpportunityStage.WON, "Won"),
        (OpportunityStage.LOST, "Lost"),
    ]
    pipeline = [
        FunnelStage(
            key=stage.value,
            label=label,
            count=opportunities.filter(Opportunity.stage == stage).count(),
            value=round(
                money(
                    opportunities.filter(Opportunity.stage == stage)
                    .with_entities(func.coalesce(func.sum(Opportunity.amount), 0))
                    .scalar()
                ),
                2,
            ),
        )
        for stage, label in stage_definitions
    ]

    focus: list[AlertItem] = []
    if overdue:
        focus.append(
            AlertItem(
                key="overdue",
                title=f"{overdue} follow-up{'s' if overdue != 1 else ''} overdue",
                detail="Clear these before new work so nothing slips.",
                severity="warning",
                link="/activities",
            )
        )
    for deal in renewal_soon[:2]:
        focus.append(
            AlertItem(
                key=f"renewal-{deal.id}",
                title=f"Renewal due {deal.renewal_date:%d %b}: {deal.name}",
                detail="Confirm the true-up quantity, PO, and renewal order.",
                severity="warning",
                link=f"/pipeline?deal={deal.id}",
            )
        )
    for deal in tender_soon[:2]:
        focus.append(
            AlertItem(
                key=f"tender-{deal.id}",
                title=f"Tender deadline {deal.tender_due_date:%d %b}: {deal.name}",
                detail="Check compliance documents, BOQ, and OEM authorisation.",
                severity="warning",
                link=f"/pipeline?deal={deal.id}",
            )
        )
    stale_deals = (
        open_deals.filter(Opportunity.updated_at < now - timedelta(days=14))
        .order_by(Opportunity.amount.desc())
        .limit(3)
        .all()
    )
    for deal in stale_deals:
        focus.append(
            AlertItem(
                key=f"stale-{deal.id}",
                title=f"Re-engage {deal.name}",
                detail=f"{money(deal.amount):,.0f} · no movement for 14+ days",
                severity="warning",
                link=f"/pipeline?deal={deal.id}",
            )
        )
    quiet_leads = leads.filter(
        Lead.status.in_([LeadStatus.NEW, LeadStatus.CONTACTED]),
        Lead.updated_at < now - timedelta(days=7),
    ).count()
    if quiet_leads:
        focus.append(
            AlertItem(
                key="quiet-leads",
                title=f"{quiet_leads} lead{'s' if quiet_leads != 1 else ''} waiting for a first or next contact",
                detail="Open the lead list and sort by the oldest update.",
                severity="info",
                link="/",
            )
        )
    if not activities.filter(Activity.created_at >= now - timedelta(days=1)).count():
        focus.append(
            AlertItem(
                key="no-activity-today",
                title="No interaction logged in the last 24 hours",
                detail="A short call note keeps the pipeline and your streak moving.",
                severity="info",
                link="/",
            )
        )
    if not focus:
        focus.append(
            AlertItem(
                key="on-track",
                title="You are on track",
                detail="No overdue follow-ups or stalled deals. Keep the momentum going.",
                severity="success",
                link="/today",
            )
        )

    momentum = 45 + min(25, activities_last_7d * 2) + min(15, streak * 3) + (10 if won_mtd else 0) - min(30, overdue * 6)
    momentum = max(0, min(100, momentum))
    momentum_label = (
        "On fire" if momentum >= 80 else "Strong" if momentum >= 60 else "Steady" if momentum >= 40 else "Needs attention"
    )

    recent_wins = (
        won.filter(Opportunity.updated_at >= now - timedelta(days=30))
        .order_by(Opportunity.updated_at.desc())
        .limit(6)
        .all()
    )

    return MyPerformance(
        as_of=now,
        month_label=now.strftime("%B %Y"),
        metrics=metrics,
        revenue_trend=revenue_trend(db, user.id, now),
        activity_mix=activity_mix,
        pipeline=pipeline,
        streak_days=streak,
        momentum=momentum,
        momentum_label=momentum_label,
        focus=focus[:5],
        recent_wins=[
            PerformanceWin(
                id=deal.id,
                name=deal.name,
                amount=money(deal.amount),
                won_at=deal.updated_at,
            )
            for deal in recent_wins
        ],
    )
