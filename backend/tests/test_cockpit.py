import os
from datetime import datetime, timedelta

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models import Activity, Lead, Opportunity, Team, User
from app.models.activity import ActivityType
from app.models.opportunity import OpportunityStage
from app.models.user import UserRole
from app.services.cockpit import build_cockpit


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


def test_manager_cockpit_scopes_forecast_workload_and_hygiene():
    db, manager, agent, outsider = setup_database()
    now = datetime.utcnow()
    db.add_all(
        [
            Opportunity(
                name="Strong deal",
                amount=200000,
                stage=OpportunityStage.PROPOSAL,
                probability=80,
                owner_id=agent.id,
                expected_close_date=now + timedelta(days=20),
                updated_at=now - timedelta(days=1),
            ),
            Opportunity(
                name="Stalled deal",
                amount=100000,
                stage=OpportunityStage.NEGOTIATION,
                probability=20,
                owner_id=agent.id,
                expected_close_date=now - timedelta(days=4),
                updated_at=now - timedelta(days=30),
            ),
            Opportunity(
                name="Won deal",
                amount=50000,
                stage=OpportunityStage.WON,
                probability=100,
                owner_id=agent.id,
                updated_at=now - timedelta(days=5),
            ),
            Opportunity(
                name="Lost deal",
                amount=30000,
                stage=OpportunityStage.LOST,
                probability=0,
                owner_id=agent.id,
                updated_at=now - timedelta(days=6),
            ),
            Opportunity(
                name="Hidden deal",
                amount=999999,
                stage=OpportunityStage.PROPOSAL,
                probability=90,
                owner_id=outsider.id,
            ),
            Lead(
                first_name="Grace",
                last_name="Hopper",
                email="grace@example.com",
                status="contacted",
                owner_id=agent.id,
            ),
            Activity(
                type=ActivityType.FOLLOW_UP,
                subject="Call Grace",
                owner_id=agent.id,
                due_at=now - timedelta(days=1),
                created_at=now - timedelta(days=1),
                interaction_at=now - timedelta(days=1),
            ),
        ]
    )
    db.commit()

    cockpit = build_cockpit(db, manager, now=now)

    assert cockpit.role_label == "Manager"
    assert cockpit.metrics[0].value == 2
    assert next(metric for metric in cockpit.metrics if metric.key == "pipeline").value == 300000
    assert next(metric for metric in cockpit.metrics if metric.key == "forecast").value == 180000
    assert next(metric for metric in cockpit.metrics if metric.key == "overdue").value == 1
    assert next(metric for metric in cockpit.metrics if metric.key == "at_risk").value == 1
    assert next(metric for metric in cockpit.metrics if metric.key == "win_rate").value == 50

    assert [bucket.key for bucket in cockpit.forecast] == ["commit", "probable", "pipeline"]
    assert cockpit.forecast[0].value == 200000
    assert cockpit.forecast[2].value == 100000

    agent_row = next(row for row in cockpit.team_load if row.user_id == agent.id)
    assert agent_row.open_deals == 2
    assert agent_row.pipeline_value == 300000
    assert agent_row.overdue_followups == 1
    assert agent_row.leads == 1
    assert agent_row.win_rate == 50

    assert all(item.owner != "Outsider" for item in cockpit.hygiene)
    assert any(item.name == "Stalled deal" and item.risk_level == "high" for item in cockpit.hygiene)
    assert [win.name for win in cockpit.recent_wins] == ["Won deal"]
    assert any(item.signal == "Follow-up backlog" for item in cockpit.coaching) is False
    assert any(item.signal == "Quiet pipeline" for item in cockpit.coaching) is False
    db.close()
