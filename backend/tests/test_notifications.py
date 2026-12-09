import os
from datetime import datetime, timedelta

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from starlette.requests import Request

from app.api.leads import create_lead, update_lead
from app.api.notifications import create_shared_reminder, update_preferences
from app.api.opportunities import create_opportunity, list_opportunities, update_opportunity
from app.core.access import visible_owner_ids
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models import Activity, Lead, Notification, Opportunity, Team, User
from app.models.activity import ActivityType
from app.models.lead import LeadStatus
from app.models.opportunity import OpportunityStage
from app.models.user import UserRole
from app.schemas.lead import LeadCreate, LeadUpdate
from app.schemas.notification import NotificationPreferenceItem, ReminderCreate
from app.schemas.opportunity import OpportunityCreate, OpportunityUpdate
from app.services.notifications import scan_overdue_and_stalled, send_digests


def fake_request() -> Request:
    return Request({"type": "http", "method": "POST", "path": "/", "headers": [], "client": ("127.0.0.1", 5000), "query_string": b"", "scheme": "http", "server": ("testserver", 80)})


def setup_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    team = Team(name="Enterprise")
    db.add(team)
    db.flush()
    admin = User(email="salesadmin@example.com", full_name="Sales Admin", hashed_password=hash_password("adminpass1"), role=UserRole.SALES_ADMIN)
    manager = User(email="manager@example.com", full_name="Manager", hashed_password=hash_password("managerpass1"), role=UserRole.SALES_MANAGER, team_id=team.id)
    db.add_all([admin, manager])
    db.commit()
    db.refresh(admin)
    db.refresh(manager)
    agent = User(email="agent@example.com", full_name="Agent", hashed_password=hash_password("agentpass1"), role=UserRole.SALES_REPRESENTATIVE, team_id=team.id, manager_id=manager.id)
    db.add(agent)
    db.commit()
    for user in (admin, manager, agent):
        db.refresh(user)
    return db, admin, manager, agent


def test_automatic_notifications_for_client_and_deal_events():
    db, admin, manager, agent = setup_database()
    lead = create_lead(LeadCreate(first_name="Ada", last_name="Lovelace", email="ada@example.com"), db, agent, fake_request())
    created = db.query(Notification).filter(Notification.event == "client.created").all()
    assert {item.user_id for item in created} == {manager.id, agent.id}
    assert admin.id not in {item.user_id for item in created}
    owner_notification = next(item for item in created if item.user_id == agent.id)
    manager_notification = next(item for item in created if item.user_id == manager.id)
    assert owner_notification.title == "New lead added: Ada Lovelace"
    assert manager_notification.title == "Agent added a lead: Ada Lovelace"

    update_lead(lead.id, LeadUpdate(status=LeadStatus.CONVERTED), db, manager, fake_request())
    converted = db.query(Notification).filter(Notification.event == "lead.converted").all()
    assert {item.user_id for item in converted} == {manager.id, agent.id}
    assert admin.id not in {item.user_id for item in converted}

    deal = create_opportunity(OpportunityCreate(name="Rollout", amount=250000, stage=OpportunityStage.PROPOSAL), db, agent, fake_request())
    update_opportunity(deal.id, OpportunityUpdate(stage=OpportunityStage.WON), db, agent, fake_request())
    won = db.query(Notification).filter(Notification.event == "deal.won").all()
    assert {item.user_id for item in won} == {manager.id, agent.id}
    assert admin.id not in {item.user_id for item in won}
    assert all("Rollout" in item.title for item in won)
    db.close()


def test_it_solution_opportunity_metadata_and_filters():
    db, _, _, agent = setup_database()
    renewal = create_opportunity(
        OpportunityCreate(
            name="Microsoft 365 renewal",
            amount=720000,
            solution_type="software_licensing",
            oem_vendor="Microsoft",
            sku_reference="M365-E3",
            license_seats=800,
            contract_term_months=12,
            renewal_date=datetime.utcnow() + timedelta(days=30),
            quote_reference="QT-2026-101",
            gross_margin_percent=14.5,
        ),
        db,
        agent,
        fake_request(),
    )
    assert renewal.solution_type == "software_licensing"
    assert renewal.oem_vendor == "Microsoft"
    assert renewal.license_seats == 800
    assert float(renewal.gross_margin_percent) == 14.5

    results = list_opportunities(db, agent, solution_type="software_licensing", oem_vendor="micro", limit=50, offset=0)
    assert [deal.id for deal in results] == [renewal.id]
    db.close()


def test_manager_cannot_see_another_teams_records_even_if_direct_report_is_misconfigured():
    db, _, manager, _ = setup_database()
    other_team = Team(name="Other team")
    db.add(other_team)
    db.flush()
    other_manager = User(
        email="other-manager@example.com",
        full_name="Other Manager",
        hashed_password=hash_password("otherpass1"),
        role=UserRole.SALES_MANAGER,
        team_id=other_team.id,
    )
    db.add(other_manager)
    db.flush()
    other_agent = User(
        email="other-agent@example.com",
        full_name="Other Agent",
        hashed_password=hash_password("otheragent1"),
        role=UserRole.SALES_REPRESENTATIVE,
        team_id=other_team.id,
        # Simulates an incorrect hierarchy assignment that must not leak data.
        manager_id=manager.id,
    )
    db.add(other_agent)
    db.commit()

    assert other_agent.id not in visible_owner_ids(db, manager)
    db.close()


def test_overdue_escalation_dedupe_preferences_and_digests():
    db, admin, manager, agent = setup_database()
    activity = Activity(type=ActivityType.FOLLOW_UP, subject="Call Ada", owner_id=agent.id, due_at=datetime.utcnow() - timedelta(days=1), visibility="shared")
    db.add(activity)
    db.commit()

    first = scan_overdue_and_stalled(db)
    db.commit()
    assert first["overdue_reminders"] == 1
    assert db.query(Notification).filter(Notification.event == "follow_up.overdue").count() == 2

    second = scan_overdue_and_stalled(db)
    db.commit()
    assert second["notifications_created"] == 0

    update_preferences(
        [NotificationPreferenceItem(event="deal.stalled", channel="in_app", enabled=False)],
        db,
        agent,
    )
    preferences = update_preferences([], db, agent)
    stalled_preference = next(
        item for item in preferences if item.event == "deal.stalled" and item.channel == "in_app"
    )
    assert stalled_preference.enabled is False
    assert stalled_preference.label == "High-value deal stalled"
    stalled = Opportunity(
        name="Stalled enterprise deal",
        amount=500000,
        stage=OpportunityStage.NEGOTIATION,
        owner_id=agent.id,
        updated_at=datetime.utcnow() - timedelta(days=20),
    )
    db.add(stalled)
    db.commit()
    result = scan_overdue_and_stalled(db)
    db.commit()
    assert result["stalled_deals"] == 1
    stalled_notifications = db.query(Notification).filter(Notification.event == "deal.stalled").all()
    assert stalled_notifications
    assert all(item.user_id != agent.id for item in stalled_notifications)
    # Only the owner's own manager is notified; other managers and the
    # Superadmin are never sent another team's deal details.
    assert {item.user_id for item in stalled_notifications} == {manager.id}
    assert admin.id not in {item.user_id for item in stalled_notifications}

    digest = send_digests(db, "daily")
    db.commit()
    assert digest["recipients"] == 3
    assert db.query(Notification).filter(Notification.event == "digest.daily").count() == 3
    db.close()


def test_shared_reminder_creation_notifies_assignee():
    db, admin, manager, agent = setup_database()
    response = create_shared_reminder(
        ReminderCreate(subject="Review proposal", due_at=datetime.utcnow() + timedelta(days=1), owner_id=agent.id),
        db,
        manager,
    )
    assert response["owner_id"] == agent.id
    activity = db.get(Activity, response["activity_id"])
    assert activity.owner_id == agent.id
    reminder = db.query(Notification).filter(Notification.event == "reminder.created").all()
    assert {item.user_id for item in reminder} == {agent.id}
    db.close()
