"""Seed realistic in-app notifications for every workspace role."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.models.activity import Activity
from app.models.lead import Lead
from app.models.notification import Notification
from app.models.opportunity import Opportunity, OpportunityStage
from app.models.user import User

AGENT_SLUGS = [
    "prachi_kumbhar",
    "aryan_nikam",
    "purva_patil",
    "tanvi_patil",
    "soham_mane",
    "omkar_bagade",
    "audumbar_sawant",
    "saish_patil",
    "shivraj_patil",
    "omkar_jadhav",
]


def _hours_since(now, value) -> float:
    return max(0.25, (now - value).total_seconds() / 3600)


def _make(
    *,
    user_id: int,
    title: str,
    body: str,
    event: str,
    kind: str,
    severity: str,
    now,
    hours_ago: float,
    is_read: bool,
    entity_type: str | None = None,
    entity_id: int | None = None,
    link: str | None = None,
) -> Notification:
    return Notification(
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
        is_read=is_read,
        created_at=now - timedelta(hours=hours_ago),
    )


def provision_notifications(db: Session, context: dict[str, Any]) -> list[Notification]:
    now = context["now"]
    users: dict[str, User] = context["users"]
    leads_by_agent: dict[int, list[Lead]] = defaultdict(list)
    for lead in context["leads"].values():
        leads_by_agent[lead.owner_id].append(lead)
    opps_by_agent: dict[int, list[Opportunity]] = defaultdict(list)
    for opportunity in context["opportunities"]:
        opps_by_agent[opportunity.owner_id].append(opportunity)
    activities_by_owner: dict[int, list[Activity]] = defaultdict(list)
    for activity in context["activities"]:
        activities_by_owner[activity.owner_id].append(activity)

    notifications: list[Notification] = []

    # System accounts receive administrative confirmations and reminders.
    for slug, offset in (("nexus", 1), ("rajvardhan_pilankar", 2), ("swroop_waydende", 3)):
        user = users[slug]
        notifications.extend(
            [
                _make(
                    user_id=user.id,
                    title="Workspace refresh complete",
                    body="The sales workspace records and team structure have been refreshed and verified.",
                    event="digest.daily",
                    kind="system",
                    severity="info",
                    now=now,
                    hours_ago=30 + offset,
                    is_read=True,
                    link="/dashboard",
                ),
                _make(
                    user_id=user.id,
                    title="Access review reminder",
                    body="Review active sessions and recent sign-in activity from the oversight console.",
                    event="digest.daily",
                    kind="security",
                    severity="info",
                    now=now,
                    hours_ago=10 + offset,
                    is_read=slug == "nexus",
                    entity_type="user",
                    entity_id=user.id,
                    link="/oversight",
                ),
            ]
        )

    # Sales Director: company-wide performance, report, and escalations.
    director = users["anish_sontakke"]
    notifications.extend(
        [
            _make(
                user_id=director.id,
                title="Quarterly company report is ready",
                body="Company-wide pipeline, solution mix, and team performance are ready for review.",
                event="digest.weekly",
                kind="report",
                severity="success",
                now=now,
                hours_ago=6,
                is_read=False,
                link="/reports",
            ),
            _make(
                user_id=director.id,
                title="Follow-ups overdue across both teams",
                body="Ten planned follow-ups have passed their due time. Review the overdue list with managers.",
                event="follow_up.overdue",
                kind="activity",
                severity="warning",
                now=now,
                hours_ago=8,
                is_read=False,
                link="/activities",
            ),
            _make(
                user_id=director.id,
                title="New secure chat message from Ritesh Deshpande",
                body="Open chat to read the message.",
                event="chat.message",
                kind="chat",
                severity="info",
                now=now,
                hours_ago=12,
                is_read=False,
                entity_type="conversation",
                entity_id=None,
                link="/chat",
            ),
            _make(
                user_id=director.id,
                title="Deal won: Core Banking API Gateway & Loan Origination",
                body="Sahyadri Financial Services closed a INR 68.5 lakh software licensing deal.",
                event="deal.won",
                kind="deal",
                severity="success",
                now=now,
                hours_ago=96,
                is_read=True,
                entity_type="opportunity",
                entity_id=next(opp.id for opp in context["opportunities"] if opp.name.startswith("Core Banking")),
                link="/pipeline",
            ),
            _make(
                user_id=director.id,
                title="Stalled high-value deal needs review",
                body="Textile ERP Modernisation has had no recorded movement for four weeks.",
                event="deal.stalled",
                kind="deal",
                severity="warning",
                now=now,
                hours_ago=120,
                is_read=True,
                entity_type="opportunity",
                entity_id=next(opp.id for opp in context["opportunities"] if opp.name.startswith("Textile ERP")),
                link="/pipeline",
            ),
            _make(
                user_id=director.id,
                title="Renewal due within 30 days",
                body="Telangana Fintech Labs has an Identity Governance & API Security renewal coming up.",
                event="renewal.due",
                kind="deal",
                severity="warning",
                now=now,
                hours_ago=150,
                is_read=True,
                link="/pipeline",
            ),
            _make(
                user_id=director.id,
                title="Weekly pipeline digest",
                body="Won revenue, open pipeline, and overdue follow-ups are summarised in your dashboard.",
                event="digest.weekly",
                kind="digest",
                severity="info",
                now=now,
                hours_ago=170,
                is_read=True,
                link="/dashboard",
            ),
        ]
    )

    # Managers: team activity, pipeline movement, and chat updates.
    for manager_slug, notify_offset in (("ritesh_deshpande", 0), ("karan_khabale", 5)):
        manager = users[manager_slug]
        team_agents = context["team_agents"]["enterprise" if manager_slug == "ritesh_deshpande" else "digital"]
        team_leads = [lead for agent in team_agents for lead in leads_by_agent.get(agent.id, [])]
        team_opps = [opp for agent in team_agents for opp in opps_by_agent.get(agent.id, [])]
        recent_lead = sorted(team_leads, key=lambda lead: lead.created_at, reverse=True)[0]
        open_deal = next(opp for opp in team_opps if opp.stage == OpportunityStage.NEGOTIATION)
        won_deal = max((opp for opp in team_opps if opp.stage == OpportunityStage.WON), key=lambda opp: opp.updated_at)
        lost_deal = max((opp for opp in team_opps if opp.stage == OpportunityStage.LOST), key=lambda opp: opp.updated_at)
        lead_hours = _hours_since(now, recent_lead.created_at) + 0.5
        won_hours = _hours_since(now, won_deal.updated_at) + 0.2
        lost_hours = _hours_since(now, lost_deal.updated_at) + 0.2
        open_hours = _hours_since(now, open_deal.created_at) + 1
        reminders = [
            _make(
                user_id=manager.id,
                title=f"New lead added: {recent_lead.first_name} {recent_lead.last_name}",
                body=f"{recent_lead.company.name if recent_lead.company else 'A customer'} came in through {recent_lead.source}.",
                event="client.created",
                kind="lead",
                severity="info",
                now=now,
                hours_ago=lead_hours,
                is_read=lead_hours > 24,
                entity_type="lead",
                entity_id=recent_lead.id,
                link=f"/leads/{recent_lead.id}",
            ),
            _make(
                user_id=manager.id,
                title=f"Follow-up overdue for {open_deal.name}",
                body="A planned follow-up on this opportunity has passed its due time.",
                event="follow_up.overdue",
                kind="activity",
                severity="warning",
                now=now,
                hours_ago=5 + notify_offset,
                is_read=False,
                entity_type="opportunity",
                entity_id=open_deal.id,
                link="/activities",
            ),
            _make(
                user_id=manager.id,
                title=f"New secure chat message in team chat",
                body="Open chat to read the message and share an update.",
                event="chat.message",
                kind="chat",
                severity="info",
                now=now,
                hours_ago=9 + notify_offset,
                is_read=False,
                link="/chat",
            ),
            _make(
                user_id=manager.id,
                title=f"Deal won: {won_deal.name}",
                body=f"{won_deal.company.name if won_deal.company else 'Customer'} closed a deal worth INR {float(won_deal.amount):,.0f}.",
                event="deal.won",
                kind="deal",
                severity="success",
                now=now,
                hours_ago=won_hours,
                is_read=True,
                entity_type="opportunity",
                entity_id=won_deal.id,
                link="/pipeline",
            ),
            _make(
                user_id=manager.id,
                title=f"Deal lost: {lost_deal.name}",
                body=f"Lost reason: {lost_deal.lost_reason or 'Not recorded'}.",
                event="deal.lost",
                kind="deal",
                severity="warning",
                now=now,
                hours_ago=lost_hours,
                is_read=True,
                entity_type="opportunity",
                entity_id=lost_deal.id,
                link="/pipeline",
            ),
            _make(
                user_id=manager.id,
                title="Open opportunity needs coaching review",
                body=f"{open_deal.name} has a pending commercial step with the customer.",
                event="deal.created",
                kind="deal",
                severity="info",
                now=now,
                hours_ago=open_hours,
                is_read=True,
                entity_type="opportunity",
                entity_id=open_deal.id,
                link="/cockpit",
            ),
            _make(
                user_id=manager.id,
                title="Team report generated",
                body="The monthly team report is available for review and CSV export.",
                event="digest.weekly",
                kind="report",
                severity="info",
                now=now,
                hours_ago=110 + notify_offset,
                is_read=True,
                link="/reports",
            ),
        ]
        notifications.extend(reminders)

    # Agents: their own leads, deals, follow-ups, and chat.
    for index, slug in enumerate(AGENT_SLUGS):
        agent = users[slug]
        agent_leads = sorted(leads_by_agent.get(agent.id, []), key=lambda lead: lead.created_at, reverse=True)
        agent_opps = opps_by_agent.get(agent.id, [])
        agent_activities = activities_by_owner.get(agent.id, [])
        open_opp = next(
            opp for opp in agent_opps if opp.stage in (OpportunityStage.NEGOTIATION, OpportunityStage.PROPOSAL, OpportunityStage.QUALIFICATION)
        )
        won_opp = next(opp for opp in agent_opps if opp.stage == OpportunityStage.WON)
        lost_opp = next(opp for opp in agent_opps if opp.stage == OpportunityStage.LOST)
        pending = next(activity for activity in agent_activities if not activity.is_completed and activity.due_at and activity.due_at > now)
        overdue = next(activity for activity in agent_activities if not activity.is_completed and activity.due_at and activity.due_at <= now)
        newest_lead = agent_leads[0]
        group_spec = context.get("team_group_by_slug", {}).get(slug)
        lead_hours = _hours_since(now, newest_lead.created_at) + 0.5
        won_hours = _hours_since(now, won_opp.updated_at) + 0.2
        lost_hours = _hours_since(now, lost_opp.updated_at) + 0.2
        open_hours = _hours_since(now, open_opp.created_at) + 1

        notifications.extend(
            [
                _make(
                    user_id=agent.id,
                    title=f"Follow-up overdue: {overdue.subject}",
                    body="Open the activity to reschedule or record the outcome.",
                    event="follow_up.overdue",
                    kind="activity",
                    severity="warning",
                    now=now,
                    hours_ago=1 + index * 0.2,
                    is_read=False,
                    entity_type="activity",
                    entity_id=overdue.id,
                    link=f"/activities?activity={overdue.id}",
                ),
                _make(
                    user_id=agent.id,
                    title=f"Follow-up due: {pending.subject}",
                    body="A planned follow-up is coming up. Review the next action before the due time.",
                    event="follow_up.due",
                    kind="activity",
                    severity="info",
                    now=now,
                    hours_ago=3 + index * 0.2,
                    is_read=False,
                    entity_type="activity",
                    entity_id=pending.id,
                    link=f"/activities?activity={pending.id}",
                ),
                _make(
                    user_id=agent.id,
                    title="New secure chat message",
                    body="Open chat to read the message.",
                    event="chat.message",
                    kind="chat",
                    severity="info",
                    now=now,
                    hours_ago=5 + index * 0.1,
                    is_read=False,
                    link="/chat",
                ),
                _make(
                    user_id=agent.id,
                    title=f"New lead added: {newest_lead.first_name} {newest_lead.last_name}",
                    body=f"Source: {newest_lead.source}. Review the background and schedule the first conversation.",
                    event="client.created",
                    kind="lead",
                    severity="info",
                    now=now,
                    hours_ago=lead_hours,
                    is_read=lead_hours > 24,
                    entity_type="lead",
                    entity_id=newest_lead.id,
                    link=f"/leads/{newest_lead.id}",
                ),
                _make(
                    user_id=agent.id,
                    title=f"Deal won: {won_opp.name}",
                    body=f"{won_opp.company.name if won_opp.company else 'Customer'} closed a deal worth INR {float(won_opp.amount):,.0f}.",
                    event="deal.won",
                    kind="deal",
                    severity="success",
                    now=now,
                    hours_ago=won_hours,
                    is_read=True,
                    entity_type="opportunity",
                    entity_id=won_opp.id,
                    link="/pipeline",
                ),
                _make(
                    user_id=agent.id,
                    title=f"Deal lost: {lost_opp.name}",
                    body=f"Lost reason: {lost_opp.lost_reason or 'Not recorded'}. Review the notes for future qualification.",
                    event="deal.lost",
                    kind="deal",
                    severity="warning",
                    now=now,
                    hours_ago=lost_hours,
                    is_read=True,
                    entity_type="opportunity",
                    entity_id=lost_opp.id,
                    link="/pipeline",
                ),
                _make(
                    user_id=agent.id,
                    title=f"Opportunity update: {open_opp.name}",
                    body="The next step on this opportunity is documented in the account timeline.",
                    event="deal.created",
                    kind="deal",
                    severity="info",
                    now=now,
                    hours_ago=open_hours,
                    is_read=True,
                    entity_type="opportunity",
                    entity_id=open_opp.id,
                    link="/pipeline",
                ),
                _make(
                    user_id=agent.id,
                    title="Weekly activity digest",
                    body="Completed activities, pending follow-ups, and pipeline changes are ready to review.",
                    event="digest.weekly",
                    kind="digest",
                    severity="info",
                    now=now,
                    hours_ago=118 + index,
                    is_read=True,
                    link="/dashboard",
                ),
            ]
        )
        if group_spec:
            notifications.append(
                _make(
                    user_id=agent.id,
                    title=f"You were added to {group_spec['name']}",
                    body=f"Started by {group_spec['created_by_name']}. Open chat to catch up.",
                    event="chat.group_created",
                    kind="chat",
                    severity="info",
                    now=now,
                    hours_ago=200 + index,
                    is_read=True,
                    entity_type="conversation",
                    entity_id=group_spec["conversation_id"],
                    link=f"/chat?conversation={group_spec['conversation_id']}",
                )
            )

    for notification in notifications:
        db.add(notification)
    db.flush()
    context["notifications"] = notifications
    return notifications
