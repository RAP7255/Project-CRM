from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Iterable

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.access import apply_owner_scope
from app.models.activity import Activity, ActivityType
from app.models.lead import Lead
from app.models.notification import Notification, NotificationPreference
from app.models.opportunity import Opportunity, OpportunityStage
from app.models.team import Team
from app.models.user import User
from app.services.email_outbox import queue_notification_email, recent_email_exists

EVENTS: dict[str, dict] = {
    "client.created": {"label": "New client added", "severity": "info"},
    "lead.assigned": {"label": "Lead assigned or reassigned", "severity": "info"},
    "lead.updated": {"label": "Lead updated", "severity": "info"},
    "lead.converted": {"label": "Lead converted", "severity": "success"},
    "lead.status_reversed": {"label": "Lead status reversed", "severity": "warning"},
    "chat.message": {"label": "New secure chat message", "severity": "info"},
    "chat.group_created": {"label": "Added to a group chat", "severity": "info"},
    "deal.created": {"label": "New opportunity", "severity": "info"},
    "deal.won": {"label": "Deal won", "severity": "success"},
    "deal.lost": {"label": "Deal lost", "severity": "warning"},
    "deal.stalled": {"label": "High-value deal stalled", "severity": "warning"},
    "renewal.due": {"label": "Renewal due", "severity": "warning"},
    "tender.due": {"label": "Tender deadline due", "severity": "warning"},
    "follow_up.due": {"label": "Follow-up due", "severity": "info"},
    "follow_up.overdue": {"label": "Follow-up overdue", "severity": "warning"},
    "reminder.created": {"label": "Shared reminder created", "severity": "info"},
    "invite.accepted": {"label": "Invitation accepted", "severity": "success"},
    "digest.daily": {"label": "Daily digest", "severity": "info"},
    "digest.weekly": {"label": "Weekly digest", "severity": "info"},
}

DEFAULT_CHANNELS = {"in_app": True, "email": False}
EMAIL_THROTTLE_SECONDS = 60


def manager_ids(db: Session, user: User) -> set[int]:
    """The user's own manager(s), never another team's manager.

    A direct-report link is only honoured when both people belong to the same
    team (or the user or manager has no team yet). This keeps notifications
    consistent with the record-visibility rules.
    """

    ids: set[int] = set()
    if user.manager_id:
        manager = db.get(User, user.manager_id)
        if manager and (
            user.team_id is None
            or manager.team_id is None
            or manager.team_id == user.team_id
        ):
            ids.add(manager.id)
    if user.team_id:
        team = db.get(Team, user.team_id)
        if team and team.manager_id:
            ids.add(team.manager_id)
    ids.discard(user.id)
    return ids


def preference_enabled(db: Session, user_id: int, event: str, channel: str = "in_app") -> bool:
    preference = (
        db.query(NotificationPreference)
        .filter(
            NotificationPreference.user_id == user_id,
            NotificationPreference.event == event,
            NotificationPreference.channel == channel,
        )
        .first()
    )
    if preference is not None:
        return preference.enabled
    return DEFAULT_CHANNELS.get(channel, False)


def notify(
    db: Session,
    user_ids: Iterable[int],
    *,
    event: str,
    title: str,
    body: str | None = None,
    kind: str = "system",
    entity_type: str | None = None,
    entity_id: int | None = None,
    link: str | None = None,
    severity: str | None = None,
    dedupe_hours: int | None = None,
) -> list[Notification]:
    created: list[Notification] = []
    severity = severity or EVENTS.get(event, {}).get("severity", "info")
    since = datetime.utcnow() - timedelta(hours=dedupe_hours) if dedupe_hours is not None else None

    for user_id in {int(uid) for uid in user_ids if uid}:
        if since is not None:
            query = db.query(Notification.id).filter(
                Notification.user_id == user_id,
                Notification.event == event,
                Notification.created_at >= since,
            )
            if entity_type:
                query = query.filter(Notification.entity_type == entity_type)
            if entity_id is not None:
                query = query.filter(Notification.entity_id == entity_id)
            if query.first():
                continue

        if preference_enabled(db, user_id, event, "in_app"):
            notification = Notification(
                user_id=user_id,
                title=title,
                body=body,
                kind=kind,
                event=event,
                channel="in_app",
                severity=severity,
                entity_type=entity_type,
                entity_id=entity_id,
                link=link,
            )
            db.add(notification)
            created.append(notification)

        if preference_enabled(db, user_id, event, "email"):
            user = db.get(User, user_id)
            # Events without a dedupe window still get a short flood guard so a
            # burst of activity cannot generate one email per record.
            email_since = since or datetime.utcnow() - timedelta(seconds=EMAIL_THROTTLE_SECONDS)
            if user and user.email and not recent_email_exists(
                db,
                user_id=user_id,
                event=event,
                entity_type=entity_type,
                entity_id=entity_id,
                since=email_since,
            ):
                queue_notification_email(
                    db,
                    user,
                    event=event,
                    title=title,
                    body=body,
                    link=link,
                    entity_type=entity_type,
                    entity_id=entity_id,
                )
                # Autoflush is disabled; flush so later calls in the same
                # transaction honour the throttle above.
                db.flush()
    return created


def notify_client_created(db: Session, lead: Lead, actor: User) -> list[Notification]:
    """Notify only the lead owner and their own Manager with relevant wording.

    Lead notifications are deliberately not broadcast to every manager. That
    avoids exposing one manager's client activity to another manager's team.
    """

    if not lead.owner_id:
        return []
    owner = db.get(User, lead.owner_id)
    if not owner:
        return []

    lead_name = f"{lead.first_name} {lead.last_name}"
    common = {
        "event": "client.created",
        "kind": "lead",
        "entity_type": "lead",
        "entity_id": lead.id,
        "link": f"/leads/{lead.id}",
        "dedupe_hours": 1,
    }
    created: list[Notification] = []
    owner_title = f"New lead added: {lead_name}" if actor.id == owner.id else f"New lead assigned by {actor.full_name}: {lead_name}"
    created.extend(
        notify(
            db,
            {owner.id},
            title=owner_title,
            body=f"Source: {lead.source or 'not recorded'}. Review and schedule the next step.",
            **common,
        )
    )
    manager_recipients = manager_ids(db, owner)
    if manager_recipients:
        created.extend(
            notify(
                db,
                manager_recipients,
                title=f"{owner.full_name} added a lead: {lead_name}",
                body=f"Source: {lead.source or 'not recorded'}. This lead belongs to your team.",
                **common,
            )
        )
    return created


def notify_assignment(db: Session, entity_type: str, entity_id: int, owner: User, previous_owner_id: int | None) -> list[Notification]:
    recipients = {owner.id} | manager_ids(db, owner)
    links = {
        "lead": f"/leads/{entity_id}",
        "contact": f"/contacts/{entity_id}",
        "activity": f"/activities?activity={entity_id}",
        "opportunity": f"/pipeline?deal={entity_id}",
    }
    return notify(
        db,
        recipients,
        event="lead.assigned",
        title=f"{entity_type.capitalize()} assigned to you",
        body=f"Assigned by {'the system' if previous_owner_id is None else 'a manager'}.",
        kind=entity_type,
        entity_type=entity_type,
        entity_id=entity_id,
        link=links.get(entity_type, "/"),
        dedupe_hours=1,
    )


def scan_overdue_and_stalled(db: Session) -> dict[str, int]:
    now = datetime.utcnow()
    overdue = (
        db.query(Activity)
        .filter(
            Activity.is_completed.is_(False),
            or_(
                (Activity.due_at.is_not(None)) & (Activity.due_at <= now),
                (Activity.follow_up_at.is_not(None)) & (Activity.follow_up_at <= now),
            ),
        )
        .all()
    )
    created = 0
    for activity in overdue:
        owner = db.get(User, activity.owner_id)
        if not owner:
            continue
        recipients = {owner.id}
        if activity.visibility != "private":
            recipients |= manager_ids(db, owner)
        created += len(
            notify(
                db,
                recipients,
                event="follow_up.overdue",
                title=f"Overdue follow-up: {activity.subject}",
                body="This customer interaction is past its due date.",
                kind="reminder",
                entity_type="activity",
                entity_id=activity.id,
                link=f"/activities?activity={activity.id}",
                dedupe_hours=24,
            )
        )

    high_value = Decimal("100000")
    stalled_deals = (
        db.query(Opportunity)
        .filter(
            Opportunity.stage.notin_([OpportunityStage.WON, OpportunityStage.LOST]),
            or_(
                Opportunity.updated_at <= now - timedelta(days=14),
                (Opportunity.expected_close_date.is_not(None)) & (Opportunity.expected_close_date < now),
            ),
            func.coalesce(Opportunity.amount, 0) >= high_value,
        )
        .all()
    )
    for deal in stalled_deals:
        owner = db.get(User, deal.owner_id) if deal.owner_id else None
        if not owner:
            continue
        recipients = {owner.id} | manager_ids(db, owner)
        created += len(
            notify(
                db,
                recipients,
                event="deal.stalled",
                title=f"High-value deal stalled: {deal.name}",
                body=f"No movement for 14+ days or the close date has passed. Value: {deal.amount}.",
                kind="opportunity",
                entity_type="opportunity",
                entity_id=deal.id,
                link=f"/pipeline?deal={deal.id}",
                dedupe_hours=24 * 7,
            )
        )

    # IT renewal and tender deadlines: alert the owner and their own manager
    # only. Renewals can sit on won/active contracts, so they are not limited to
    # open stages; tender deadlines only matter while the bid is open.
    open_stages = (
        OpportunityStage.QUALIFICATION,
        OpportunityStage.PROPOSAL,
        OpportunityStage.NEGOTIATION,
    )
    renewal_window_start = now - timedelta(days=90)
    window_start = now - timedelta(days=30)
    window_end = now + timedelta(days=30)
    deadline_deals = (
        db.query(Opportunity)
        .filter(
            or_(
                (Opportunity.renewal_date.is_not(None))
                & (Opportunity.renewal_date >= renewal_window_start)
                & (Opportunity.renewal_date <= window_end)
                & (Opportunity.stage != OpportunityStage.LOST),
                (Opportunity.tender_due_date.is_not(None))
                & (Opportunity.tender_due_date >= window_start)
                & (Opportunity.tender_due_date <= window_end)
                & (Opportunity.stage.in_(open_stages)),
            ),
        )
        .all()
    )
    renewal_alerts = 0
    tender_alerts = 0
    for deal in deadline_deals:
        owner = db.get(User, deal.owner_id) if deal.owner_id else None
        if not owner:
            continue
        recipients = {owner.id} | manager_ids(db, owner)
        if (
            deal.renewal_date is not None
            and renewal_window_start <= deal.renewal_date <= window_end
            and deal.stage != OpportunityStage.LOST
        ):
            days = (deal.renewal_date.date() - now.date()).days
            renewal_alerts += 1
            created += len(
                notify(
                    db,
                    recipients,
                    event="renewal.due",
                    title=("Renewal overdue: " if days < 0 else f"Renewal in {days} day(s): ") + deal.name,
                    body=f"Renewal date {deal.renewal_date:%d %b %Y}. Value: {deal.amount or 'not set'}.",
                    kind="opportunity",
                    entity_type="opportunity",
                    entity_id=deal.id,
                    link=f"/pipeline?deal={deal.id}",
                    dedupe_hours=24 * 7,
                )
            )
        if (
            deal.tender_due_date is not None
            and window_start <= deal.tender_due_date <= window_end
            and deal.stage in open_stages
        ):
            days = (deal.tender_due_date.date() - now.date()).days
            tender_alerts += 1
            created += len(
                notify(
                    db,
                    recipients,
                    event="tender.due",
                    title=("Tender deadline passed: " if days < 0 else f"Tender deadline in {days} day(s): ") + deal.name,
                    body=f"Submit by {deal.tender_due_date:%d %b %Y}. Value: {deal.amount or 'not set'}.",
                    kind="opportunity",
                    entity_type="opportunity",
                    entity_id=deal.id,
                    link=f"/pipeline?deal={deal.id}",
                    dedupe_hours=24 * 7,
                )
            )
    return {
        "overdue_reminders": len(overdue),
        "stalled_deals": len(stalled_deals),
        "renewal_alerts": renewal_alerts,
        "tender_alerts": tender_alerts,
        "notifications_created": created,
    }


def _digest_body(db: Session, period: str, start: datetime, user: User) -> str:
    lead_query = apply_owner_scope(db.query(func.count(Lead.id)).filter(Lead.created_at >= start, Lead.is_archived.is_(False)), Lead.owner_id, db, user)
    activity_query = db.query(func.count(Activity.id)).filter(Activity.completed_at >= start, Activity.is_completed.is_(True))
    activity_query = apply_owner_scope(activity_query, Activity.owner_id, db, user)
    opportunity_query = db.query(func.count(Opportunity.id)).filter(Opportunity.created_at >= start)
    opportunity_query = apply_owner_scope(opportunity_query, Opportunity.owner_id, db, user)
    lead_count = lead_query.scalar() or 0
    meetings = activity_query.filter(Activity.type == ActivityType.MEETING).scalar() or 0
    follow_ups_done = activity_query.filter(Activity.type.in_([ActivityType.FOLLOW_UP, ActivityType.TASK])).scalar() or 0
    overdue_query = db.query(func.count(Activity.id)).filter(Activity.is_completed.is_(False), Activity.due_at.is_not(None), Activity.due_at < datetime.utcnow())
    overdue = apply_owner_scope(overdue_query, Activity.owner_id, db, user).scalar() or 0
    new_deals = opportunity_query.scalar() or 0
    won_query = apply_owner_scope(db.query(func.count(Opportunity.id)).filter(Opportunity.stage == OpportunityStage.WON, Opportunity.updated_at >= start), Opportunity.owner_id, db, user)
    lost_query = apply_owner_scope(db.query(func.count(Opportunity.id)).filter(Opportunity.stage == OpportunityStage.LOST, Opportunity.updated_at >= start), Opportunity.owner_id, db, user)
    revenue_query = apply_owner_scope(db.query(func.coalesce(func.sum(Opportunity.amount), 0)).filter(Opportunity.stage == OpportunityStage.WON, Opportunity.updated_at >= start), Opportunity.owner_id, db, user)
    won = won_query.scalar() or 0
    lost = lost_query.scalar() or 0
    revenue = revenue_query.scalar() or 0
    label = "Daily" if period == "daily" else "Weekly"
    return (
        f"{label} digest\n"
        f"New leads: {lead_count}\n"
        f"Meetings completed: {meetings}\n"
        f"Follow-ups completed: {follow_ups_done}\n"
        f"Overdue follow-ups: {overdue}\n"
        f"New opportunities: {new_deals}\n"
        f"Deals won / lost: {won} / {lost}\n"
        f"Won revenue: {revenue}"
    )


def send_digests(db: Session, period: str = "daily") -> dict[str, int]:
    now = datetime.utcnow()
    start = now - timedelta(days=1 if period == "daily" else 7)
    event = "digest.daily" if period == "daily" else "digest.weekly"
    recipients = db.query(User).filter(User.is_active.is_(True)).all()
    created = 0
    for user in recipients:
        created += len(
            notify(
                db,
                [user.id],
                event=event,
                title=f"{period.capitalize()} CRM digest",
                body=_digest_body(db, period, start, user),
                kind="digest",
                link="/reports",
                dedupe_hours=20 if period == "daily" else 24 * 6,
            )
        )
    return {"period": period, "recipients": len(recipients), "notifications_created": created}


def maybe_send_scheduled_digests(db: Session) -> dict[str, int] | None:
    now = datetime.utcnow()
    if now.hour < 8:
        return None
    daily = (
        db.query(Notification.id)
        .filter(Notification.event == "digest.daily", Notification.created_at >= now.replace(hour=0, minute=0, second=0, microsecond=0))
        .first()
    )
    if not daily:
        return send_digests(db, "daily")
    if now.weekday() == 0:
        weekly = (
            db.query(Notification.id)
            .filter(Notification.event == "digest.weekly", Notification.created_at >= now - timedelta(days=7))
            .first()
        )
        if not weekly:
            return send_digests(db, "weekly")
    return None
