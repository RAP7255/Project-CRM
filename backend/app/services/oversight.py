"""Sales Director oversight: centralized analytics, audit review, and security.

Every query that touches customer records goes through the shared owner-scope
helpers. Private notes and encrypted chat content remain author-only.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.access import (
    ScopeUser,
    apply_activity_visibility,
    can_manage_team_data,
    can_read_all,
    can_write_customers,
    team_member_ids,
    visible_owner_ids,
)
from app.models.activity import Activity
from app.models.audit import AuditLog
from app.models.invite import UserInvite
from app.models.lead import Lead
from app.models.opportunity import Opportunity, OpportunityStage
from app.models.session import UserSession
from app.models.team import Team
from app.models.user import User, UserRole
from app.schemas.admin import (
    AdminSessionResponse,
    AuditLogResponse,
    SecuritySummary,
    UserSessionResponse,
)
from app.schemas.oversight import (
    AuthorizationOverview,
    AuthorizationRoleSummary,
    AuthorizationUserRow,
    CentralizedPerformance,
    FilterOption,
    IndividualPerformanceRow,
    ManagerPerformanceRow,
    OversightCapability,
    OversightFilters,
    PerformanceScope,
    PerformanceTotals,
    TeamPerformanceRow,
)
from app.services.analytics import stalled_deals
from app.services.it_pipeline import it_pipeline_metrics

OPEN_STAGES = [
    OpportunityStage.QUALIFICATION,
    OpportunityStage.PROPOSAL,
    OpportunityStage.NEGOTIATION,
]
CLOSED_STAGES = [OpportunityStage.WON, OpportunityStage.LOST]


def money(value) -> float:
    return float(value or 0)


def naive_utc(value: datetime | None) -> datetime | None:
    """Normalise a query timestamp to the naive UTC form stored in the DB."""

    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def query_audit_logs(
    db: Session,
    *,
    action: str | None = None,
    entity_type: str | None = None,
    actor_id: int | None = None,
    request_id: str | None = None,
    employee_id: str | None = None,
    success: bool | None = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[AuditLog]:
    start = naive_utc(start_at)
    end = naive_utc(end_at)
    if start and end and start > end:
        raise HTTPException(status_code=422, detail="start_at must be before end_at")

    query = db.query(AuditLog)
    if action:
        query = query.filter(AuditLog.action == action)
    if entity_type:
        query = query.filter(AuditLog.entity_type == entity_type)
    if actor_id is not None:
        query = query.filter(AuditLog.actor_id == actor_id)
    if request_id:
        query = query.filter(AuditLog.request_id == request_id.strip())
    if employee_id:
        query = query.filter(AuditLog.actor.has(employee_id=employee_id.strip().upper()))
    if success is not None:
        query = query.filter(AuditLog.success.is_(success))
    if start:
        query = query.filter(AuditLog.created_at >= start)
    if end:
        query = query.filter(AuditLog.created_at <= end)
    return query.order_by(AuditLog.created_at.desc()).offset(offset).limit(limit).all()


def build_security_summary(db: Session) -> SecuritySummary:
    now = datetime.utcnow()
    since = now - timedelta(days=7)
    day_ago = now - timedelta(hours=24)
    stale_cutoff = now - timedelta(days=30)
    fresh_cutoff = now - timedelta(days=7)
    locked_accounts = (
        db.query(func.count(User.id)).filter(User.locked_until.is_not(None), User.locked_until > now).scalar() or 0
    )
    stale_accounts = (
        db.query(func.count(User.id))
        .filter(
            User.is_active.is_(True),
            or_(
                User.last_login_at < stale_cutoff,
                (User.last_login_at.is_(None)) & (User.created_at < fresh_cutoff),
            ),
        )
        .scalar()
        or 0
    )
    return SecuritySummary(
        active_users=db.query(func.count(User.id)).filter(User.is_active.is_(True)).scalar() or 0,
        deactivated_users=db.query(func.count(User.id)).filter(User.is_active.is_(False)).scalar() or 0,
        pending_invites=db.query(func.count(UserInvite.id))
        .filter(
            UserInvite.accepted_at.is_(None),
            UserInvite.revoked_at.is_(None),
            UserInvite.expires_at > now,
        )
        .scalar()
        or 0,
        active_sessions=db.query(func.count(UserSession.id))
        .filter(UserSession.revoked_at.is_(None), UserSession.expires_at > now)
        .scalar()
        or 0,
        failed_logins_7d=db.query(func.count(AuditLog.id))
        .filter(AuditLog.action == "auth.login", AuditLog.success.is_(False), AuditLog.created_at >= since)
        .scalar()
        or 0,
        successful_logins_7d=db.query(func.count(AuditLog.id))
        .filter(AuditLog.action == "auth.login", AuditLog.success.is_(True), AuditLog.created_at >= since)
        .scalar()
        or 0,
        failed_logins_24h=db.query(func.count(AuditLog.id))
        .filter(AuditLog.action == "auth.login", AuditLog.success.is_(False), AuditLog.created_at >= day_ago)
        .scalar()
        or 0,
        locked_accounts=locked_accounts,
        stale_accounts=stale_accounts,
        sessions_expiring_24h=db.query(func.count(UserSession.id))
        .filter(
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
            UserSession.expires_at <= now + timedelta(hours=24),
        )
        .scalar()
        or 0,
        recent_events=db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(10).all(),
    )


def admin_session_response(session: UserSession, user: User) -> AdminSessionResponse:
    return AdminSessionResponse(
        **UserSessionResponse.model_validate(session).model_dump(),
        user_name=user.full_name,
        user_email=user.email,
        employee_id=user.employee_id,
        role=user.role,
    )


def list_sessions(db: Session, *, active_only: bool = True, limit: int = 200) -> list[AdminSessionResponse]:
    now = datetime.utcnow()
    query = db.query(UserSession, User).join(User, User.id == UserSession.user_id)
    if active_only:
        query = query.filter(UserSession.revoked_at.is_(None), UserSession.expires_at > now)
    rows = query.order_by(UserSession.created_at.desc()).limit(limit).all()
    return [admin_session_response(session, user) for session, user in rows]


def resolve_analytics_scope(
    db: Session,
    director: User,
    *,
    team_id: int | None = None,
    manager_id: int | None = None,
    agent_id: int | None = None,
) -> tuple[list[int], dict[str, Any]]:
    """Narrow the director's company-wide owner scope by team/manager/person."""

    base_ids = [int(owner_id) for owner_id in visible_owner_ids(db, director)]
    selected = set(base_ids)
    meta: dict[str, Any] = {}

    if team_id is not None:
        team = db.get(Team, team_id)
        if not team:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found")
        team_ids = {
            row[0]
            for row in db.query(User.id).filter(
                User.team_id == team.id,
                User.role.in_(UserRole.BUSINESS_ROLES),
            )
        }
        selected &= team_ids
        meta["team_id"] = team.id
        meta["team_name"] = team.name

    if manager_id is not None:
        manager = db.get(User, manager_id)
        if not manager or manager.role not in UserRole.MANAGER_ROLES:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Manager not found")
        selected &= set(team_member_ids(db, manager))
        meta["manager_id"] = manager.id
        meta["manager_name"] = manager.full_name

    if agent_id is not None:
        person = db.get(User, agent_id)
        if not person or person.role not in UserRole.BUSINESS_ROLES:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Individual not found")
        selected &= {person.id}
        meta["agent_id"] = person.id
        meta["individual_name"] = person.full_name

    owner_ids = [owner_id for owner_id in base_ids if owner_id in selected]
    label_parts = [meta.get("team_name"), meta.get("manager_name"), meta.get("individual_name")]
    meta["scope_label"] = " · ".join(part for part in label_parts if part) or None
    return owner_ids, meta


def build_filters(db: Session) -> OversightFilters:
    teams = db.query(Team).order_by(Team.name).all()
    users = (
        db.query(User)
        .filter(User.is_active.is_(True), User.role.in_(UserRole.BUSINESS_ROLES))
        .order_by(User.full_name)
        .all()
    )
    team_names = {team.id: team.name for team in teams}
    return OversightFilters(
        teams=[FilterOption(id=team.id, name=team.name, detail=team.department) for team in teams],
        managers=[
            FilterOption(
                id=user.id,
                name=user.full_name,
                detail=team_names.get(user.team_id) or user.role_label,
            )
            for user in users
            if user.role in UserRole.MANAGER_ROLES
        ],
        agents=[
            FilterOption(id=user.id, name=user.full_name, detail=team_names.get(user.team_id))
            for user in users
            if user.role in UserRole.AGENT_ROLES
        ],
        people=[
            FilterOption(
                id=user.id,
                name=user.full_name,
                detail=" · ".join(part for part in (user.role_label, team_names.get(user.team_id)) if part),
            )
            for user in users
        ],
    )


def _empty_metrics() -> dict[str, Any]:
    return {
        "leads": 0,
        "open_deals": 0,
        "pipeline_value": 0.0,
        "weighted_forecast": 0.0,
        "won_deals": 0,
        "lost_deals": 0,
        "won_revenue": 0.0,
        "activities_completed": 0,
        "overdue_follow_ups": 0,
        "last_activity_at": None,
    }


def _owner_metrics(
    db: Session,
    viewer: User,
    owner_ids: list[int],
    now: datetime,
) -> dict[int, dict[str, Any]]:
    metrics: dict[int, dict[str, Any]] = {owner_id: _empty_metrics() for owner_id in owner_ids}
    if not owner_ids:
        return metrics

    for owner_id, count in (
        db.query(Lead.owner_id, func.count(Lead.id))
        .filter(Lead.owner_id.in_(owner_ids), Lead.is_archived.is_(False))
        .group_by(Lead.owner_id)
        .all()
    ):
        if owner_id in metrics:
            metrics[owner_id]["leads"] = int(count or 0)

    for owner_id, count, value, weighted in (
        db.query(
            Opportunity.owner_id,
            func.count(Opportunity.id),
            func.coalesce(func.sum(Opportunity.amount), 0),
            func.coalesce(func.sum(Opportunity.amount * Opportunity.probability / 100), 0),
        )
        .filter(Opportunity.owner_id.in_(owner_ids), Opportunity.stage.in_(OPEN_STAGES))
        .group_by(Opportunity.owner_id)
        .all()
    ):
        if owner_id in metrics:
            metrics[owner_id]["open_deals"] = int(count or 0)
            metrics[owner_id]["pipeline_value"] = money(value)
            metrics[owner_id]["weighted_forecast"] = money(weighted)

    for owner_id, stage, count, value in (
        db.query(
            Opportunity.owner_id,
            Opportunity.stage,
            func.count(Opportunity.id),
            func.coalesce(func.sum(Opportunity.amount), 0),
        )
        .filter(Opportunity.owner_id.in_(owner_ids), Opportunity.stage.in_(CLOSED_STAGES))
        .group_by(Opportunity.owner_id, Opportunity.stage)
        .all()
    ):
        if owner_id not in metrics:
            continue
        if stage == OpportunityStage.WON:
            metrics[owner_id]["won_deals"] = int(count or 0)
            metrics[owner_id]["won_revenue"] = money(value)
        else:
            metrics[owner_id]["lost_deals"] = int(count or 0)

    completed_query = apply_activity_visibility(
        db.query(Activity.owner_id, func.count(Activity.id)).filter(
            Activity.owner_id.in_(owner_ids),
            Activity.is_completed.is_(True),
        ),
        Activity,
        viewer,
    )
    for owner_id, count in completed_query.group_by(Activity.owner_id).all():
        if owner_id in metrics:
            metrics[owner_id]["activities_completed"] = int(count or 0)

    overdue_query = apply_activity_visibility(
        db.query(Activity.owner_id, func.count(Activity.id)).filter(
            Activity.owner_id.in_(owner_ids),
            Activity.is_completed.is_(False),
            Activity.due_at.is_not(None),
            Activity.due_at < now,
        ),
        Activity,
        viewer,
    )
    for owner_id, count in overdue_query.group_by(Activity.owner_id).all():
        if owner_id in metrics:
            metrics[owner_id]["overdue_follow_ups"] = int(count or 0)

    activity_query = apply_activity_visibility(
        db.query(
            Activity.owner_id,
            func.max(func.coalesce(Activity.interaction_at, Activity.created_at)),
        ).filter(Activity.owner_id.in_(owner_ids)),
        Activity,
        viewer,
    )
    for owner_id, last_activity_at in activity_query.group_by(Activity.owner_id).all():
        if owner_id in metrics:
            metrics[owner_id]["last_activity_at"] = last_activity_at
    return metrics


def _combine(metrics: dict[int, dict[str, Any]], owner_ids) -> dict[str, Any]:
    combined = _empty_metrics()
    for owner_id in owner_ids:
        item = metrics.get(owner_id)
        if not item:
            continue
        for key in (
            "leads",
            "open_deals",
            "pipeline_value",
            "weighted_forecast",
            "won_deals",
            "lost_deals",
            "won_revenue",
            "activities_completed",
            "overdue_follow_ups",
        ):
            combined[key] += item.get(key) or 0
        last = item.get("last_activity_at")
        if last and (combined["last_activity_at"] is None or last > combined["last_activity_at"]):
            combined["last_activity_at"] = last
    return combined


def _win_rate(won: int, lost: int) -> float:
    decided = won + lost
    return round(won / decided * 100, 1) if decided else 0.0


def build_centralized_performance(
    db: Session,
    director: User,
    *,
    team_id: int | None = None,
    manager_id: int | None = None,
    agent_id: int | None = None,
    now: datetime | None = None,
) -> CentralizedPerformance:
    now = now or datetime.utcnow()
    owner_ids, meta = resolve_analytics_scope(
        db,
        director,
        team_id=team_id,
        manager_id=manager_id,
        agent_id=agent_id,
    )
    scoped_user = ScopeUser(director, owner_ids, label=meta.get("scope_label"))
    users = (
        db.query(User).filter(User.id.in_(owner_ids)).order_by(User.full_name).all()
        if owner_ids
        else []
    )
    all_users = db.query(User).all()
    user_names = {user.id: user.full_name for user in all_users}
    teams = db.query(Team).all()
    team_names = {team.id: team.name for team in teams}
    team_managers = {team.id: team.manager_id for team in teams}

    metrics = _owner_metrics(db, director, owner_ids, now)

    by_team_rows: list[TeamPerformanceRow] = []
    grouped: dict[int | None, list[int]] = defaultdict(list)
    for user in users:
        if user.role in UserRole.BUSINESS_ROLES:
            grouped[user.team_id].append(user.id)
    for group_team_id, member_ids in grouped.items():
        combined = _combine(metrics, member_ids)
        team_manager_id = team_managers.get(group_team_id) if group_team_id else None
        by_team_rows.append(
            TeamPerformanceRow(
                team_id=group_team_id,
                team=team_names.get(group_team_id, "Unassigned") if group_team_id else "Unassigned",
                manager=user_names.get(team_manager_id) if team_manager_id else None,
                members=len(member_ids),
                leads=combined["leads"],
                open_deals=combined["open_deals"],
                pipeline_value=round(combined["pipeline_value"], 2),
                won_deals=combined["won_deals"],
                lost_deals=combined["lost_deals"],
                won_revenue=round(combined["won_revenue"], 2),
                win_rate=_win_rate(combined["won_deals"], combined["lost_deals"]),
                activities_completed=combined["activities_completed"],
                overdue_follow_ups=combined["overdue_follow_ups"],
            )
        )
    by_team_rows.sort(key=lambda row: (row.won_revenue, row.pipeline_value), reverse=True)

    by_manager_rows: list[ManagerPerformanceRow] = []
    for manager in users:
        if manager.role not in UserRole.MANAGER_ROLES:
            continue
        manager_scope = [owner_id for owner_id in team_member_ids(db, manager) if owner_id in set(owner_ids)]
        combined = _combine(metrics, manager_scope)
        by_manager_rows.append(
            ManagerPerformanceRow(
                user_id=manager.id,
                name=manager.full_name,
                team=team_names.get(manager.team_id),
                members=len(manager_scope),
                leads=combined["leads"],
                open_deals=combined["open_deals"],
                pipeline_value=round(combined["pipeline_value"], 2),
                won_deals=combined["won_deals"],
                lost_deals=combined["lost_deals"],
                won_revenue=round(combined["won_revenue"], 2),
                win_rate=_win_rate(combined["won_deals"], combined["lost_deals"]),
                overdue_follow_ups=combined["overdue_follow_ups"],
            )
        )
    by_manager_rows.sort(key=lambda row: (row.won_revenue, row.pipeline_value), reverse=True)

    by_individual_rows: list[IndividualPerformanceRow] = []
    for user in users:
        item = metrics.get(user.id, _empty_metrics())
        by_individual_rows.append(
            IndividualPerformanceRow(
                user_id=user.id,
                name=user.full_name,
                role=user.role,
                role_label=user.role_label,
                team=team_names.get(user.team_id),
                manager=user_names.get(user.manager_id),
                is_active=user.is_active,
                leads=item["leads"],
                open_deals=item["open_deals"],
                pipeline_value=round(item["pipeline_value"], 2),
                won_deals=item["won_deals"],
                lost_deals=item["lost_deals"],
                won_revenue=round(item["won_revenue"], 2),
                win_rate=_win_rate(item["won_deals"], item["lost_deals"]),
                activities_completed=item["activities_completed"],
                overdue_follow_ups=item["overdue_follow_ups"],
                last_activity_at=item["last_activity_at"],
            )
        )
    by_individual_rows.sort(key=lambda row: (row.won_revenue, row.pipeline_value), reverse=True)

    total = _combine(metrics, owner_ids)
    stalled = len(stalled_deals(db, scoped_user, limit=1000)) if owner_ids else 0
    it_metrics = it_pipeline_metrics(db, scoped_user, now=now) if owner_ids else {
        "renewals_due_90d": 0,
        "tenders_due_30d": 0,
    }
    totals = PerformanceTotals(
        people=len(users),
        teams=len({user.team_id for user in users if user.team_id is not None}),
        managers=sum(1 for user in users if user.role in UserRole.MANAGER_ROLES),
        agents=sum(1 for user in users if user.role in UserRole.AGENT_ROLES),
        leads=total["leads"],
        open_deals=total["open_deals"],
        pipeline_value=round(total["pipeline_value"], 2),
        weighted_forecast=round(total["weighted_forecast"], 2),
        won_deals=total["won_deals"],
        lost_deals=total["lost_deals"],
        won_revenue=round(total["won_revenue"], 2),
        win_rate=_win_rate(total["won_deals"], total["lost_deals"]),
        activities_completed=total["activities_completed"],
        overdue_follow_ups=total["overdue_follow_ups"],
        stalled_deals=stalled,
        renewals_due_90d=it_metrics.get("renewals_due_90d", 0),
        tenders_due_30d=it_metrics.get("tenders_due_30d", 0),
    )
    scope = PerformanceScope(
        team_id=meta.get("team_id"),
        manager_id=meta.get("manager_id"),
        agent_id=meta.get("agent_id"),
        team_name=meta.get("team_name"),
        manager_name=meta.get("manager_name"),
        individual_name=meta.get("individual_name"),
        owner_count=len(owner_ids),
    )
    return CentralizedPerformance(
        as_of=now,
        scope=scope,
        totals=totals,
        by_team=by_team_rows,
        by_manager=by_manager_rows,
        by_individual=by_individual_rows,
    )


def build_authorization_overview(db: Session) -> AuthorizationOverview:
    users = db.query(User).order_by(User.full_name).all()
    teams = {team.id: team.name for team in db.query(Team).all()}
    names = {user.id: user.full_name for user in users}

    active_counts: dict[str, int] = defaultdict(int)
    for user in users:
        if user.is_active:
            active_counts[user.role] += 1

    scope_text = {
        UserRole.IT_ADMIN: ("No customer records", "No customer records"),
        UserRole.SALES_DIRECTOR: ("All business teams and records", "All customer records (any business owner)"),
        UserRole.ADMIN: ("Assigned team", "Assigned team"),
        UserRole.SALES_MANAGER: ("Assigned team", "Assigned team"),
        UserRole.SALES_ADMIN: ("Assigned team", "Assigned team"),
        UserRole.SALES_REPRESENTATIVE: ("Own records only", "Own records only"),
    }
    role_values = list(UserRole.ALL)
    for user in users:
        if user.role not in role_values:
            role_values.append(user.role)
    roles = [
        AuthorizationRoleSummary(
            role=role,
            label=UserRole.LABELS.get(role, role),
            active_users=active_counts.get(role, 0),
            read_scope=scope_text.get(role, ("No customer records", "No customer records"))[0],
            write_scope=scope_text.get(role, ("No customer records", "No customer records"))[1],
            can_manage_team=role in UserRole.SALES_OVERSIGHT_ROLES,
            private_notes="Author only",
        )
        for role in role_values
    ]

    rows = [
        AuthorizationUserRow(
            id=user.id,
            full_name=user.full_name,
            email=user.email,
            role=user.role,
            role_label=user.role_label,
            team=teams.get(user.team_id),
            manager=names.get(user.manager_id),
            is_active=user.is_active,
            visible_owners=len(visible_owner_ids(db, user)),
            can_write_customers=can_write_customers(user),
            can_manage_team_data=can_manage_team_data(user),
            can_read_all=can_read_all(user),
            private_notes="Author only",
            last_login_at=user.last_login_at,
        )
        for user in users
    ]

    capabilities = [
        OversightCapability(
            key="company_records",
            label="Company-wide customer records",
            detail="Read and update leads, contacts, companies, opportunities, activities, and reports owned by any business-role user.",
        ),
        OversightCapability(
            key="assignments",
            label="Cross-team assignments",
            detail="Reassign customer records to any active business-role owner, including managers and agents in any team.",
        ),
        OversightCapability(
            key="analytics",
            label="Centralized performance analytics",
            detail="Compare overall, team, manager, and individual performance with filters by team, manager, or individual.",
        ),
        OversightCapability(
            key="reports",
            label="Filtered reporting",
            detail="Generate periodic reports for a team, manager, or individual and export them as CSV with audit logging.",
        ),
        OversightCapability(
            key="audit",
            label="Audit trail",
            detail="Review login, write, report-export, assignment, and oversight actions retained for at least one year.",
        ),
        OversightCapability(
            key="security",
            label="Security oversight",
            detail="Review sign-in health, inspect active sessions, and revoke sessions for business-user accounts. Superadmin and other Sales Director accounts stay protected from revocation by this role.",
        ),
        OversightCapability(
            key="privacy",
            label="Privacy boundaries",
            detail="Private notes and encrypted chat content remain author-only; oversight never reveals another user's private notes or chat keys.",
        ),
        OversightCapability(
            key="accounts",
            label="Account administration",
            detail="Creating accounts, changing roles, resetting passwords, and managing teams or invitations stays with the Superadmin.",
        ),
    ]
    return AuthorizationOverview(roles=roles, users=rows, capabilities=capabilities)
