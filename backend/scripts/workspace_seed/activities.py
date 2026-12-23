"""Create completed and pending sales activities, follow-ups, and private notes."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.models.activity import Activity, ActivityType, ActivityVisibility
from app.models.lead import Lead, LeadStatus
from app.models.opportunity import Opportunity, OpportunityStage
from app.models.user import User

AGENT_INSIGHTS: dict[str, dict[str, str]] = {
    "prachi_kumbhar": {
        "pain": "Core banking interfaces are batch-driven and slow down new product launches.",
        "objection": "Information security wants proof of encryption key isolation and audit trails.",
        "budget": "FY27 technology budget approved; procurement needs a three-year TCO.",
        "next": "Share the API gateway architecture and the phased rollout plan for the first two products.",
    },
    "aryan_nikam": {
        "pain": "Plant systems are disconnected, so downtime and quality alerts arrive too late.",
        "objection": "Operations does not want production disruption during the pilot window.",
        "budget": "Capital budget available after the plant modernisation committee review.",
        "next": "Confirm the pilot line and schedule the technical validation workshop.",
    },
    "purva_patil": {
        "pain": "Field teams and finance reconcile orders in spreadsheets, creating delays and rework.",
        "objection": "The team prefers an incremental rollout over a full replacement.",
        "budget": "Budget is split between IT and business units; joint approval is required.",
        "next": "Send a module-wise phasing plan with measurable milestones for each phase.",
    },
    "tanvi_patil": {
        "pain": "Patient records are spread across departments and clinicians lack a single view.",
        "objection": "Clinical governance wants validation evidence before any patient-facing rollout.",
        "budget": "Digital health initiative funded for the current fiscal year.",
        "next": "Arrange a clinical informatics review and confirm the integration scope with the HIS team.",
    },
    "soham_mane": {
        "pain": "Warehouse and port systems do not exchange milestone data in real time.",
        "objection": "The integration team is concerned about API rate limits and peak-season load.",
        "budget": "Operational budget can fund phase one; expansion needs board approval.",
        "next": "Share the integration blueprint and load assumptions for peak season.",
    },
    "omkar_bagade": {
        "pain": "Cloud cost visibility is weak and application teams provision infrastructure manually.",
        "objection": "Platform team wants guardrails that do not slow down delivery squads.",
        "budget": "Cloud centre of excellence has an approved modernisation allocation.",
        "next": "Present the landing-zone design and FinOps reporting pack to the platform council.",
    },
    "audumbar_sawant": {
        "pain": "Security telemetry is fragmented across cloud and operational technology networks.",
        "objection": "OT engineers need assurance that monitoring is passive and non-intrusive.",
        "budget": "Security refresh budget is available for the next two quarters.",
        "next": "Share the passive monitoring design and the incident response runbook.",
    },
    "saish_patil": {
        "pain": "Order promising and inventory visibility break down across distributors and marketplaces.",
        "objection": "Finance wants subscription billing scenarios before committing to a term.",
        "budget": "Business-led transformation budget with a clear first-year payback target.",
        "next": "Prepare a commercial model with subscription tiers and implementation milestones.",
    },
    "shivraj_patil": {
        "pain": "Telemetry and logistics events are siloed, so planning teams cannot act on live signals.",
        "objection": "Data engineering needs clarity on ingestion volume and schema ownership.",
        "budget": "Data platform investment approved; security review is the remaining gate.",
        "next": "Share the ingestion architecture and a sample data model for the pilot.",
    },
    "omkar_jadhav": {
        "pain": "Distributed sites need predictable managed services and faster incident resolution.",
        "objection": "Procurement wants service credits clearly linked to availability targets.",
        "budget": "Annual operations budget supports a multi-site managed services agreement.",
        "next": "Send the service catalogue, response times, and the site-by-site transition plan.",
    },
}


def _group_by_owner(items, owner_getter):
    grouped: dict[int, list[Any]] = defaultdict(list)
    for item in items:
        grouped[owner_getter(item)].append(item)
    return grouped


def _pick_open_opportunity(opportunities: list[Opportunity]) -> Opportunity:
    order = {
        OpportunityStage.NEGOTIATION: 0,
        OpportunityStage.PROPOSAL: 1,
        OpportunityStage.QUALIFICATION: 2,
    }
    return sorted(opportunities, key=lambda item: order.get(item.stage, 9))[0]


def _activity(
    *,
    activity_type: ActivityType,
    subject: str,
    description: str,
    owner: User,
    created_at,
    is_completed: bool,
    due_at,
    completed_at=None,
    interaction_at=None,
    follow_up_at=None,
    lead: Lead | None = None,
    opportunity: Opportunity | None = None,
    company_id: int | None = None,
    contact_id: int | None = None,
    visibility: str = ActivityVisibility.SHARED.value,
    outcome: str | None = None,
    pain_points: str | None = None,
    objections: str | None = None,
    budget_signal: str | None = None,
    decision_maker: str | None = None,
    next_action: str | None = None,
) -> Activity:
    return Activity(
        type=activity_type,
        subject=subject,
        description=description,
        due_at=due_at,
        completed_at=completed_at,
        is_completed=is_completed,
        lead_id=lead.id if lead else None,
        contact_id=contact_id or (lead.company.contacts[0].id if lead and lead.company and lead.company.contacts else None),
        opportunity_id=opportunity.id if opportunity else None,
        company_id=company_id or (opportunity.company_id if opportunity else (lead.company_id if lead else None)),
        owner_id=owner.id,
        visibility=visibility,
        outcome=outcome,
        pain_points=pain_points,
        objections=objections,
        budget_signal=budget_signal,
        decision_maker=decision_maker,
        next_action=next_action,
        follow_up_at=follow_up_at,
        interaction_at=interaction_at,
        created_at=created_at,
        updated_at=completed_at or created_at,
    )


def provision_activities(db: Session, context: dict[str, Any]) -> list[Activity]:
    now = context["now"]
    users: dict[str, User] = context["users"]
    leads = list(context["leads"].values())
    opportunities: list[Opportunity] = context["opportunities"]
    contact_by_id = {
        contact.id: contact
        for items in context["contacts"].values()
        for contact in items
    }

    leads_by_agent = _group_by_owner(leads, lambda item: item.owner_id)
    opps_by_agent = _group_by_owner(opportunities, lambda item: item.owner_id)

    active_statuses = {LeadStatus.NEW, LeadStatus.CONTACTED, LeadStatus.QUALIFIED}
    activities: list[Activity] = []

    for index, (slug, user) in enumerate(users.items()):
        if user.role not in ("sales_representative",):
            continue
        agent_leads = leads_by_agent.get(user.id, [])
        agent_opps = opps_by_agent.get(user.id, [])
        if not agent_leads or not agent_opps:
            raise RuntimeError(f"Missing leads or opportunities for agent {slug}")

        insight = AGENT_INSIGHTS[slug]
        open_opp = _pick_open_opportunity(agent_opps)
        won_opp = next((opp for opp in agent_opps if opp.stage == OpportunityStage.WON), open_opp)
        active_leads = [lead for lead in agent_leads if lead.status in active_statuses]
        if len(active_leads) < 2:
            active_leads = sorted(
                agent_leads,
                key=lambda lead: 0 if lead.status in active_statuses else 1,
            )
        primary_lead = next(
            (lead for lead in active_leads if lead.status == LeadStatus.QUALIFIED),
            active_leads[0],
        )
        secondary_lead = next((lead for lead in active_leads if lead.id != primary_lead.id), active_leads[-1])
        primary_contact = open_opp.contact_id or primary_lead.company.contacts[0].id

        discovery_at = now - timedelta(days=2 + index % 3, hours=3)
        proposal_at = now - timedelta(days=1 + index % 2, hours=5)
        email_at = now - timedelta(days=4 + index % 3, hours=2)
        whatsapp_at = now - timedelta(days=3 + index % 2, hours=4)
        note_at = now - timedelta(days=1 + index % 2, hours=6)
        pending_due = now + timedelta(days=1 + index % 3, hours=2)
        overdue_due = now - timedelta(days=2 + index % 4, hours=3)

        discovery_type = ActivityType.MEETING if index % 2 == 0 else ActivityType.CALL
        proposal_type = ActivityType.CALL if index % 2 == 0 else ActivityType.EMAIL
        lead_follow_type = ActivityType.EMAIL if index % 3 else ActivityType.FOLLOW_UP
        pending_type = ActivityType.FOLLOW_UP if index % 2 == 0 else ActivityType.TASK
        overdue_type = ActivityType.TASK if index % 2 == 0 else ActivityType.FOLLOW_UP
        company_name = open_opp.company.name if open_opp.company else "Account"
        lead_company_name = primary_lead.company.name if primary_lead.company else "Account"
        secondary_company_name = secondary_lead.company.name if secondary_lead.company else "Account"

        activities.append(
            _activity(
                activity_type=discovery_type,
                subject=f"Discovery workshop: {open_opp.name}",
                description=(
                    f"Reviewed the {company_name} roadmap for {open_opp.name.lower()}, current workflow gaps, "
                    "integration constraints, and success measures for the first phase."
                ),
                owner=user,
                created_at=discovery_at,
                is_completed=True,
                due_at=discovery_at,
                completed_at=discovery_at,
                interaction_at=discovery_at,
                follow_up_at=now + timedelta(days=2 + index % 3),
                opportunity=open_opp,
                company_id=open_opp.company_id,
                contact_id=primary_contact,
                outcome="Requirements confirmed and technical stakeholders identified",
                pain_points=insight["pain"],
                objections=insight["objection"],
                budget_signal=insight["budget"],
                decision_maker=(
                    f"{contact_by_id[primary_contact].first_name} {contact_by_id[primary_contact].last_name}"
                    if primary_contact in contact_by_id
                    else None
                ),
                next_action=insight["next"],
            )
        )
        activities.append(
            _activity(
                activity_type=proposal_type,
                subject=f"Proposal review: {open_opp.name}",
                description=(
                    f"Walked {company_name} through scope, commercial structure, implementation phases, "
                    "and the customer-side responsibilities for the proposed programme."
                ),
                owner=user,
                created_at=proposal_at,
                is_completed=True,
                due_at=proposal_at,
                completed_at=proposal_at,
                interaction_at=proposal_at,
                follow_up_at=now + timedelta(days=3 + index % 2),
                opportunity=open_opp,
                company_id=open_opp.company_id,
                contact_id=primary_contact,
                outcome="Commercial questions documented; revised quote requested",
                pain_points=insight["pain"],
                objections=insight["objection"],
                budget_signal=insight["budget"],
                next_action=insight["next"],
            )
        )
        activities.append(
            _activity(
                activity_type=lead_follow_type,
                subject=f"Discovery follow-up: {primary_lead.first_name} {primary_lead.last_name}",
                description=(
                    f"Shared the capability overview and implementation approach with {lead_company_name}, "
                    "and confirmed the next stakeholder discussion."
                ),
                owner=user,
                created_at=email_at,
                is_completed=True,
                due_at=email_at,
                completed_at=email_at,
                interaction_at=email_at,
                lead=primary_lead,
                company_id=primary_lead.company_id,
                outcome="Follow-up sent and acknowledged",
                pain_points=insight["pain"],
                next_action=insight["next"],
            )
        )
        activities.append(
            _activity(
                activity_type=ActivityType.WHATSAPP,
                subject=f"Shared proposal summary with {company_name}",
                description=(
                    "Sent the concise proposal summary and meeting recap over WhatsApp, "
                    "including the next milestone and document checklist."
                ),
                owner=user,
                created_at=whatsapp_at,
                is_completed=True,
                due_at=whatsapp_at,
                completed_at=whatsapp_at,
                interaction_at=whatsapp_at,
                opportunity=open_opp,
                company_id=open_opp.company_id,
                contact_id=primary_contact,
                outcome="Stakeholder confirmed receipt",
                next_action=insight["next"],
            )
        )
        activities.append(
            _activity(
                activity_type=pending_type,
                subject=f"Send revised solution blueprint: {lead_company_name}",
                description=(
                    "Prepare the updated solution blueprint, effort estimate, and reference architecture "
                    "based on the discovery findings."
                ),
                owner=user,
                created_at=now - timedelta(days=1),
                is_completed=False,
                due_at=pending_due,
                follow_up_at=pending_due,
                opportunity=open_opp,
                company_id=open_opp.company_id,
                contact_id=primary_contact,
                next_action=insight["next"],
            )
        )
        activities.append(
            _activity(
                activity_type=overdue_type,
                subject=f"Confirm technical stakeholder availability: {secondary_company_name}",
                description=(
                    "Align calendars with the technical evaluation team and confirm who will join "
                    "the architecture review session."
                ),
                owner=user,
                created_at=now - timedelta(days=6),
                is_completed=False,
                due_at=overdue_due,
                follow_up_at=overdue_due,
                lead=secondary_lead,
                company_id=secondary_lead.company_id,
                next_action="Confirm two alternative slots with the account coordinator.",
            )
        )
        activities.append(
            _activity(
                activity_type=ActivityType.NOTE,
                subject=f"Private account note: {lead_company_name}",
                description=(
                    f"Private assessment for {lead_company_name}: procurement will likely push for a larger discount, "
                    "so anchor the conversation on de-risking delivery and preserve the target margin. "
                    f"Watch for the objection around {insight['objection'].lower()}"
                ),
                owner=user,
                created_at=note_at,
                is_completed=True,
                due_at=note_at,
                completed_at=note_at,
                interaction_at=note_at,
                lead=primary_lead,
                company_id=primary_lead.company_id,
                visibility=ActivityVisibility.PRIVATE.value,
                outcome="Private coaching reminder",
            )
        )
        if won_opp is not None and won_opp.stage == OpportunityStage.WON:
            onboarding_at = now - timedelta(days=5 + index % 2, hours=1)
            activities.append(
                _activity(
                    activity_type=ActivityType.MEETING,
                    subject=f"Kickoff planning: {won_opp.name}",
                    description=(
                        "Confirmed onboarding milestones, delivery owners, and the governance cadence "
                        "for the newly won engagement."
                    ),
                    owner=user,
                    created_at=onboarding_at,
                    is_completed=True,
                    due_at=onboarding_at,
                    completed_at=onboarding_at,
                    interaction_at=onboarding_at,
                    opportunity=won_opp,
                    company_id=won_opp.company_id,
                    contact_id=won_opp.contact_id,
                    outcome="Kickoff date agreed and delivery owners named",
                    next_action="Publish the onboarding plan and schedule the first steering review.",
                )
            )

    for activity in activities:
        db.add(activity)
    db.flush()
    context["activities"] = activities
    return activities
