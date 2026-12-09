"""Manager cockpit: forecast, workload, pipeline hygiene, and coaching signals.

Everything in this service is scoped through the shared access helpers, so a
manager sees the same records as the rest of the CRM. Private notes are never
read here.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.access import apply_activity_visibility, visible_owner_ids
from app.models.activity import Activity
from app.models.lead import Lead
from app.models.opportunity import Opportunity, OpportunityStage
from app.models.user import User, UserRole
from app.schemas.cockpit import (
    CoachingItem,
    CockpitMetric,
    CockpitResponse,
    ForecastBucket,
    HygieneItem,
    TeamLoadRow,
    WinItem,
)
from app.services.ai_insights import deal_risks, iso_utc
from app.services.it_pipeline import it_pipeline_metrics

OPEN_STAGES = [
    OpportunityStage.QUALIFICATION,
    OpportunityStage.PROPOSAL,
    OpportunityStage.NEGOTIATION,
]
CLOSED_STAGES = [OpportunityStage.WON, OpportunityStage.LOST]


def money(value) -> float:
    return float(value or 0)


def _overdue_activity_query(db: Session, user: User, owners: list[int], now: datetime):
    query = db.query(Activity).filter(
        Activity.owner_id.in_(owners),
        Activity.is_completed.is_(False),
        Activity.due_at.is_not(None),
        Activity.due_at < now,
    )
    return apply_activity_visibility(query, Activity, user)


def _last_activity_by_owner(db: Session, user: User, owners: list[int]) -> dict[int, datetime]:
    if not owners:
        return {}
    query = apply_activity_visibility(
        db.query(
            Activity.owner_id,
            func.max(func.coalesce(Activity.interaction_at, Activity.created_at)),
        ).filter(Activity.owner_id.in_(owners)),
        Activity,
        user,
    )
    return {row[0]: row[1] for row in query.group_by(Activity.owner_id).all() if row[0] is not None}


def build_cockpit(db: Session, user: User, *, now: datetime | None = None) -> CockpitResponse:
    now = now or datetime.utcnow()
    owners = visible_owner_ids(db, user)
    members = (
        db.query(User)
        .filter(
            User.id.in_(owners),
            User.is_active.is_(True),
            User.role.in_(UserRole.BUSINESS_ROLES),
        )
        .order_by(User.full_name)
        .all()
        if owners
        else []
    )

    open_deals = (
        db.query(Opportunity)
        .filter(Opportunity.owner_id.in_(owners), Opportunity.stage.in_(OPEN_STAGES))
        .all()
        if owners
        else []
    )
    closed_deals = (
        db.query(Opportunity)
        .filter(Opportunity.owner_id.in_(owners), Opportunity.stage.in_(CLOSED_STAGES))
        .all()
        if owners
        else []
    )

    open_pipeline = sum(money(deal.amount) for deal in open_deals)
    weighted_forecast = sum(
        money(deal.amount) * (deal.probability or 0) / 100 for deal in open_deals
    )
    won_count = sum(1 for deal in closed_deals if deal.stage == OpportunityStage.WON)
    win_rate = round(won_count / len(closed_deals) * 100, 1) if closed_deals else 0

    overdue_count = _overdue_activity_query(db, user, owners, now).count() if owners else 0

    hygiene = [
        HygieneItem(
            opportunity_id=risk.opportunity_id,
            name=risk.name,
            owner=risk.owner_name,
            amount=risk.amount,
            risk_level=risk.risk_level,
            risk_score=risk.risk_score,
            reasons=risk.reasons,
            recommended_action=risk.recommended_action,
            link=risk.link,
        )
        for risk in deal_risks(db, user, limit=12, now=now)
    ]
    at_risk_count = sum(1 for item in hygiene if item.risk_level == "high")
    it_metrics = it_pipeline_metrics(db, user, now=now)

    metrics = [
        CockpitMetric(
            key="team_size",
            label="Team members",
            value=len(members),
            tone="indigo",
        ),
        CockpitMetric(
            key="pipeline",
            label="Open pipeline",
            value=round(open_pipeline, 2),
            format="currency",
            tone="sky",
        ),
        CockpitMetric(
            key="forecast",
            label="Weighted forecast",
            value=round(weighted_forecast, 2),
            format="currency",
            tone="indigo",
        ),
        CockpitMetric(
            key="overdue",
            label="Overdue follow-ups",
            value=overdue_count,
            tone="rose",
            hint="Across the visible team",
        ),
        CockpitMetric(
            key="at_risk",
            label="High-risk deals",
            value=at_risk_count,
            tone="amber",
        ),
        CockpitMetric(
            key="win_rate",
            label="Win rate",
            value=win_rate,
            format="percent",
            tone="emerald",
        ),
        CockpitMetric(
            key="renewals_due",
            label="Renewals due (90d)",
            value=it_metrics["renewals_due_90d"],
            tone="amber",
            hint=f"{it_metrics['renewals_overdue']} overdue",
        ),
        CockpitMetric(
            key="tenders_due",
            label="Tender deadlines (30d)",
            value=it_metrics["tenders_due_30d"],
            tone="rose",
            hint=f"{it_metrics['tenders_overdue']} overdue",
        ),
        CockpitMetric(
            key="gross_margin",
            label="Average gross margin",
            value=it_metrics["avg_gross_margin"],
            format="percent",
            tone="emerald",
            hint=f"{it_metrics['low_margin_deals']} deal(s) below 10%",
        ),
    ]

    forecast = [
        ForecastBucket(
            key="commit",
            label="Commit",
            value=round(
                sum(money(deal.amount) for deal in open_deals if (deal.probability or 0) >= 70),
                2,
            ),
            count=sum(1 for deal in open_deals if (deal.probability or 0) >= 70),
            tone="emerald",
        ),
        ForecastBucket(
            key="probable",
            label="Probable",
            value=round(
                sum(
                    money(deal.amount)
                    for deal in open_deals
                    if 40 <= (deal.probability or 0) < 70
                ),
                2,
            ),
            count=sum(1 for deal in open_deals if 40 <= (deal.probability or 0) < 70),
            tone="indigo",
        ),
        ForecastBucket(
            key="pipeline",
            label="Early pipeline",
            value=round(
                sum(money(deal.amount) for deal in open_deals if (deal.probability or 0) < 40),
                2,
            ),
            count=sum(1 for deal in open_deals if (deal.probability or 0) < 40),
            tone="amber",
        ),
    ]

    open_by_owner = {
        row[0]: (row[1], money(row[2]))
        for row in db.query(
            Opportunity.owner_id,
            func.count(Opportunity.id),
            func.coalesce(func.sum(Opportunity.amount), 0),
        )
        .filter(Opportunity.owner_id.in_(owners), Opportunity.stage.in_(OPEN_STAGES))
        .group_by(Opportunity.owner_id)
        .all()
    } if owners else {}
    leads_by_owner = {
        row[0]: row[1]
        for row in db.query(Lead.owner_id, func.count(Lead.id))
        .filter(Lead.owner_id.in_(owners), Lead.is_archived.is_(False))
        .group_by(Lead.owner_id)
        .all()
    } if owners else {}
    overdue_by_owner = {
        row[0]: row[1]
        for row in _overdue_activity_query(db, user, owners, now)
        .with_entities(Activity.owner_id, func.count(Activity.id))
        .group_by(Activity.owner_id)
        .all()
    } if owners else {}
    last_activity_by_owner = _last_activity_by_owner(db, user, owners)

    closed_by_owner: dict[int, list[int]] = {}
    if owners:
        for owner_id, stage, count in (
            db.query(Opportunity.owner_id, Opportunity.stage, func.count(Opportunity.id))
            .filter(
                Opportunity.owner_id.in_(owners),
                Opportunity.stage.in_(CLOSED_STAGES),
            )
            .group_by(Opportunity.owner_id, Opportunity.stage)
            .all()
        ):
            closed_by_owner.setdefault(owner_id, [0, 0])
            if stage == OpportunityStage.WON:
                closed_by_owner[owner_id][0] = count
            else:
                closed_by_owner[owner_id][1] = count

    team_load: list[TeamLoadRow] = []
    for member in members:
        open_count, pipeline_value = open_by_owner.get(member.id, (0, 0.0))
        overdue = overdue_by_owner.get(member.id, 0)
        last_activity = last_activity_by_owner.get(member.id)
        days_quiet = max((now - last_activity).days, 0) if last_activity else None
        won, lost = closed_by_owner.get(member.id, [0, 0])
        member_win_rate = round(won / (won + lost) * 100, 1) if won + lost else 0
        flag = None
        if overdue >= 3:
            flag = "Follow-up backlog"
        elif last_activity is None:
            flag = "No recent activity"
        elif days_quiet is not None and days_quiet >= 7:
            flag = "Quiet pipeline"
        elif open_count >= 8:
            flag = "High workload"
        team_load.append(
            TeamLoadRow(
                user_id=member.id,
                name=member.full_name,
                role=member.role_label,
                open_deals=open_count,
                pipeline_value=round(pipeline_value, 2),
                overdue_followups=overdue,
                leads=leads_by_owner.get(member.id, 0),
                win_rate=member_win_rate,
                last_activity_at=iso_utc(last_activity),
                flag=flag,
            )
        )
    team_load.sort(key=lambda row: (row.overdue_followups, row.pipeline_value), reverse=True)

    coaching: list[CoachingItem] = []
    for row in team_load:
        last = last_activity_by_owner.get(row.user_id)
        quiet_days = max((now - last).days, 0) if last else None
        if row.overdue_followups >= 3:
            coaching.append(
                CoachingItem(
                    agent_id=row.user_id,
                    agent=row.name,
                    signal="Follow-up backlog",
                    detail=f"{row.overdue_followups} overdue follow-ups need a decision today.",
                    severity="warning",
                )
            )
        if last is None:
            coaching.append(
                CoachingItem(
                    agent_id=row.user_id,
                    agent=row.name,
                    signal="No customer activity",
                    detail="No interaction is logged yet; check onboarding or assign a starter account.",
                    severity="warning",
                )
            )
        elif quiet_days is not None and quiet_days >= 7:
            coaching.append(
                CoachingItem(
                    agent_id=row.user_id,
                    agent=row.name,
                    signal="Quiet pipeline",
                    detail=f"No customer interaction for {quiet_days} days.",
                    severity="warning",
                )
            )
        if row.open_deals >= 8:
            coaching.append(
                CoachingItem(
                    agent_id=row.user_id,
                    agent=row.name,
                    signal="Workload check",
                    detail=f"{row.open_deals} open deals; confirm priorities or rebalance.",
                    severity="info",
                )
            )
        if row.win_rate and row.win_rate < 40 and (row.open_deals or row.leads):
            coaching.append(
                CoachingItem(
                    agent_id=row.user_id,
                    agent=row.name,
                    signal="Conversion review",
                    detail=f"Win rate is {row.win_rate}%; review lost-deal reasons together.",
                    severity="info",
                )
            )

    names = {member.id: member.full_name for member in members}
    recent_wins = [
        WinItem(
            opportunity_id=deal.id,
            name=deal.name,
            owner=names.get(deal.owner_id),
            amount=money(deal.amount),
            won_at=iso_utc(deal.updated_at),
        )
        for deal in sorted(
            (
                deal
                for deal in closed_deals
                if deal.stage == OpportunityStage.WON
                and deal.updated_at >= now - timedelta(days=30)
            ),
            key=lambda deal: deal.updated_at,
            reverse=True,
        )[:5]
    ]

    return CockpitResponse(
        role=user.role,
        role_label=user.role_label,
        as_of=iso_utc(now) or "",
        metrics=metrics,
        forecast=forecast,
        team_load=team_load,
        hygiene=hygiene,
        coaching=coaching[:8],
        recent_wins=recent_wins,
    )
