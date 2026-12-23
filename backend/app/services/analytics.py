from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.access import apply_activity_visibility, apply_owner_scope, visible_owner_ids
from app.models.activity import Activity
from app.models.audit import AuditLog
from app.models.company import Company
from app.models.contact import Contact
from app.models.invite import UserInvite
from app.models.lead import Lead, LeadStatus
from app.models.opportunity import Opportunity, OpportunityStage
from app.models.session import UserSession
from app.models.team import Team
from app.models.user import User, UserRole
from app.schemas.dashboard import (
    AlertItem,
    ChartPoint,
    ChartSeries,
    DashboardCard,
    DashboardTable,
    FunnelStage,
    SearchHit,
    WorkspaceDashboard,
)
from app.services.it_pipeline import (
    it_pipeline_metrics,
    renewal_alerts,
    renewal_calendar_chart,
    renewal_calendar_table,
    solution_mix_chart,
)

OPEN_STAGES = [OpportunityStage.QUALIFICATION, OpportunityStage.PROPOSAL, OpportunityStage.NEGOTIATION]


def scoped_leads(db: Session, user: User):
    return apply_owner_scope(db.query(Lead).filter(Lead.is_archived.is_(False)), Lead.owner_id, db, user)


def scoped_opportunities(db: Session, user: User):
    return apply_owner_scope(db.query(Opportunity), Opportunity.owner_id, db, user)


def scoped_activities(db: Session, user: User):
    query = apply_owner_scope(db.query(Activity), Activity.owner_id, db, user)
    return apply_activity_visibility(query, Activity, user)


def money(value) -> float:
    return float(value or 0)


def month_key(value: datetime) -> tuple[int, int]:
    return value.year, value.month


def month_range(months: int = 6) -> list[tuple[int, int]]:
    now = datetime.utcnow()
    keys: list[tuple[int, int]] = []
    year, month = now.year, now.month
    for _ in range(months):
        keys.append((year, month))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    return list(reversed(keys))


def revenue_trend(db: Session, user: User, months: int = 6) -> ChartSeries:
    keys = month_range(months)
    start = datetime(keys[0][0], keys[0][1], 1)
    rows = scoped_opportunities(db, user).filter(Opportunity.stage == OpportunityStage.WON, Opportunity.updated_at >= start).all()
    revenue: dict[tuple[int, int], float] = defaultdict(float)
    counts: dict[tuple[int, int], float] = defaultdict(float)
    for opportunity in rows:
        key = month_key(opportunity.updated_at)
        revenue[key] += money(opportunity.amount)
        counts[key] += 1
    return ChartSeries(
        key="revenue_trend",
        label="Won revenue by month",
        kind="line",
        points=[
            ChartPoint(
                label=datetime(year, month, 1).strftime("%b %Y"),
                value=round(revenue[(year, month)], 2),
                secondary=counts[(year, month)],
            )
            for year, month in keys
        ],
    )


def lead_funnel(db: Session, user: User) -> list[FunnelStage]:
    query = scoped_leads(db, user)
    stages = [
        (LeadStatus.NEW, "New"),
        (LeadStatus.CONTACTED, "Contacted"),
        (LeadStatus.QUALIFIED, "Qualified"),
        (LeadStatus.CONVERTED, "Converted"),
    ]
    return [
        FunnelStage(key=status.value, label=label, count=query.filter(Lead.status == status).count())
        for status, label in stages
    ]


def source_roi(db: Session, user: User) -> ChartSeries:
    rows = scoped_opportunities(db, user).filter(Opportunity.stage == OpportunityStage.WON).all()
    revenue: dict[str, float] = defaultdict(float)
    counts: dict[str, float] = defaultdict(float)
    for opportunity in rows:
        label = opportunity.source or "Unattributed"
        revenue[label] += money(opportunity.amount)
        counts[label] += 1
    labels = sorted(revenue, key=lambda item: revenue[item], reverse=True)[:8] or ["No won deals"]
    return ChartSeries(
        key="source_roi",
        label="Won revenue by lead source",
        kind="bar",
        points=[ChartPoint(label=label, value=round(revenue[label], 2), secondary=counts[label]) for label in labels],
    )


def forecast_series(db: Session, user: User) -> ChartSeries:
    keys = month_range(6)
    labels = [datetime(year, month, 1).strftime("%b %Y") for year, month in keys] + ["No close date"]
    weighted: dict[str, float] = defaultdict(float)
    for opportunity in scoped_opportunities(db, user).filter(Opportunity.stage.in_(OPEN_STAGES)).all():
        label = datetime(opportunity.expected_close_date.year, opportunity.expected_close_date.month, 1).strftime("%b %Y") if opportunity.expected_close_date else "No close date"
        weighted[label] += money(opportunity.amount) * (opportunity.probability or 0) / 100
    return ChartSeries(
        key="forecast",
        label="Weighted forecast by close month",
        kind="bar",
        points=[ChartPoint(label=label, value=round(weighted[label], 2)) for label in labels],
    )


def team_members(db: Session, user: User) -> list[User]:
    owners = visible_owner_ids(db, user)
    query = db.query(User)
    if user.role in UserRole.DIRECTOR_ROLES:
        # Keep inactive business owners in company-wide analytics and reports so
        # historical records stay attributed instead of silently disappearing.
        query = query.filter(User.role.in_(UserRole.BUSINESS_ROLES))
    else:
        query = query.filter(User.is_active.is_(True))
    if owners is not None:
        query = query.filter(User.id.in_(owners))
    return query.order_by(User.full_name).all()


def team_performance(db: Session, user: User) -> DashboardTable:
    members = team_members(db, user)
    member_ids = [member.id for member in members]
    lead_counts = dict(db.query(Lead.owner_id, func.count(Lead.id)).filter(Lead.owner_id.in_(member_ids), Lead.is_archived.is_(False)).group_by(Lead.owner_id).all()) if member_ids else {}
    won_rows = db.query(Opportunity.owner_id, func.coalesce(func.sum(Opportunity.amount), 0)).filter(Opportunity.owner_id.in_(member_ids), Opportunity.stage == OpportunityStage.WON).group_by(Opportunity.owner_id).all() if member_ids else []
    won_revenue = {row[0]: money(row[1]) for row in won_rows}
    open_counts = dict(db.query(Opportunity.owner_id, func.count(Opportunity.id)).filter(Opportunity.owner_id.in_(member_ids), Opportunity.stage.in_(OPEN_STAGES)).group_by(Opportunity.owner_id).all()) if member_ids else {}
    completed_query = apply_activity_visibility(
        db.query(Activity.owner_id, func.count(Activity.id)).filter(Activity.owner_id.in_(member_ids), Activity.is_completed.is_(True)),
        Activity,
        user,
    )
    completed = dict(completed_query.group_by(Activity.owner_id).all()) if member_ids else {}
    overdue_query = apply_activity_visibility(
        db.query(Activity.owner_id, func.count(Activity.id)).filter(
            Activity.owner_id.in_(member_ids),
            Activity.is_completed.is_(False),
            Activity.due_at.is_not(None),
            Activity.due_at < datetime.utcnow(),
        ),
        Activity,
        user,
    )
    overdue = dict(overdue_query.group_by(Activity.owner_id).all()) if member_ids else {}
    rows = [
        {
            "user_id": member.id,
            "name": member.full_name,
            "role": member.role_label,
            "leads": lead_counts.get(member.id, 0),
            "open_deals": open_counts.get(member.id, 0),
            "won_revenue": round(won_revenue.get(member.id, 0), 2),
            "activities_completed": completed.get(member.id, 0),
            "overdue_follow_ups": overdue.get(member.id, 0),
        }
        for member in members
    ]
    rows.sort(key=lambda row: row["won_revenue"], reverse=True)
    return DashboardTable(key="team_performance", label="Team performance", columns=["name", "role", "leads", "open_deals", "won_revenue", "activities_completed", "overdue_follow_ups"], rows=rows)


def stalled_deals(db: Session, user: User, limit: int = 10) -> list[dict]:
    now = datetime.utcnow()
    rows = (
        scoped_opportunities(db, user)
        .filter(
            Opportunity.stage.in_(OPEN_STAGES),
            or_(Opportunity.updated_at <= now - timedelta(days=14), (Opportunity.expected_close_date.is_not(None)) & (Opportunity.expected_close_date < now)),
        )
        .order_by(Opportunity.amount.desc())
        .limit(limit)
        .all()
    )
    owner_names = {row[0]: row[1] for row in db.query(User.id, User.full_name).filter(User.id.in_([item.owner_id for item in rows if item.owner_id])).all()} if rows else {}
    return [
        {
            "id": deal.id,
            "name": deal.name,
            "amount": money(deal.amount),
            "stage": deal.stage.value,
            "owner": owner_names.get(deal.owner_id, "Unassigned"),
            "days_since_update": (now - deal.updated_at).days,
            "expected_close_date": deal.expected_close_date.isoformat() if deal.expected_close_date else None,
            "link": f"/pipeline?deal={deal.id}",
        }
        for deal in rows
    ]


def recent_customers(db: Session, user: User, limit: int = 8) -> list[dict]:
    leads = scoped_leads(db, user).order_by(Lead.created_at.desc()).limit(limit).all()
    owner_names = {row[0]: row[1] for row in db.query(User.id, User.full_name).filter(User.id.in_([lead.owner_id for lead in leads if lead.owner_id])).all()} if leads else {}
    return [
        {
            "id": lead.id,
            "name": f"{lead.first_name} {lead.last_name}",
            "status": lead.status.value,
            "source": lead.source,
            "owner": owner_names.get(lead.owner_id, "Unassigned"),
            "created_at": lead.created_at.isoformat(),
            "link": f"/leads/{lead.id}",
        }
        for lead in leads
    ]


def agent_priorities(db: Session, user: User, limit: int = 8) -> list[AlertItem]:
    now = datetime.utcnow()
    alerts: list[AlertItem] = []
    activities = (
        db.query(Activity)
        .filter(Activity.owner_id == user.id, Activity.is_completed.is_(False), Activity.due_at.is_not(None), Activity.due_at <= now + timedelta(days=1))
        .order_by(Activity.due_at)
        .limit(limit)
        .all()
    )
    for activity in activities:
        overdue = activity.due_at < now
        alerts.append(
            AlertItem(
                key=f"activity-{activity.id}",
                title=("Overdue: " if overdue else "Due soon: ") + activity.subject,
                detail=activity.next_action or f"Due {activity.due_at:%d %b %H:%M}",
                severity="warning" if overdue else "info",
                link=f"/activities?activity={activity.id}",
                occurred_at=activity.due_at,
            )
        )
    for deal in stalled_deals(db, user, limit=4):
        alerts.append(AlertItem(key=f"deal-{deal['id']}", title=f"Stalled: {deal['name']}", detail=f"{deal['days_since_update']} days without movement", severity="warning", link=deal["link"]))
    new_leads = scoped_leads(db, user).filter(Lead.status.in_([LeadStatus.NEW, LeadStatus.CONTACTED]), Lead.created_at <= now - timedelta(days=2)).order_by(Lead.created_at).limit(4).all()
    for lead in new_leads:
        alerts.append(AlertItem(key=f"lead-{lead.id}", title=f"Re-engage {lead.first_name} {lead.last_name}", detail="No qualification yet", severity="info", link=f"/leads/{lead.id}", occurred_at=lead.created_at))
    return alerts[:limit]


def hr_roster(db: Session) -> DashboardTable:
    users = db.query(User).order_by(User.full_name).all()
    teams = {team.id: team.name for team in db.query(Team).all()}
    managers = {user.id: user.full_name for user in users}
    lead_counts = dict(db.query(Lead.owner_id, func.count(Lead.id)).filter(Lead.is_archived.is_(False)).group_by(Lead.owner_id).all())
    open_counts = dict(db.query(Opportunity.owner_id, func.count(Opportunity.id)).filter(Opportunity.stage.in_(OPEN_STAGES)).group_by(Opportunity.owner_id).all())
    rows = [
        {
            "user_id": user.id,
            "name": user.full_name,
            "role": user.role_label,
            "team": teams.get(user.team_id, "Unassigned"),
            "manager": managers.get(user.manager_id, "—"),
            "status": "Active" if user.is_active else "Deactivated",
            "last_login": user.last_login_at.isoformat() if user.last_login_at else None,
            "leads": lead_counts.get(user.id, 0),
            "open_deals": open_counts.get(user.id, 0),
        }
        for user in users
    ]
    return DashboardTable(key="roster", label="Employee roster", columns=["name", "role", "team", "manager", "status", "last_login", "leads", "open_deals"], rows=rows)


def failed_login_trend(db: Session, days: int = 7) -> ChartSeries:
    start = datetime.utcnow() - timedelta(days=days - 1)
    rows = db.query(AuditLog).filter(AuditLog.action == "auth.login", AuditLog.success.is_(False), AuditLog.created_at >= start).all()
    buckets: dict[str, float] = defaultdict(float)
    for entry in rows:
        buckets[entry.created_at.strftime("%d %b")] += 1
    labels = [(datetime.utcnow() - timedelta(days=offset)).strftime("%d %b") for offset in range(days - 1, -1, -1)]
    return ChartSeries(key="failed_logins", label="Failed sign-in attempts", kind="line", points=[ChartPoint(label=label, value=buckets[label]) for label in labels])


def recent_audit_rows(db: Session, limit: int = 10) -> list[dict]:
    entries = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).all()
    return [
        {
            "id": entry.id,
            "action": entry.action,
            "entity": f"{entry.entity_type}#{entry.entity_id}" if entry.entity_id else entry.entity_type,
            "actor": entry.actor_name or "System",
            "success": entry.success,
            "ip": entry.ip_address,
            "created_at": entry.created_at.isoformat(),
        }
        for entry in entries
    ]


def security_cards(db: Session) -> tuple[list[DashboardCard], dict]:
    now = datetime.utcnow()
    active_users = db.query(func.count(User.id)).filter(User.is_active.is_(True)).scalar() or 0
    deactivated = db.query(func.count(User.id)).filter(User.is_active.is_(False)).scalar() or 0
    pending_invites = db.query(func.count(UserInvite.id)).filter(UserInvite.accepted_at.is_(None), UserInvite.revoked_at.is_(None), UserInvite.expires_at > now).scalar() or 0
    active_sessions = db.query(func.count(UserSession.id)).filter(UserSession.revoked_at.is_(None), UserSession.expires_at > now).scalar() or 0
    failed = db.query(func.count(AuditLog.id)).filter(AuditLog.action == "auth.login", AuditLog.success.is_(False), AuditLog.created_at >= now - timedelta(days=7)).scalar() or 0
    cards = [
        DashboardCard(key="active_users", label="Active users", value=active_users, tone="indigo"),
        DashboardCard(key="deactivated_users", label="Deactivated", value=deactivated, tone="slate"),
        DashboardCard(key="pending_invites", label="Pending invites", value=pending_invites, tone="amber"),
        DashboardCard(key="active_sessions", label="Active sessions", value=active_sessions, tone="sky"),
        DashboardCard(key="failed_logins", label="Failed logins (7d)", value=failed, tone="rose"),
    ]
    return cards, {"active_users": active_users, "deactivated_users": deactivated, "pending_invites": pending_invites, "active_sessions": active_sessions, "failed_logins_7d": failed}


def build_workspace_dashboard(db: Session, user: User) -> WorkspaceDashboard:
    role = user.role
    if role == UserRole.IT_ADMIN:
        cards, _ = security_cards(db)
        return WorkspaceDashboard(
            role=role,
            role_label=user.role_label,
            headline="Security and access overview",
            cards=cards,
            charts=[failed_login_trend(db)],
            tables=[DashboardTable(key="recent_events", label="Recent security events", columns=["action", "entity", "actor", "success", "created_at"], rows=recent_audit_rows(db))],
            alerts=[AlertItem(key="security-review", title="Review deactivated accounts and pending invites", detail="Ensure every active account has the correct role and team.", severity="info", link="/admin")],
        )
    if role in UserRole.LEGACY_ROLES:
        return WorkspaceDashboard(
            role=role,
            role_label=user.role_label,
            headline="Account requires re-assignment",
            cards=[],
            alerts=[AlertItem(key="legacy-role", title="This account is inactive", detail="Ask the Superadmin to assign a Manager or Sales Agent role.", severity="warning", link="/admin")],
        )
    if role in UserRole.DIRECTOR_ROLES:
        leads = scoped_leads(db, user)
        opportunities = scoped_opportunities(db, user)
        activities = scoped_activities(db, user)
        now = datetime.utcnow()
        overdue = activities.filter(Activity.is_completed.is_(False), Activity.due_at.is_not(None), Activity.due_at < now).count()
        open_deals = opportunities.filter(Opportunity.stage.in_(OPEN_STAGES))
        won = opportunities.filter(Opportunity.stage == OpportunityStage.WON)
        lost = opportunities.filter(Opportunity.stage == OpportunityStage.LOST)
        won_count = won.count()
        decided = won_count + lost.count()
        win_rate = round(won_count / decided * 100, 1) if decided else 0
        weighted = money(open_deals.with_entities(func.coalesce(func.sum(Opportunity.amount * Opportunity.probability / 100), 0)).scalar())
        stalled = stalled_deals(db, user)
        it_metrics = it_pipeline_metrics(db, user)
        members = team_members(db, user)
        member_ids = [member.id for member in members]
        team_count = (
            db.query(func.count(func.distinct(User.team_id)))
            .filter(User.id.in_(member_ids), User.team_id.is_not(None))
            .scalar()
            or 0
            if member_ids
            else 0
        )
        manager_count = sum(1 for member in members if member.role in UserRole.MANAGER_ROLES)
        agent_count = sum(1 for member in members if member.role in UserRole.AGENT_ROLES)
        return WorkspaceDashboard(
            role=role,
            role_label=user.role_label,
            headline="Company-wide performance, teams, and pipeline",
            cards=[
                DashboardCard(key="business_people", label="Business users", value=len(members), tone="indigo", hint=f"{manager_count} manager(s) · {agent_count} agent(s)"),
                DashboardCard(key="teams", label="Teams", value=team_count, tone="violet"),
                DashboardCard(key="pipeline", label="Open pipeline", value=round(money(open_deals.with_entities(func.coalesce(func.sum(Opportunity.amount), 0)).scalar()), 2), format="currency", tone="sky"),
                DashboardCard(key="forecast", label="Weighted forecast", value=round(weighted, 2), format="currency", tone="indigo"),
                DashboardCard(key="won_revenue", label="Won revenue", value=round(money(won.with_entities(func.coalesce(func.sum(Opportunity.amount), 0)).scalar()), 2), format="currency", tone="emerald"),
                DashboardCard(key="win_rate", label="Win rate", value=win_rate, format="percent", tone="violet", hint=f"{won_count} won · {decided - won_count} lost"),
                DashboardCard(key="overdue", label="Overdue follow-ups", value=overdue, tone="rose"),
                DashboardCard(key="stalled", label="Stalled deals", value=len(stalled), tone="amber"),
                DashboardCard(key="solution_pipeline", label="Solution pipeline", value=it_metrics["solution_pipeline_value"], format="currency", tone="sky", hint=f"{it_metrics['solution_open_deals']} IT solution deal(s)"),
                DashboardCard(key="renewals_due", label="Renewals due (90d)", value=it_metrics["renewals_due_90d"], tone="amber", hint=f"{it_metrics['renewals_overdue']} overdue"),
                DashboardCard(key="tenders_due", label="Tenders due (30d)", value=it_metrics["tenders_due_30d"], tone="rose", hint=f"{it_metrics['tenders_overdue']} overdue"),
                DashboardCard(key="gross_margin", label="Average gross margin", value=it_metrics["avg_gross_margin"], format="percent", tone="emerald", hint=f"{it_metrics['low_margin_deals']} below 10%"),
            ],
            charts=[
                revenue_trend(db, user),
                source_roi(db, user),
                forecast_series(db, user),
                team_performance_chart(db, user),
                solution_mix_chart(db, user),
                renewal_calendar_chart(db, user),
            ],
            funnel=lead_funnel(db, user),
            tables=[
                team_performance(db, user),
                DashboardTable(key="stalled", label="High-risk deals", columns=["name", "amount", "owner", "days_since_update"], rows=stalled),
                renewal_calendar_table(db, user),
            ],
            alerts=[
                AlertItem(key=f"stalled-{deal['id']}", title=f"High-risk: {deal['name']}", detail=f"{deal['owner']} · {deal['days_since_update']} days without movement", severity="warning", link=deal["link"])
                for deal in stalled[:5]
            ] + renewal_alerts(db, user, limit=5),
        )
    if role in UserRole.MANAGER_ROLES:
        leads = scoped_leads(db, user)
        opportunities = scoped_opportunities(db, user)
        activities = scoped_activities(db, user)
        overdue = activities.filter(Activity.is_completed.is_(False), Activity.due_at.is_not(None), Activity.due_at < datetime.utcnow()).count()
        open_deals = opportunities.filter(Opportunity.stage.in_(OPEN_STAGES))
        won = opportunities.filter(Opportunity.stage == OpportunityStage.WON)
        lost = opportunities.filter(Opportunity.stage == OpportunityStage.LOST)
        won_count = won.count()
        win_rate = round(won_count / (won_count + lost.count()) * 100, 1) if (won_count + lost.count()) else 0
        weighted = money(open_deals.with_entities(func.coalesce(func.sum(Opportunity.amount * Opportunity.probability / 100), 0)).scalar())
        stalled = stalled_deals(db, user)
        it_metrics = it_pipeline_metrics(db, user)
        return WorkspaceDashboard(
            role=role,
            role_label=user.role_label,
            headline="Team performance, revenue, and pipeline health",
            cards=[
                DashboardCard(key="team_size", label="Team members", value=len(team_members(db, user)), tone="indigo"),
                DashboardCard(key="pipeline", label="Open pipeline", value=round(money(open_deals.with_entities(func.coalesce(func.sum(Opportunity.amount), 0)).scalar()), 2), format="currency", tone="sky"),
                DashboardCard(key="forecast", label="Weighted forecast", value=round(weighted, 2), format="currency", tone="indigo"),
                DashboardCard(key="won_revenue", label="Won revenue", value=round(money(won.with_entities(func.coalesce(func.sum(Opportunity.amount), 0)).scalar()), 2), format="currency", tone="emerald"),
                DashboardCard(key="win_rate", label="Win rate", value=win_rate, format="percent", tone="violet"),
                DashboardCard(key="overdue", label="Overdue follow-ups", value=overdue, tone="rose"),
                DashboardCard(key="stalled", label="Stalled deals", value=len(stalled), tone="amber"),
                DashboardCard(key="solution_pipeline", label="Solution pipeline", value=it_metrics["solution_pipeline_value"], format="currency", tone="sky", hint=f"{it_metrics['solution_open_deals']} IT solution deal(s)"),
                DashboardCard(key="renewals_due", label="Renewals due (90d)", value=it_metrics["renewals_due_90d"], tone="amber", hint=f"{it_metrics['renewals_overdue']} overdue"),
                DashboardCard(key="tenders_due", label="Tenders due (30d)", value=it_metrics["tenders_due_30d"], tone="rose", hint=f"{it_metrics['tenders_overdue']} overdue"),
                DashboardCard(key="gross_margin", label="Average gross margin", value=it_metrics["avg_gross_margin"], format="percent", tone="emerald", hint=f"{it_metrics['low_margin_deals']} below 10%"),
            ],
            charts=[
                revenue_trend(db, user),
                source_roi(db, user),
                forecast_series(db, user),
                team_performance_chart(db, user),
                solution_mix_chart(db, user),
                renewal_calendar_chart(db, user),
            ],
            funnel=lead_funnel(db, user),
            tables=[
                team_performance(db, user),
                DashboardTable(key="stalled", label="High-risk deals", columns=["name", "amount", "owner", "days_since_update"], rows=stalled),
                renewal_calendar_table(db, user),
            ],
            alerts=[
                AlertItem(key=f"stalled-{deal['id']}", title=f"High-risk: {deal['name']}", detail=f"{deal['owner']} · {deal['days_since_update']} days without movement", severity="warning", link=deal["link"])
                for deal in stalled[:5]
            ] + renewal_alerts(db, user, limit=5),
        )
    # Sales agents (and legacy roles, which see no records at all).
    leads = scoped_leads(db, user)
    opportunities = scoped_opportunities(db, user)
    activities = scoped_activities(db, user)
    due_today = activities.filter(Activity.is_completed.is_(False), Activity.due_at.is_not(None), Activity.due_at <= datetime.utcnow() + timedelta(days=1)).count()
    open_deals = opportunities.filter(Opportunity.stage.in_(OPEN_STAGES))
    won = opportunities.filter(Opportunity.stage == OpportunityStage.WON)
    priorities = agent_priorities(db, user)
    it_metrics = it_pipeline_metrics(db, user)
    return WorkspaceDashboard(
        role=role,
        role_label=user.role_label,
        headline="Your day, your pipeline, your next move",
        cards=[
            DashboardCard(key="my_leads", label="My leads", value=leads.count(), tone="indigo"),
            DashboardCard(key="pipeline", label="My open pipeline", value=round(money(open_deals.with_entities(func.coalesce(func.sum(Opportunity.amount), 0)).scalar()), 2), format="currency", tone="sky"),
            DashboardCard(key="won_revenue", label="My won revenue", value=round(money(won.with_entities(func.coalesce(func.sum(Opportunity.amount), 0)).scalar()), 2), format="currency", tone="emerald"),
            DashboardCard(key="due_today", label="Due now / today", value=due_today, tone="amber"),
            DashboardCard(key="renewals_due", label="My renewals (90d)", value=it_metrics["renewals_due_90d"], tone="amber", hint=f"{it_metrics['renewals_overdue']} overdue"),
            DashboardCard(key="tenders_due", label="My tenders (30d)", value=it_metrics["tenders_due_30d"], tone="rose", hint=f"{it_metrics['tenders_overdue']} overdue"),
        ],
        charts=[revenue_trend(db, user), solution_mix_chart(db, user)],
        funnel=lead_funnel(db, user),
        tables=[
            DashboardTable(key="priorities", label="Today's priorities", columns=["title", "detail", "severity"], rows=[item.model_dump() for item in priorities]),
            DashboardTable(key="recent_customers", label="Recent customers", columns=["name", "status", "source", "owner"], rows=recent_customers(db, user)),
            renewal_calendar_table(db, user),
        ],
        alerts=priorities[:5] + renewal_alerts(db, user, limit=4),
    )


def team_performance_chart(db: Session, user: User) -> ChartSeries:
    table = team_performance(db, user)
    rows = table.rows[:8]
    return ChartSeries(
        key="team_performance",
        label="Won revenue by team member",
        kind="bar",
        points=[ChartPoint(label=row["name"], value=row["won_revenue"], secondary=row["open_deals"]) for row in rows],
    )


def global_search(db: Session, user: User, term: str, limit: int = 5) -> list[SearchHit]:
    needle = f"%{term.strip()}%"
    hits: list[SearchHit] = []
    for lead in scoped_leads(db, user).filter(or_(Lead.first_name.ilike(needle), Lead.last_name.ilike(needle), Lead.email.ilike(needle))).limit(limit).all():
        hits.append(SearchHit(entity_type="lead", entity_id=lead.id, title=f"{lead.first_name} {lead.last_name}", subtitle=lead.email or lead.source, link=f"/leads/{lead.id}"))
    for contact in apply_owner_scope(db.query(Contact), Contact.owner_id, db, user).filter(or_(Contact.first_name.ilike(needle), Contact.last_name.ilike(needle), Contact.email.ilike(needle))).limit(limit).all():
        hits.append(SearchHit(entity_type="contact", entity_id=contact.id, title=f"{contact.first_name} {contact.last_name}", subtitle=contact.email or contact.title, link=f"/contacts/{contact.id}"))
    for company in db.query(Company).filter(Company.name.ilike(needle)).limit(limit).all():
        hits.append(SearchHit(entity_type="company", entity_id=company.id, title=company.name, subtitle=company.industry, link=f"/companies/{company.id}"))
    for opportunity in scoped_opportunities(db, user).filter(Opportunity.name.ilike(needle)).limit(limit).all():
        hits.append(SearchHit(entity_type="opportunity", entity_id=opportunity.id, title=opportunity.name, subtitle=f"{opportunity.stage.value} · {opportunity.amount}", link=f"/pipeline?deal={opportunity.id}"))
    return hits
