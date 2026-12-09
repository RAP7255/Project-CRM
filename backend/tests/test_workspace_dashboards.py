import os
from datetime import datetime, timedelta

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from app.api.dashboard import get_workspace, search
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models import Activity, Lead, Opportunity, Team, User
from app.models.activity import ActivityType
from app.models.opportunity import OpportunityStage
from app.models.user import UserRole
from app.services.analytics import build_workspace_dashboard


def setup_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    team = Team(name="Enterprise")
    db.add(team)
    db.flush()
    it_admin = User(email="it@example.com", full_name="IT Admin", hashed_password=hash_password("itpass123"), role=UserRole.IT_ADMIN)
    hr_admin = User(email="hr@example.com", full_name="HR Admin", hashed_password=hash_password("hrpass123"), role=UserRole.HR_ADMIN)
    sales_admin = User(email="sales@example.com", full_name="Sales Admin", hashed_password=hash_password("salespass1"), role=UserRole.SALES_ADMIN)
    manager = User(email="manager@example.com", full_name="Manager", hashed_password=hash_password("managerpass1"), role=UserRole.SALES_MANAGER, team_id=team.id)
    db.add_all([it_admin, hr_admin, sales_admin, manager])
    db.commit()
    db.refresh(manager)
    agent = User(email="agent@example.com", full_name="Agent", hashed_password=hash_password("agentpass1"), role=UserRole.SALES_REPRESENTATIVE, team_id=team.id, manager_id=manager.id)
    db.add(agent)
    db.commit()
    for user in (it_admin, hr_admin, sales_admin, manager, agent):
        db.refresh(user)
    return db, it_admin, hr_admin, sales_admin, manager, agent


def test_workspace_dashboards_are_role_specific():
    db, it_admin, hr_admin, sales_admin, manager, agent = setup_database()
    lead = Lead(first_name="Ada", last_name="Lovelace", email="ada@example.com", owner_id=agent.id, company_id=None)
    db.add(lead)
    db.add(Opportunity(name="Rollout", amount=250000, stage=OpportunityStage.PROPOSAL, probability=60, owner_id=agent.id, solution_type="cloud", gross_margin_percent=12, renewal_date=datetime.utcnow() + timedelta(days=20)))
    db.add(Activity(type=ActivityType.FOLLOW_UP, subject="Call Ada", owner_id=agent.id, due_at=datetime.utcnow() - timedelta(days=1)))
    db.add(Activity(type=ActivityType.NOTE, subject="Private note", owner_id=agent.id, visibility="private"))
    db.commit()

    it_dashboard = build_workspace_dashboard(db, it_admin)
    assert it_dashboard.role == UserRole.IT_ADMIN
    assert {card.key for card in it_dashboard.cards} >= {"active_users", "active_sessions", "failed_logins"}

    # Legacy roles are inactive and receive no customer data.
    hr_dashboard = build_workspace_dashboard(db, hr_admin)
    assert hr_dashboard.tables == []
    assert hr_dashboard.alerts[0].key == "legacy-role"

    manager_dashboard = build_workspace_dashboard(db, manager)
    assert manager_dashboard.role == UserRole.SALES_MANAGER
    assert any(card.key == "overdue" for card in manager_dashboard.cards)
    assert next(card for card in manager_dashboard.cards if card.key == "renewals_due").value == 1
    assert any(chart.key == "solution_mix" for chart in manager_dashboard.charts)
    assert any(table.key == "renewal_calendar" for table in manager_dashboard.tables)
    performance = next(table for table in manager_dashboard.tables if table.key == "team_performance")
    agent_row = next(row for row in performance.rows if row["name"] == "Agent")
    # Private notes are not counted towards manager-visible activity totals.
    assert agent_row["activities_completed"] == 0
    assert agent_row["overdue_follow_ups"] == 1

    sales_dashboard = build_workspace_dashboard(db, sales_admin)
    assert any(card.key == "forecast" for card in sales_dashboard.cards)
    assert any(chart.key == "source_roi" for chart in sales_dashboard.charts)

    agent_dashboard = build_workspace_dashboard(db, agent)
    assert agent_dashboard.role == UserRole.SALES_REPRESENTATIVE
    assert any(card.key == "my_leads" for card in agent_dashboard.cards)
    assert any(card.key == "renewals_due" for card in agent_dashboard.cards)
    assert any(chart.key == "solution_mix" for chart in agent_dashboard.charts)
    assert agent_dashboard.tables[0].key == "priorities"

    # Endpoint wrappers behave identically.
    assert get_workspace(db, manager).role == UserRole.SALES_MANAGER
    results = search(db, agent, q="Ada", limit=5)
    assert any(hit.entity_type == "lead" and hit.title == "Ada Lovelace" for hit in results.hits)
    db.close()


def test_manager_cannot_search_other_teams_records():
    db, it_admin, hr_admin, sales_admin, manager, agent = setup_database()
    other_team = Team(name="SMB")
    db.add(other_team)
    db.flush()
    outsider = User(email="outsider@example.com", full_name="Outsider", hashed_password=hash_password("outsider1"), role=UserRole.SALES_REPRESENTATIVE, team_id=other_team.id)
    db.add(outsider)
    db.commit()
    db.refresh(outsider)
    db.add(Lead(first_name="Grace", last_name="Hopper", email="grace@example.com", owner_id=outsider.id))
    db.commit()

    manager_results = search(db, manager, q="Grace", limit=5)
    admin_results = search(db, sales_admin, q="Grace", limit=5)
    assert not manager_results.hits
    # No Manager role can read another team's records.
    assert not admin_results.hits
    db.close()
