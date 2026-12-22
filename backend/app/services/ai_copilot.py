"""Permission-aware Ask Clarity Copilot built on local models and CRM rules.

The assistant never calls an external API by default: intent classification
uses a local Naive Bayes artifact trained on curated CRM intent examples, retrieval uses local TF-IDF
search, and answers are composed deterministically from records the caller is
already allowed to read. Private notes and end-to-end encrypted chat messages
are never queried here. If the local model artifact is missing, keyword rules
keep the Copilot working.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.access import apply_activity_visibility, apply_owner_scope
from app.models.activity import Activity
from app.models.company import Company
from app.models.contact import Contact
from app.models.lead import Lead, LeadStatus
from app.models.opportunity import Opportunity
from app.models.user import User
from app.schemas.ai import CopilotCitation, CopilotResponse
from app.services.ai_insights import (
    OPEN_STAGES,
    deal_risk_for_opportunity,
    deal_risks,
    next_action_for_lead,
    scoped_leads,
    scoped_opportunities,
    score_lead_record,
)
from app.services.ai_search import get_accessible_record, search_records
from app.services.local_models import (
    LOCAL_SEARCH_PROVIDER,
    LOCAL_SEARCH_VERSION,
    predict_intent,
)
from app.services.local_text import STOPWORDS

WORD_RE = re.compile(r"[a-z0-9]+")
INR = "₹"

DEFAULT_SUGGESTIONS = [
    "Show my pipeline",
    "Which deals are at risk?",
    "What follow-ups are overdue?",
    "Who are my hottest leads?",
]

INTENT_SUGGESTIONS: dict[str, list[str]] = {
    "pipeline_summary": [
        "Which deals are at risk?",
        "Show my open opportunities by stage",
        "What changed this week?",
    ],
    "at_risk_deals": [
        "Show my pipeline",
        "Which renewals are due?",
        "What follow-ups are overdue?",
    ],
    "overdue_activities": [
        "What's due this week?",
        "Who are my hottest leads?",
        "Show my pipeline",
    ],
    "upcoming_activities": [
        "What follow-ups are overdue?",
        "Which deals are at risk?",
        "Show my pipeline",
    ],
    "top_leads": [
        "What follow-ups are overdue?",
        "Show my pipeline",
        "What changed this week?",
    ],
    "search_records": [
        "Summarize the top result",
        "Show my pipeline",
        "What follow-ups are overdue?",
    ],
    "summarize_record": [
        "What follow-ups are overdue?",
        "Which deals are at risk?",
        "Show my pipeline",
    ],
    "weekly_changes": [
        "Show my pipeline",
        "Which deals are at risk?",
        "What's due this week?",
    ],
    "renewals_tenders": [
        "Which deals are at risk?",
        "Show my pipeline",
        "What follow-ups are overdue?",
    ],
    "help": [
        "Show my pipeline",
        "Which deals are at risk?",
        "What follow-ups are overdue?",
        "Who are my hottest leads?",
    ],
    "general": DEFAULT_SUGGESTIONS,
}

# Ordered rules used only when the local intent model is unavailable or unsure.
INTENT_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("overdue_activities", ("overdue", "past due", "late task", "late activit", "missed follow", "did i miss")),
    ("at_risk_deals", ("at risk", "at-risk", "risky", "stalled", "may slip", "might slip", "in trouble", "worry about")),
    ("renewals_tenders", ("renewal", "tender")),
    (
        "weekly_changes",
        (
            "changed",
            "recent update",
            "recent change",
            "latest activity",
            "what's new",
            "what is new",
            "happened this week",
            "since monday",
            "updates since",
            "moved in my crm",
        ),
    ),
    ("pipeline_summary", ("pipeline", "forecast", "open opportunit", "open deal", "deal summary")),
    (
        "top_leads",
        (
            "hottest lead",
            "hot lead",
            "top lead",
            "best lead",
            "best prospect",
            "lead score",
            "rank my lead",
            "prioritize",
            "should i call",
            "focus on",
            "highest scoring",
        ),
    ),
    (
        "summarize_record",
        (
            "summarize",
            "summary",
            "tell me about",
            "catch me up",
            "what do we know",
            "brief me",
            "overview of",
            "what is the status",
            "what's the status",
            "what is happening",
            "what's happening",
        ),
    ),
    ("search_records", ("find", "search", "look up", "look for", "where is", "where can i find", "show matching")),
    (
        "upcoming_activities",
        ("due this week", "due soon", "coming up", "upcoming", "schedule", "due today", "next task", "what should i do"),
    ),
    ("help", ("help", "what can you", "how do you", "what can i ask", "examples", "who are you", "how do i use", "get started", "hello", "hi ")),
)

COMMAND_WORDS = {
    "find", "search", "look", "show", "summarize", "summary", "tell", "catch", "brief",
    "account", "accounts", "lead", "leads", "contact", "contacts", "deal", "deals",
    "opportunity", "opportunities", "company", "companies", "record", "records",
    "matching", "status", "happening", "info", "information", "details", "give",
    "overview", "named", "called", "crm", "about", "for", "the", "of", "at", "on",
    "in", "is", "what", "who", "where", "which", "can", "i", "me", "my", "to",
    "from", "with", "this", "that", "please", "get", "up", "a", "an",
}


@dataclass
class _Bundle:
    answer: str
    citations: list[CopilotCitation]
    engines: list[tuple[str, str | None]]
    source: str | None = None
    suggested: list[str] | None = None


def _value(value) -> str:
    return value.value if hasattr(value, "value") else str(value or "")


def _inr(value) -> str:
    amount = float(value or 0)
    negative = amount < 0
    whole = f"{abs(amount):.0f}"
    if len(whole) > 3:
        last_three = whole[-3:]
        rest = whole[:-3]
        groups: list[str] = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        formatted = ",".join(groups + [last_three])
    else:
        formatted = whole
    return f"{'-' if negative else ''}{INR}{formatted}"


def _short(value: str | None, limit: int = 200) -> str:
    text = " ".join((value or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _date(value: datetime | None) -> str:
    return value.date().isoformat() if value else "not set"


def _cite(kind: str, record_id: int, label: str, link: str, detail: str | None = None) -> CopilotCitation:
    return CopilotCitation(
        kind=kind,
        id=record_id,
        label=_short(label, 180),
        link=link,
        detail=_short(detail, 200) if detail else None,
    )


def _activity_query(db: Session, user: User):
    query = apply_owner_scope(db.query(Activity), Activity.owner_id, db, user)
    return apply_activity_visibility(query, Activity, user)


def _rule_intent(question: str) -> str | None:
    lowered = question.lower()
    for intent, phrases in INTENT_RULES:
        if any(phrase in lowered for phrase in phrases):
            return intent
    return None


def _extract_search_term(question: str) -> str:
    words = WORD_RE.findall((question or "").lower())
    kept = [
        word
        for word in words
        if len(word) > 1 and word not in STOPWORDS and word not in COMMAND_WORDS
    ]
    return " ".join(kept)


def _answer_pipeline(db: Session, user: User, now: datetime) -> _Bundle:
    del now
    deals = (
        scoped_opportunities(db, user)
        .filter(Opportunity.stage.in_(OPEN_STAGES))
        .all()
    )
    if not deals:
        return _Bundle(
            answer="No open opportunities are visible in your scope right now.",
            citations=[],
            engines=[],
        )
    total = sum(float(deal.amount or 0) for deal in deals)
    weighted = sum(
        float(deal.amount or 0) * max(0, min(int(deal.probability or 0), 100)) / 100
        for deal in deals
    )
    stages: dict[str, int] = {}
    for deal in deals:
        stage = _value(deal.stage)
        stages[stage] = stages.get(stage, 0) + 1
    breakdown = ", ".join(f"{count} in {stage}" for stage, count in stages.items())
    top_deals = sorted(deals, key=lambda deal: float(deal.amount or 0), reverse=True)[:5]
    lines = [
        f"You have {len(deals)} open opportunit{'y' if len(deals) == 1 else 'ies'} worth {_inr(total)} ({breakdown}).",
        f"Probability-weighted forecast: {_inr(weighted)}.",
    ]
    if top_deals:
        lines.append("Largest open deals:")
        for deal in top_deals:
            lines.append(
                f"- {deal.name} — {_inr(deal.amount)} · {_value(deal.stage)} · {int(deal.probability or 0)}%"
            )
    citations = [
        _cite(
            "opportunity",
            deal.id,
            deal.name,
            f"/pipeline?deal={deal.id}",
            f"{_value(deal.stage)} · {_inr(deal.amount)} · {int(deal.probability or 0)}%",
        )
        for deal in top_deals
    ]
    return _Bundle(answer="\n".join(lines), citations=citations, engines=[])


def _answer_at_risk(db: Session, user: User, now: datetime) -> _Bundle:
    risks = deal_risks(db, user, limit=6, now=now)
    if not risks:
        return _Bundle(
            answer="No open deals are currently flagged as high or medium risk in your scope.",
            citations=[],
            engines=[],
        )
    engines: list[tuple[str, str | None]] = []
    for risk in risks:
        if risk.model_version and risk.provider:
            engine = (risk.provider, risk.model_version)
            if engine not in engines:
                engines.append(engine)
    lines = [f"{len(risks)} open deal(s) need attention:"]
    for risk in risks:
        lines.append(
            f"- {risk.name} ({risk.risk_level} risk, {risk.risk_score}/100) — {risk.recommended_action}"
        )
    citations = [
        _cite(
            "opportunity",
            risk.opportunity_id,
            risk.name,
            risk.link,
            f"{risk.risk_level} risk · {risk.risk_score}/100 · {risk.recommended_action}",
        )
        for risk in risks
    ]
    return _Bundle(answer="\n".join(lines), citations=citations, engines=engines)


def _answer_overdue(db: Session, user: User, now: datetime) -> _Bundle:
    activities = (
        _activity_query(db, user)
        .filter(Activity.is_completed.is_(False), Activity.due_at.is_not(None), Activity.due_at < now)
        .order_by(Activity.due_at)
        .limit(20)
        .all()
    )
    if not activities:
        return _Bundle(
            answer="You have no overdue follow-ups or tasks in your scope.",
            citations=[],
            engines=[],
        )
    lines = [f"You have {len(activities)} overdue item(s):"]
    for activity in activities[:6]:
        days = max((now - activity.due_at).days, 0)
        lines.append(f"- {activity.subject} — {days} day(s) overdue ({_value(activity.type).replace('_', ' ')})")
    citations = [
        _cite(
            "activity",
            activity.id,
            activity.subject,
            f"/activities?activity={activity.id}",
            f"{_value(activity.type).replace('_', ' ')} · due {_date(activity.due_at)}",
        )
        for activity in activities[:6]
    ]
    return _Bundle(answer="\n".join(lines), citations=citations, engines=[])


def _answer_upcoming(db: Session, user: User, now: datetime) -> _Bundle:
    horizon = now + timedelta(days=7)
    activities = (
        _activity_query(db, user)
        .filter(
            Activity.is_completed.is_(False),
            Activity.due_at.is_not(None),
            Activity.due_at >= now,
            Activity.due_at <= horizon,
        )
        .order_by(Activity.due_at)
        .limit(20)
        .all()
    )
    if not activities:
        return _Bundle(
            answer="Nothing is due in the next 7 days in your scope.",
            citations=[],
            engines=[],
        )
    lines = [f"{len(activities)} item(s) are due in the next 7 days:"]
    for activity in activities[:6]:
        lines.append(f"- {activity.subject} — due {_date(activity.due_at)} ({_value(activity.type).replace('_', ' ')})")
    citations = [
        _cite(
            "activity",
            activity.id,
            activity.subject,
            f"/activities?activity={activity.id}",
            f"due {_date(activity.due_at)}",
        )
        for activity in activities[:6]
    ]
    return _Bundle(answer="\n".join(lines), citations=citations, engines=[])


def _answer_top_leads(db: Session, user: User, now: datetime) -> _Bundle:
    leads = (
        scoped_leads(db, user)
        .filter(Lead.status.in_([LeadStatus.NEW, LeadStatus.CONTACTED, LeadStatus.QUALIFIED]))
        .order_by(Lead.updated_at.desc())
        .limit(100)
        .all()
    )
    if not leads:
        return _Bundle(
            answer="No active leads are visible in your scope right now.",
            citations=[],
            engines=[],
        )
    lead_ids = [lead.id for lead in leads]
    activities = (
        _activity_query(db, user).filter(Activity.lead_id.in_(lead_ids)).all()
        if lead_ids
        else []
    )
    grouped: dict[int, list[Activity]] = {}
    for activity in activities:
        if activity.lead_id is not None:
            grouped.setdefault(activity.lead_id, []).append(activity)
    scored = [
        (score_lead_record(db, lead, user, activities=grouped.get(lead.id, []), now=now), lead)
        for lead in leads
    ]
    scored.sort(key=lambda item: (item[0].score, item[0].model_probability or 0), reverse=True)
    top = scored[:5]
    engines: list[tuple[str, str | None]] = []
    for insight, _lead in top:
        if insight.provider and insight.model_version:
            engine = (insight.provider, insight.model_version)
            if engine not in engines:
                engines.append(engine)
    lines = ["Top active leads in your scope:"]
    for insight, lead in top:
        name = f"{lead.first_name} {lead.last_name}".strip()
        lines.append(
            f"- {name} — score {insight.score}/100 ({insight.classification}) · {insight.recommendation}"
        )
    citations = [
        _cite(
            "lead",
            lead.id,
            f"{lead.first_name} {lead.last_name}".strip(),
            f"/leads/{lead.id}",
            f"Score {insight.score}/100 · {insight.classification} · {insight.recommendation}",
        )
        for insight, lead in top
    ]
    return _Bundle(answer="\n".join(lines), citations=citations, engines=engines)


def _search_bundle(db: Session, user: User, term: str, *, limit: int = 6) -> _Bundle:
    response = search_records(db, user, term, limit=limit)
    engines = [(response.provider or LOCAL_SEARCH_PROVIDER, response.model_version or LOCAL_SEARCH_VERSION)]
    source = response.source if response.source == "rules+model" else None
    if not response.results:
        return _Bundle(
            answer=(
                f"I couldn't find any accessible records matching '{term}'. "
                "Try a lead, contact, company, opportunity, or visible activity name."
            ),
            citations=[],
            engines=engines,
            source=source,
        )
    lines = [f"Found {len(response.results)} record(s) matching '{term}':"]
    for item in response.results:
        subtitle = f" — {item.subtitle}" if item.subtitle else ""
        lines.append(f"- {item.title} ({item.kind}){subtitle}")
    citations = [
        _cite(item.kind, item.id, item.title, item.link, item.snippet or item.subtitle)
        for item in response.results
    ]
    return _Bundle(answer="\n".join(lines), citations=citations, engines=engines, source=source)


def _answer_search(db: Session, user: User, question: str) -> _Bundle:
    term = _extract_search_term(question) or question.strip()
    bundle = _search_bundle(db, user, term)
    if bundle.citations or term == question.strip():
        return bundle
    return _search_bundle(db, user, question.strip())


def _summarize_entity(db: Session, user: User, kind: str, record_id: int, now: datetime) -> tuple[str, list[CopilotCitation]]:
    record = get_accessible_record(db, user, kind, record_id)
    if record is None:
        return "I couldn't find that record in your accessible scope.", []

    if kind == "lead":
        company = db.get(Company, record.company_id) if record.company_id else None
        insight = next_action_for_lead(db, record, user, now=now, with_ai=False)
        activities = (
            _activity_query(db, user)
            .filter(Activity.lead_id == record.id)
            .order_by(func.coalesce(Activity.interaction_at, Activity.created_at).desc())
            .limit(4)
            .all()
        )
        name = f"{record.first_name} {record.last_name}".strip()
        lines = [
            f"{name} is a {_value(record.status)} lead"
            + (f" at {company.name}" if company else "")
            + (f", source {record.source}" if record.source else "")
            + "."
        ]
        if record.email or record.phone:
            lines.append("Contact details: " + ", ".join(part for part in (record.email, record.phone) if part) + ".")
        lines.append(
            f"Recommended next step: {insight.action} ({insight.priority} priority) — {insight.reason}"
        )
        if activities:
            lines.append("Recent visible activity:")
            for activity in activities:
                lines.append(
                    f"- {activity.subject} ({_value(activity.type).replace('_', ' ')} · {_date(activity.interaction_at or activity.created_at)})"
                )
        else:
            lines.append("No visible activity is logged yet.")
        citations = [
            _cite("lead", record.id, name, f"/leads/{record.id}", f"{_value(record.status)} lead"),
            *[
                _cite(
                    "activity",
                    activity.id,
                    activity.subject,
                    f"/activities?activity={activity.id}",
                    _value(activity.type).replace("_", " "),
                )
                for activity in activities[:2]
            ],
        ]
        return "\n".join(lines), citations

    if kind == "contact":
        company = db.get(Company, record.company_id) if record.company_id else None
        opportunities = scoped_opportunities(db, user).filter(Opportunity.contact_id == record.id).all()
        name = f"{record.first_name} {record.last_name}".strip()
        lines = [
            f"{name} is a contact"
            + (f" at {company.name}" if company else "")
            + (f" ({record.title})" if record.title else "")
            + "."
        ]
        if record.email or record.phone:
            lines.append("Contact details: " + ", ".join(part for part in (record.email, record.phone) if part) + ".")
        if opportunities:
            lines.append(
                "Linked opportunities: "
                + ", ".join(f"{deal.name} ({_value(deal.stage)})" for deal in opportunities[:4])
                + "."
            )
        else:
            lines.append("No linked opportunities are visible in your scope.")
        citations = [_cite("contact", record.id, name, f"/contacts/{record.id}", record.title or record.email)]
        citations.extend(
            _cite("opportunity", deal.id, deal.name, f"/pipeline?deal={deal.id}", _value(deal.stage))
            for deal in opportunities[:3]
        )
        return "\n".join(lines), citations

    if kind == "opportunity":
        company = db.get(Company, record.company_id) if record.company_id else None
        owner = db.get(User, record.owner_id) if record.owner_id else None
        activities = (
            _activity_query(db, user)
            .filter(Activity.opportunity_id == record.id)
            .order_by(func.coalesce(Activity.interaction_at, Activity.created_at).desc())
            .limit(4)
            .all()
        )
        last_activity = max(
            (activity.interaction_at or activity.created_at for activity in activities),
            default=None,
        )
        risk = deal_risk_for_opportunity(
            db,
            record,
            user,
            now=now,
            last_activity=last_activity,
            owner_name=owner.full_name if owner else None,
            with_ai=False,
        )
        lines = [
            f"{record.name} is in the {_value(record.stage)} stage, worth {_inr(record.amount)} with {int(record.probability or 0)}% probability"
            + (f" at {company.name}" if company else "")
            + (f", owned by {owner.full_name}" if owner else "")
            + "."
        ]
        lines.append(f"Expected close: {_date(record.expected_close_date)}.")
        lines.append(
            f"Risk: {risk.risk_level} ({risk.risk_score}/100). {risk.recommended_action}"
            + (f" Top signal: {risk.reasons[0]}" if risk.reasons else "")
        )
        if activities:
            lines.append("Recent visible activity:")
            for activity in activities:
                lines.append(
                    f"- {activity.subject} ({_value(activity.type).replace('_', ' ')} · {_date(activity.interaction_at or activity.created_at)})"
                )
        else:
            lines.append("No visible activity is logged for this deal.")
        citations = [
            _cite("opportunity", record.id, record.name, f"/pipeline?deal={record.id}", f"{risk.risk_level} risk · {risk.risk_score}/100"),
            *[
                _cite(
                    "activity",
                    activity.id,
                    activity.subject,
                    f"/activities?activity={activity.id}",
                    _value(activity.type).replace("_", " "),
                )
                for activity in activities[:2]
            ],
        ]
        return "\n".join(lines), citations

    if kind == "company":
        leads = scoped_leads(db, user).filter(Lead.company_id == record.id).all()
        contacts = (
            apply_owner_scope(db.query(Contact), Contact.owner_id, db, user)
            .filter(Contact.company_id == record.id)
            .all()
        )
        opportunities = scoped_opportunities(db, user).filter(Opportunity.company_id == record.id).all()
        open_deals = [deal for deal in opportunities if _value(deal.stage) not in {"won", "lost"}]
        lines = [
            f"{record.name} is a company"
            + (f" in {record.industry}" if record.industry else "")
            + (f" ({record.website})" if record.website else "")
            + "."
        ]
        lines.append(
            f"In your scope it has {len(leads)} lead(s), {len(contacts)} contact(s), and {len(opportunities)} opportunit{'y' if len(opportunities) == 1 else 'ies'}"
            + (f" ({len(open_deals)} open)." if open_deals else ".")
        )
        citations = [_cite("company", record.id, record.name, f"/companies/{record.id}", record.industry)]
        citations.extend(
            _cite("lead", lead.id, f"{lead.first_name} {lead.last_name}".strip(), f"/leads/{lead.id}", _value(lead.status))
            for lead in leads[:3]
        )
        citations.extend(
            _cite("opportunity", deal.id, deal.name, f"/pipeline?deal={deal.id}", _value(deal.stage))
            for deal in opportunities[:3]
        )
        return "\n".join(lines), citations

    if kind == "activity":
        lines = [
            f"{record.subject} is a {_value(record.type).replace('_', ' ')} activity ({_value(record.visibility)}) dated {_date(record.interaction_at or record.created_at)}."
        ]
        if record.description:
            lines.append(f"Details: {_short(record.description, 400)}")
        if record.outcome:
            lines.append(f"Outcome: {_short(record.outcome, 200)}")
        if record.objections:
            lines.append(f"Objections: {_short(record.objections, 200)}")
        if record.next_action:
            lines.append(f"Next action: {_short(record.next_action, 200)}")
        citations = [
            _cite(
                "activity",
                record.id,
                record.subject,
                f"/activities?activity={record.id}",
                _value(record.type).replace("_", " "),
            )
        ]
        return "\n".join(lines), citations

    return "That record type cannot be summarized.", []


def _answer_summarize(db: Session, user: User, question: str, now: datetime) -> _Bundle:
    term = _extract_search_term(question) or question.strip()
    response = search_records(db, user, term, limit=5)
    used_term = term
    if not response.results and term != question.strip():
        used_term = question.strip()
        response = search_records(db, user, used_term, limit=5)
    if not response.results:
        return _Bundle(
            answer=(
                f"I couldn't find a record matching '{term}' in your accessible scope. "
                "Try including the lead, contact, company, or opportunity name."
            ),
            citations=[],
            engines=[(response.provider or LOCAL_SEARCH_PROVIDER, response.model_version or LOCAL_SEARCH_VERSION)],
        )
    normalized_term = " ".join(WORD_RE.findall(used_term.lower()))
    kind_priority = {"lead": 0, "opportunity": 1, "company": 2, "contact": 3, "activity": 4}
    ranked = sorted(
        response.results,
        key=lambda item: (
            0 if " ".join(WORD_RE.findall(item.title.lower())) == normalized_term else 1,
            kind_priority.get(item.kind, 5),
            -item.score,
        ),
    )
    top = ranked[0]
    answer, citations = _summarize_entity(db, user, top.kind, top.id, now)
    engines = [(response.provider or LOCAL_SEARCH_PROVIDER, response.model_version or LOCAL_SEARCH_VERSION)]
    source = response.source if response.source == "rules+model" else None
    return _Bundle(answer=answer, citations=citations, engines=engines, source=source)


def _answer_weekly(db: Session, user: User, now: datetime) -> _Bundle:
    since = now - timedelta(days=7)
    leads = (
        scoped_leads(db, user)
        .filter(Lead.updated_at >= since)
        .order_by(Lead.updated_at.desc())
        .limit(100)
        .all()
    )
    deals = (
        scoped_opportunities(db, user)
        .filter(Opportunity.updated_at >= since)
        .order_by(Opportunity.updated_at.desc())
        .limit(100)
        .all()
    )
    activities = (
        _activity_query(db, user)
        .filter(Activity.created_at >= since)
        .order_by(Activity.created_at.desc())
        .limit(100)
        .all()
    )
    if not leads and not deals and not activities:
        return _Bundle(
            answer="No CRM changes were recorded in your scope in the last 7 days.",
            citations=[],
            engines=[],
        )
    lines = [
        f"In the last 7 days, {len(leads)} lead(s), {len(deals)} opportunit{'y' if len(deals) == 1 else 'ies'}, and {len(activities)} activit{'y' if len(activities) == 1 else 'ies'} changed in your scope."
    ]
    if deals:
        lines.append("Recent deal updates:")
        for deal in deals[:4]:
            lines.append(f"- {deal.name} — {_value(deal.stage)} · {_inr(deal.amount)}")
    if leads:
        lines.append("Recent lead updates:")
        for lead in leads[:4]:
            lines.append(
                f"- {lead.first_name} {lead.last_name} — {_value(lead.status)}"
            )
    if activities:
        lines.append("Recent activity:")
        for activity in activities[:4]:
            lines.append(
                f"- {activity.subject} ({_value(activity.type).replace('_', ' ')})"
            )
    citations: list[CopilotCitation] = []
    citations.extend(
        _cite("opportunity", deal.id, deal.name, f"/pipeline?deal={deal.id}", _value(deal.stage))
        for deal in deals[:3]
    )
    citations.extend(
        _cite(
            "lead",
            lead.id,
            f"{lead.first_name} {lead.last_name}".strip(),
            f"/leads/{lead.id}",
            _value(lead.status),
        )
        for lead in leads[:3]
    )
    citations.extend(
        _cite(
            "activity",
            activity.id,
            activity.subject,
            f"/activities?activity={activity.id}",
            _value(activity.type).replace("_", " "),
        )
        for activity in activities[:3]
    )
    return _Bundle(answer="\n".join(lines), citations=citations, engines=[])


def _answer_renewals(db: Session, user: User, now: datetime) -> _Bundle:
    deals = (
        scoped_opportunities(db, user)
        .filter(
            Opportunity.stage.in_(OPEN_STAGES),
            (Opportunity.renewal_date.is_not(None)) | (Opportunity.tender_due_date.is_not(None)),
        )
        .limit(200)
        .all()
    )
    entries: list[tuple[datetime, str, int, Opportunity]] = []
    for deal in deals:
        for label, value in (("Renewal", deal.renewal_date), ("Tender", deal.tender_due_date)):
            if value is None:
                continue
            days = (value.date() - now.date()).days
            entries.append((value, label, days, deal))
    if not entries:
        return _Bundle(
            answer="No renewal or tender dates are recorded on your open deals.",
            citations=[],
            engines=[],
        )
    entries.sort(key=lambda item: item[0])
    overdue = sum(1 for _value_at, _label, days, _deal in entries if days < 0)
    lines = [f"{len(entries)} renewal/tender deadline(s) recorded; {overdue} overdue."]
    for value, label, days, deal in entries[:6]:
        timing = f"{abs(days)} day(s) overdue" if days < 0 else f"in {days} day(s)"
        lines.append(f"- {label}: {deal.name} — {value.date().isoformat()} ({timing}) · {_inr(deal.amount)}")
    citations: list[CopilotCitation] = []
    seen: set[int] = set()
    for _value_at, label, days, deal in entries[:6]:
        if deal.id in seen:
            continue
        seen.add(deal.id)
        timing = f"{abs(days)} day(s) overdue" if days < 0 else f"in {days} day(s)"
        citations.append(
            _cite(
                "opportunity",
                deal.id,
                deal.name,
                f"/pipeline?deal={deal.id}",
                f"{label} {timing}",
            )
        )
    return _Bundle(answer="\n".join(lines), citations=citations, engines=[])


def _answer_help() -> _Bundle:
    answer = (
        "I'm Clarity Copilot. I work offline with local models and CRM rules, and only read records in your role scope. "
        "Ask me about your pipeline, at-risk deals, overdue or upcoming follow-ups, top leads, renewals and tenders, "
        "recent changes, or search and summarize a lead, contact, company, opportunity, or visible activity. "
        "Private notes stay author-only and end-to-end encrypted chat is never indexed."
    )
    return _Bundle(answer=answer, citations=[], engines=[], suggested=list(DEFAULT_SUGGESTIONS))


def _answer_general(db: Session, user: User, question: str) -> _Bundle:
    term = _extract_search_term(question)
    if term:
        bundle = _search_bundle(db, user, term, limit=4)
        if bundle.citations:
            return bundle
    return _Bundle(
        answer=(
            "I couldn't match that to a CRM question or accessible record. "
            "Try asking about your pipeline, at-risk deals, overdue follow-ups, top leads, renewals, "
            "or search for a specific lead, contact, company, or opportunity."
        ),
        citations=[],
        engines=[],
        suggested=list(DEFAULT_SUGGESTIONS),
    )


def ask_copilot(db: Session, user: User, question: str, *, now: datetime | None = None) -> CopilotResponse:
    cleaned = (question or "").strip()
    now = now or datetime.utcnow()
    rule_intent = _rule_intent(cleaned)
    model = predict_intent(cleaned)
    use_model = bool(model and float(model.get("confidence", 0.0)) >= 0.30)
    if use_model and model is not None:
        intent = str(model["intent"])
        confidence = round(float(model["confidence"]), 4)
        intent_engine: tuple[str, str | None] = (
            str(model["provider"]),
            str(model["model_version"]),
        )
        source = "rules+model"
    else:
        intent = rule_intent or "general"
        confidence = 0.7 if rule_intent else 0.3
        intent_engine = ("clarity-rules-copilot", "1.0.0")
        source = "rules"

    if intent == "pipeline_summary":
        bundle = _answer_pipeline(db, user, now)
    elif intent == "at_risk_deals":
        bundle = _answer_at_risk(db, user, now)
    elif intent == "overdue_activities":
        bundle = _answer_overdue(db, user, now)
    elif intent == "upcoming_activities":
        bundle = _answer_upcoming(db, user, now)
    elif intent == "top_leads":
        bundle = _answer_top_leads(db, user, now)
    elif intent == "search_records":
        bundle = _answer_search(db, user, cleaned)
    elif intent == "summarize_record":
        bundle = _answer_summarize(db, user, cleaned, now)
    elif intent == "weekly_changes":
        bundle = _answer_weekly(db, user, now)
    elif intent == "renewals_tenders":
        bundle = _answer_renewals(db, user, now)
    elif intent == "help":
        bundle = _answer_help()
    else:
        bundle = _answer_general(db, user, cleaned)

    engines: list[tuple[str, str | None]] = [intent_engine]
    for engine in bundle.engines:
        if engine not in engines:
            engines.append(engine)
    engine_labels = [f"{provider}@{version}" if version else provider for provider, version in engines]

    provider, model_version = intent_engine
    if bundle.source == "rules+model":
        source = "rules+model"

    return CopilotResponse(
        answer=bundle.answer,
        intent=intent,
        confidence=confidence,
        citations=bundle.citations,
        suggested_questions=bundle.suggested or INTENT_SUGGESTIONS.get(intent, DEFAULT_SUGGESTIONS),
        source=source,
        provider=provider,
        model_version=model_version,
        engines=engine_labels,
    )
