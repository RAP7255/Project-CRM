import os
from datetime import datetime, timedelta

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from app.api.leads import convert_lead
from app.api.opportunities import list_renewals_and_tenders
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models import Activity, Lead, Notification, Opportunity, Team, User
from app.models.activity import ActivityType
from app.models.lead import LeadStatus
from app.models.opportunity import OpportunityStage
from app.schemas.lead import LeadConvertRequest
from app.models.user import UserRole
from app.services.ai_insights import deal_risk_for_opportunity
from app.services.it_pipeline import (
    it_pipeline_metrics,
    renewal_alerts,
    renewal_calendar_chart,
    renewal_calendar_table,
    solution_mix_chart,
    upcoming_renewals_and_tenders,
)
from app.services.notifications import scan_overdue_and_stalled


def setup_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    team = Team(name="Enterprise")
    db.add(team)
    db.flush()
    manager = User(
        email="manager@example.com",
        full_name="Manager",
        hashed_password=hash_password("managerpass1"),
        role=UserRole.SALES_MANAGER,
        team_id=team.id,
    )
    db.add(manager)
    db.commit()
    db.refresh(manager)
    agent = User(
        email="agent@example.com",
        full_name="Agent",
        hashed_password=hash_password("agentpass1"),
        role=UserRole.SALES_REPRESENTATIVE,
        team_id=team.id,
        manager_id=manager.id,
    )
    outsider = User(
        email="outsider@example.com",
        full_name="Outsider",
        hashed_password=hash_password("outsider1"),
        role=UserRole.SALES_REPRESENTATIVE,
    )
    db.add_all([agent, outsider])
    db.commit()
    for user in (manager, agent, outsider):
        db.refresh(user)
    return db, manager, agent, outsider


def add_deal(db, owner_id, *, name, amount, stage=OpportunityStage.NEGOTIATION, **values):
    deal = Opportunity(name=name, amount=amount, stage=stage, probability=50, owner_id=owner_id, **values)
    db.add(deal)
    db.commit()
    db.refresh(deal)
    return deal


def test_renewal_calendar_metrics_and_scope():
    db, manager, agent, outsider = setup_database()
    now = datetime.utcnow()
    renewal = add_deal(
        db,
        agent.id,
        name="Microsoft 365 renewal",
        amount=500000,
        solution_type="software_licensing",
        oem_vendor="Microsoft",
        renewal_date=now + timedelta(days=20),
        gross_margin_percent=8,
    )
    tender = add_deal(
        db,
        agent.id,
        name="Government Chromebook tender",
        amount=300000,
        solution_type="tender",
        tender_due_date=now + timedelta(days=10),
        gross_margin_percent=20,
    )
    far_renewal = add_deal(
        db,
        agent.id,
        name="Far renewal",
        amount=90000,
        solution_type="amc_support",
        renewal_date=now + timedelta(days=200),
    )
    won_renewal = add_deal(
        db,
        agent.id,
        name="Active AMC contract",
        amount=120000,
        stage=OpportunityStage.WON,
        solution_type="amc_support",
        renewal_date=now + timedelta(days=30),
    )
    hidden = add_deal(
        db,
        outsider.id,
        name="Other team renewal",
        amount=999999,
        solution_type="hardware",
        renewal_date=now + timedelta(days=10),
    )

    agent_items = upcoming_renewals_and_tenders(db, agent, days=180, now=now)
    assert {item["name"] for item in agent_items} == {
        "Microsoft 365 renewal",
        "Government Chromebook tender",
        "Active AMC contract",
    }
    assert hidden.name not in {item["name"] for item in agent_items}
    assert far_renewal.name not in {item["name"] for item in agent_items}

    manager_items = upcoming_renewals_and_tenders(db, manager, days=180, now=now)
    assert {item["name"] for item in manager_items} == {item["name"] for item in agent_items}
    assert hidden.name not in {item["name"] for item in manager_items}

    outsider_items = upcoming_renewals_and_tenders(db, outsider, days=180, now=now)
    assert [item["name"] for item in outsider_items] == ["Other team renewal"]

    metrics = it_pipeline_metrics(db, agent, now=now)
    assert metrics["solution_open_deals"] == 3
    assert metrics["solution_pipeline_value"] == 890000
    assert metrics["renewal_pipeline_value"] == 590000
    assert metrics["renewals_due_90d"] == 2
    assert metrics["tenders_due_30d"] == 1
    assert metrics["low_margin_deals"] == 1
    assert metrics["avg_gross_margin"] == 14.0

    mix = solution_mix_chart(db, agent)
    assert mix.key == "solution_mix"
    assert {point.label for point in mix.points} == {"Software licensing", "Tender / RFP", "AMC & support"}
    assert next(point for point in mix.points if point.label == "Software licensing").value == 500000

    calendar = renewal_calendar_chart(db, agent, now=now)
    assert calendar.key == "renewal_calendar"
    assert sum(point.value for point in calendar.points) >= 620000

    table = renewal_calendar_table(db, agent, now=now)
    assert table.key == "renewal_calendar"
    assert {row["name"] for row in table.rows} == {item["name"] for item in agent_items}

    alerts = renewal_alerts(db, agent, now=now)
    assert any(alert.key.startswith("renewal-") for alert in alerts)
    assert any(alert.key.startswith("tender-") for alert in alerts)

    api_items = list_renewals_and_tenders(db, agent, days=180)
    assert {item["name"] for item in api_items} == {item["name"] for item in agent_items}
    db.close()


def test_it_risk_scoring_uses_renewal_tender_and_margin():
    db, _, agent, _ = setup_database()
    now = datetime.utcnow()
    deal = add_deal(
        db,
        agent.id,
        name="Urgent security renewal",
        amount=400000,
        solution_type="cybersecurity",
        renewal_date=now + timedelta(days=10),
        tender_due_date=now + timedelta(days=5),
        gross_margin_percent=6,
        quote_reference=None,
    )
    risk = deal_risk_for_opportunity(db, deal, agent, now=now, with_ai=False)
    assert risk.risk_level == "high"
    assert any("renewal is due" in reason.lower() for reason in risk.reasons)
    assert any("tender deadline" in reason.lower() for reason in risk.reasons)
    assert any("gross margin" in reason.lower() for reason in risk.reasons)
    assert "tender" in risk.recommended_action.lower()

    healthy = add_deal(
        db,
        agent.id,
        name="Healthy solution deal",
        amount=100000,
        solution_type="cloud",
        renewal_date=now + timedelta(days=200),
        gross_margin_percent=22,
        quote_reference="QT-1",
        expected_close_date=now + timedelta(days=20),
    )
    db.add(
        Activity(
            type=ActivityType.MEETING,
            subject="Catch up",
            owner_id=agent.id,
            opportunity_id=healthy.id,
            interaction_at=now,
            created_at=now,
        )
    )
    db.commit()
    healthy_risk = deal_risk_for_opportunity(
        db, healthy, agent, now=now, last_activity=now, with_ai=False
    )
    assert healthy_risk.risk_level == "low"
    db.close()


def test_renewal_and_tender_scan_notifies_owner_and_own_manager_only():
    db, manager, agent, _ = setup_database()
    now = datetime.utcnow()
    deal = add_deal(
        db,
        agent.id,
        name="SaaS renewal",
        amount=250000,
        solution_type="software_licensing",
        renewal_date=now + timedelta(days=12),
        tender_due_date=now + timedelta(days=8),
    )
    active = add_deal(
        db,
        agent.id,
        name="Active firewall AMC",
        amount=150000,
        stage=OpportunityStage.WON,
        solution_type="amc_support",
        renewal_date=now + timedelta(days=20),
    )

    result = scan_overdue_and_stalled(db)
    db.commit()
    assert result["renewal_alerts"] == 2
    assert result["tender_alerts"] == 1

    renewals = db.query(Notification).filter(Notification.event == "renewal.due").all()
    tenders = db.query(Notification).filter(Notification.event == "tender.due").all()
    assert {item.user_id for item in renewals} == {agent.id, manager.id}
    assert {item.user_id for item in tenders} == {agent.id, manager.id}
    assert all(item.entity_id in {deal.id, active.id} for item in renewals)
    assert all(item.entity_id == deal.id for item in tenders)

    second = scan_overdue_and_stalled(db)
    db.commit()
    assert second["notifications_created"] == 0
    db.close()

def fake_request():
    from starlette.requests import Request
    return Request({"type": "http", "method": "POST", "path": "/leads/1/convert", "headers": [], "client": ("127.0.0.1", 1234)})


def test_convert_lead_creates_it_opportunity_and_marks_lead():
    db, manager, agent, _ = setup_database()
    lead = Lead(first_name="Ada", last_name="Lovelace", email="ada@example.com", source="Referral", owner_id=agent.id)
    db.add(lead)
    db.commit()
    db.refresh(lead)

    result = convert_lead(
        lead.id,
        LeadConvertRequest(
            name="Ada Microsoft 365 deal",
            amount=250000,
            solution_type="software_licensing",
            oem_vendor="Microsoft",
            license_seats=120,
            contract_term_months=12,
            renewal_date=datetime.utcnow() + timedelta(days=300),
            gross_margin_percent=14,
        ),
        db,
        agent,
        fake_request(),
    )
    db.refresh(lead)
    assert lead.status == LeadStatus.CONVERTED
    assert result.opportunity.name == "Ada Microsoft 365 deal"
    assert result.opportunity.owner_id == agent.id
    assert result.opportunity.source == "Referral"
    assert result.opportunity.oem_vendor == "Microsoft"
    assert result.opportunity.license_seats == 120

    converted = db.query(Notification).filter(Notification.event == "lead.converted").all()
    assert {item.user_id for item in converted} == {agent.id, manager.id}

    try:
        convert_lead(lead.id, LeadConvertRequest(), db, agent, fake_request())
    except Exception as error:  # noqa: BLE001 - assert the API contract
        assert getattr(error, "status_code", None) == 409
    else:
        raise AssertionError("Converting a converted lead should fail")
    db.close()
