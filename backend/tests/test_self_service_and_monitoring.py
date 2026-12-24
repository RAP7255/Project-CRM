import os
from datetime import datetime, timedelta
from decimal import Decimal

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.api.admin import (
    list_active_sessions,
    revoke_all_user_sessions,
    security_summary,
    system_health,
    unlock_user,
)
from app.api.auth import create_user_session, revoke_other_sessions, update_me
from app.core.database import Base, SessionLocal, engine
from app.core.security import create_access_token, hash_password
from app.models import Activity, Lead, Opportunity, Team, User
from app.models.activity import ActivityType
from app.models.lead import LeadStatus
from app.models.opportunity import OpportunityStage
from app.models.user import UserRole
from app.schemas.auth import ProfileUpdate
from app.services.performance import build_my_performance


def fake_request() -> Request:
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/",
            "headers": [(b"user-agent", b"pytest")],
            "client": ("127.0.0.1", 5000),
            "query_string": b"",
            "scheme": "http",
            "server": ("testserver", 80),
        }
    )


def setup_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    team = Team(name="Growth")
    db.add(team)
    db.flush()
    admin = User(
        email="super@example.com",
        full_name="Super Admin",
        hashed_password=hash_password("superpass1"),
        role=UserRole.IT_ADMIN,
    )
    manager = User(
        email="manager@example.com",
        full_name="Sales Manager",
        hashed_password=hash_password("managerpass1"),
        role=UserRole.SALES_MANAGER,
        team_id=team.id,
    )
    db.add_all([admin, manager])
    db.flush()
    agent = User(
        email="agent@example.com",
        full_name="Ada Agent",
        hashed_password=hash_password("agentpass1"),
        role=UserRole.SALES_REPRESENTATIVE,
        team_id=team.id,
        manager_id=manager.id,
    )
    db.add(agent)
    db.commit()
    for user in (admin, manager, agent):
        db.refresh(user)
    return db, admin, manager, agent


def add_agent_records(db, agent):
    now = datetime.utcnow()
    lead = Lead(
        first_name="Grace",
        last_name="Hopper",
        email="grace@example.com",
        status=LeadStatus.CONTACTED,
        owner_id=agent.id,
        created_at=now,
        updated_at=now,
    )
    won = Opportunity(
        name="Compiler renewal",
        amount=Decimal("5000.00"),
        stage=OpportunityStage.WON,
        probability=100,
        owner_id=agent.id,
        created_at=now - timedelta(days=10),
        updated_at=now,
    )
    open_deal = Opportunity(
        name="Debugger expansion",
        amount=Decimal("10000.00"),
        stage=OpportunityStage.PROPOSAL,
        probability=50,
        owner_id=agent.id,
        created_at=now - timedelta(days=5),
        updated_at=now - timedelta(days=20),
    )
    lost = Opportunity(
        name="Old proposal",
        amount=Decimal("2000.00"),
        stage=OpportunityStage.LOST,
        probability=0,
        owner_id=agent.id,
        created_at=now - timedelta(days=40),
        updated_at=now - timedelta(days=30),
    )
    db.add_all([lead, won, open_deal, lost])
    db.flush()
    db.add_all(
        [
            Activity(type=ActivityType.CALL, subject="Discovery call", owner_id=agent.id, created_at=now),
            Activity(
                type=ActivityType.TASK,
                subject="Send recap",
                owner_id=agent.id,
                is_completed=True,
                completed_at=now,
                created_at=now,
            ),
            Activity(
                type=ActivityType.FOLLOW_UP,
                subject="Overdue check-in",
                owner_id=agent.id,
                due_at=now - timedelta(days=2),
                created_at=now,
            ),
        ]
    )
    db.commit()
    return lead, won, open_deal, lost


def test_only_superadmin_can_update_profile_details():
    db, admin, _, agent = setup_database()
    with pytest.raises(HTTPException) as error:
        update_me(
            ProfileUpdate(full_name="Ada Lovelace", phone="+91 90000 00000", job_title="Account Executive"),
            db,
            agent,
            fake_request(),
        )
    assert error.value.status_code == 403
    assert "only change your password" in error.value.detail

    updated = update_me(
        ProfileUpdate(full_name="Ada Lovelace", phone="+91 90000 00000", job_title="Account Executive"),
        db,
        admin,
        fake_request(),
    )
    assert updated.full_name == "Ada Lovelace"
    assert updated.phone == "+91 90000 00000"
    assert updated.job_title == "Account Executive"
    db.close()


def test_self_service_session_revocation():
    db, _, _, agent = setup_database()
    current, _ = create_user_session(db, agent, fake_request())
    other, _ = create_user_session(db, agent, fake_request())
    db.commit()
    token = create_access_token(agent.id, session_id=current.id)
    result = revoke_other_sessions(token, db, agent, fake_request())
    db.refresh(current)
    db.refresh(other)
    assert result["revoked"] == 1
    assert current.revoked_at is None
    assert other.revoked_at is not None
    db.close()


def test_admin_monitoring_health_sessions_and_lockout_controls():
    db, admin, _, agent = setup_database()
    session, _ = create_user_session(db, agent, fake_request())
    agent.locked_until = datetime.utcnow() + timedelta(minutes=10)
    agent.failed_login_attempts = 4
    db.commit()

    summary = security_summary(db, admin)
    assert summary.locked_accounts == 1
    assert summary.active_sessions >= 1

    health = system_health(db, admin)
    assert health.status == "ok"
    assert health.database_connected is True
    assert health.counts["users"] == 3
    assert health.counts["active_sessions"] >= 1
    assert health.security["locked_accounts"] == 1
    assert health.configuration["ai_provider"] == "none"
    assert health.configuration["email_from_name"] == "Administrator - Clarity"
    assert health.database_dialect == "sqlite"

    active = list_active_sessions(db, admin, True, 200)
    assert any(item.user_email == agent.email and item.id == session.id for item in active)

    unlocked = unlock_user(agent.id, db, admin, fake_request())
    assert unlocked.locked_until is None
    assert unlocked.failed_login_attempts == 0

    revoked = revoke_all_user_sessions(agent.id, db, admin, fake_request())
    db.refresh(session)
    assert revoked["revoked"] >= 1
    assert session.revoked_at is not None
    db.close()


def test_personal_performance_is_scoped_and_explained():
    db, _, _, agent = setup_database()
    add_agent_records(db, agent)

    performance = build_my_performance(db, agent)
    metrics = {metric.key: metric.value for metric in performance.metrics}
    assert metrics["leads"] == 1
    assert metrics["activities"] == 3
    assert metrics["won_mtd"] == 5000
    assert metrics["pipeline"] == 10000
    assert metrics["forecast"] == 5000
    assert metrics["win_rate"] == 50
    assert metrics["overdue"] == 1
    assert performance.streak_days >= 1
    assert 0 <= performance.momentum <= 100
    assert any(item.key == "overdue" for item in performance.focus)
    assert any(focus.key.startswith("stale-") for focus in performance.focus)
    assert len(performance.revenue_trend.points) == 6
    assert performance.revenue_trend.points[-1].label == datetime.utcnow().strftime("%b %Y")
    assert performance.activity_mix[0].key == "call" and performance.activity_mix[0].count == 1
    won_stage = next(stage for stage in performance.pipeline if stage.key == "won")
    assert won_stage.count == 1 and won_stage.value == 5000
    assert performance.recent_wins and performance.recent_wins[0].amount == 5000
    db.close()
