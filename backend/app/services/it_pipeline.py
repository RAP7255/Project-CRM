"""IT solution pipeline helpers: renewals, tenders, and solution mix.

The IT distribution fields are only useful if they change what the sales team
sees and does. These helpers turn renewal dates, tender deadlines, and gross
margin into scoped metrics, calendar items, alerts, and charts. Every query is
owner-scoped through the shared access helpers, so managers only see their own
team and agents only see their own records.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.core.access import apply_owner_scope
from app.models.opportunity import Opportunity, OpportunityStage
from app.models.user import User
from app.schemas.dashboard import AlertItem, ChartPoint, ChartSeries, DashboardTable

OPEN_STAGES = [
    OpportunityStage.QUALIFICATION,
    OpportunityStage.PROPOSAL,
    OpportunityStage.NEGOTIATION,
]
SOLUTION_LABELS = {
    "hardware": "Hardware & devices",
    "software_licensing": "Software licensing",
    "cloud": "Cloud services",
    "cybersecurity": "Cybersecurity",
    "managed_services": "Managed services",
    "amc_support": "AMC & support",
    "tender": "Tender / RFP",
    "professional_services": "Professional services",
}
LOW_MARGIN_FLOOR = 10.0


def _now(now: datetime | None = None) -> datetime:
    return now or datetime.utcnow()


def money(value) -> float:
    return float(value or 0)


def solution_label(value: str | None) -> str:
    if not value:
        return "General solution"
    return SOLUTION_LABELS.get(value, value.replace("_", " ").title())


def _owner_names(db: Session, ids: set[int]) -> dict[int, str]:
    if not ids:
        return {}
    return {
        row[0]: row[1]
        for row in db.query(User.id, User.full_name).filter(User.id.in_(ids)).all()
    }


def _days_until(value: datetime, now: datetime) -> int:
    return (value.date() - now.date()).days


def _item(
    deal: Opportunity,
    *,
    kind: str,
    date_value: datetime,
    now: datetime,
    owner_names: dict[int, str],
) -> dict:
    days_until = _days_until(date_value, now)
    return {
        "kind": kind,
        "opportunity_id": deal.id,
        "name": deal.name,
        "date": date_value.isoformat(),
        "days_until": days_until,
        "status": "overdue" if days_until < 0 else "due_soon" if days_until <= 30 else "upcoming",
        "amount": money(deal.amount),
        "owner": owner_names.get(deal.owner_id, "Unassigned"),
        "stage": deal.stage.value,
        "solution_type": deal.solution_type,
        "solution_label": solution_label(deal.solution_type),
        "oem_vendor": deal.oem_vendor,
        "link": f"/pipeline?deal={deal.id}",
    }


def upcoming_renewals_and_tenders(
    db: Session,
    user: User,
    *,
    days: int = 180,
    past_days: int = 30,
    now: datetime | None = None,
) -> list[dict]:
    """Upcoming renewals and tender deadlines in the signed-in user's scope."""

    now = _now(now)
    horizon = now + timedelta(days=days)
    floor = now - timedelta(days=past_days)
    deals = (
        apply_owner_scope(db.query(Opportunity), Opportunity.owner_id, db, user)
        .filter(Opportunity.stage != OpportunityStage.LOST)
        .all()
    )
    owner_names = _owner_names(db, {deal.owner_id for deal in deals if deal.owner_id})
    items: list[dict] = []
    for deal in deals:
        if deal.renewal_date is not None and floor <= deal.renewal_date <= horizon:
            items.append(_item(deal, kind="renewal", date_value=deal.renewal_date, now=now, owner_names=owner_names))
        if (
            deal.tender_due_date is not None
            and floor <= deal.tender_due_date <= horizon
            and deal.stage in OPEN_STAGES
        ):
            items.append(_item(deal, kind="tender", date_value=deal.tender_due_date, now=now, owner_names=owner_names))
    items.sort(key=lambda item: (item["date"], item["name"]))
    return items


def it_pipeline_metrics(db: Session, user: User, *, now: datetime | None = None) -> dict:
    """Solution-pipeline metrics used by dashboards, cockpit, and reports."""

    now = _now(now)
    deals = apply_owner_scope(db.query(Opportunity), Opportunity.owner_id, db, user).all()
    open_solution = [
        deal
        for deal in deals
        if deal.stage in OPEN_STAGES and deal.solution_type is not None
    ]
    open_renewals = [
        deal for deal in open_solution if deal.renewal_date is not None
    ]
    margins = [
        float(deal.gross_margin_percent)
        for deal in open_solution
        if deal.gross_margin_percent is not None
    ]
    renewal_items = upcoming_renewals_and_tenders(db, user, days=180, now=now)
    return {
        "solution_open_deals": len(open_solution),
        "solution_pipeline_value": round(sum(money(deal.amount) for deal in open_solution), 2),
        "renewal_pipeline_value": round(sum(money(deal.amount) for deal in open_renewals), 2),
        "renewals_due_90d": sum(
            1
            for item in renewal_items
            if item["kind"] == "renewal" and 0 <= item["days_until"] <= 90
        ),
        "renewals_overdue": sum(
            1 for item in renewal_items if item["kind"] == "renewal" and item["days_until"] < 0
        ),
        "tenders_due_30d": sum(
            1
            for item in renewal_items
            if item["kind"] == "tender" and 0 <= item["days_until"] <= 30
        ),
        "tenders_overdue": sum(
            1 for item in renewal_items if item["kind"] == "tender" and item["days_until"] < 0
        ),
        "avg_gross_margin": round(sum(margins) / len(margins), 1) if margins else 0.0,
        "low_margin_deals": sum(1 for margin in margins if margin < LOW_MARGIN_FLOOR),
    }


def solution_mix_chart(db: Session, user: User, *, now: datetime | None = None) -> ChartSeries:
    """Open pipeline value grouped by IT solution type."""

    deals = (
        apply_owner_scope(db.query(Opportunity), Opportunity.owner_id, db, user)
        .filter(Opportunity.stage.in_(OPEN_STAGES))
        .all()
    )
    values: dict[str, float] = defaultdict(float)
    counts: dict[str, float] = defaultdict(float)
    for deal in deals:
        if not deal.solution_type:
            continue
        label = solution_label(deal.solution_type)
        values[label] += money(deal.amount)
        counts[label] += 1
    if not values:
        return ChartSeries(
            key="solution_mix",
            label="Open pipeline by solution type",
            kind="bar",
            points=[ChartPoint(label="No solution deals", value=0)],
        )
    labels = sorted(values, key=lambda item: values[item], reverse=True)
    return ChartSeries(
        key="solution_mix",
        label="Open pipeline by solution type",
        kind="bar",
        points=[
            ChartPoint(label=label, value=round(values[label], 2), secondary=counts[label])
            for label in labels
        ],
    )


def renewal_calendar_chart(db: Session, user: User, *, months: int = 6, now: datetime | None = None) -> ChartSeries:
    """Renewal value by month so the team can plan true-ups and AMC work."""

    now = _now(now)
    labels: list[str] = []
    keys: list[tuple[int, int]] = []
    year, month = now.year, now.month
    for _ in range(months):
        keys.append((year, month))
        labels.append(datetime(year, month, 1).strftime("%b %Y"))
        month += 1
        if month == 13:
            month = 1
            year += 1
    values: dict[tuple[int, int], float] = defaultdict(float)
    deals = (
        apply_owner_scope(db.query(Opportunity), Opportunity.owner_id, db, user)
        .filter(Opportunity.renewal_date.is_not(None), Opportunity.stage != OpportunityStage.LOST)
        .all()
    )
    for deal in deals:
        key = (deal.renewal_date.year, deal.renewal_date.month)
        if key in keys:
            values[key] += money(deal.amount)
    return ChartSeries(
        key="renewal_calendar",
        label="Renewal value by month",
        kind="bar",
        points=[ChartPoint(label=label, value=round(values[key], 2)) for label, key in zip(labels, keys)],
    )


def renewal_alerts(db: Session, user: User, *, limit: int = 6, now: datetime | None = None) -> list[AlertItem]:
    """Actionable renewal and tender alerts for the dashboard."""

    items = upcoming_renewals_and_tenders(db, user, days=120, now=now)
    alerts: list[AlertItem] = []
    for item in items:
        days_until = item["days_until"]
        if days_until > 90:
            continue
        noun = "Renewal" if item["kind"] == "renewal" else "Tender deadline"
        if days_until < 0:
            title = f"{noun} overdue: {item['name']}"
            detail = f"{abs(days_until)} day(s) past · {item['owner']}"
            severity = "warning"
        elif days_until <= 30:
            title = f"{noun} in {days_until} day(s): {item['name']}"
            detail = f"{item['solution_label']} · {item['owner']}"
            severity = "warning" if item["kind"] == "tender" else "info"
        else:
            title = f"{noun} in {days_until} day(s): {item['name']}"
            detail = f"{item['solution_label']} · {item['owner']}"
            severity = "info"
        alerts.append(
            AlertItem(
                key=f"{item['kind']}-{item['opportunity_id']}-{item['date'][:10]}",
                title=title,
                detail=detail,
                severity=severity,
                link=item["link"],
                occurred_at=datetime.fromisoformat(item["date"]),
            )
        )
    alerts.sort(key=lambda alert: alert.occurred_at or datetime.max)
    return alerts[:limit]


def renewal_calendar_table(db: Session, user: User, *, limit: int = 8, now: datetime | None = None) -> DashboardTable:
    rows = upcoming_renewals_and_tenders(db, user, days=180, now=now)[:limit]
    return DashboardTable(
        key="renewal_calendar",
        label="Renewals & tender deadlines",
        columns=["kind", "name", "date", "days_until", "amount", "owner", "link"],
        rows=rows,
    )
