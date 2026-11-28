import os

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.api.admin import (
    assign_record,
    create_invite,
    create_team,
    create_user,
    list_audit_logs,
    update_user,
)
from app.api.auth import accept_invite, login
from app.api.leads import create_lead
from app.core.access import visible_owner_ids
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models import AuditLog, Lead, Team, User, UserInvite
from app.models.user import UserRole
from app.schemas.admin import AdminUserCreate, AdminUserUpdate, AssignmentRequest, InviteCreate, TeamCreate
from app.schemas.auth import LoginRequest
from app.schemas.admin import InviteAcceptRequest
from app.schemas.lead import LeadCreate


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
    admin = User(
        email="it@example.com",
        full_name="IT Admin",
        hashed_password=hash_password("adminpass1"),
        role=UserRole.IT_ADMIN,
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)
    return db, admin


def test_invitation_login_lockout_and_deactivation():
    db, admin = setup_database()
    invite = create_invite(
        InviteCreate(email="agent@example.com", full_name="New Agent", role=UserRole.SALES_REPRESENTATIVE),
        db,
        admin,
        fake_request(),
    )
    assert invite.token
    assert db.query(UserInvite).count() == 1

    token = accept_invite(
        InviteAcceptRequest(token=invite.token, password="agentpass1"),
        db,
        fake_request(),
    )
    assert token.user.email == "agent@example.com"
    assert token.access_token

    login(LoginRequest(email="agent@example.com", password="agentpass1"), db, fake_request())
    assert db.query(AuditLog).filter(AuditLog.action == "auth.login", AuditLog.success.is_(True)).count() >= 1

    for _ in range(5):
        with pytest.raises(HTTPException):
            login(LoginRequest(email="agent@example.com", password="wrongpass1"), db, fake_request())
    with pytest.raises(HTTPException) as locked:
        login(LoginRequest(email="agent@example.com", password="agentpass1"), db, fake_request())
    assert locked.value.status_code == 423

    agent = db.query(User).filter(User.email == "agent@example.com").one()
    agent.locked_until = None
    db.commit()
    update_user(agent.id, AdminUserUpdate(is_active=False), db, admin, fake_request())
    with pytest.raises(HTTPException) as inactive:
        login(LoginRequest(email="agent@example.com", password="agentpass1"), db, fake_request())
    assert inactive.value.status_code == 403
    db.close()


def test_team_scoping_and_assignment_audit():
    db, admin = setup_database()
    team = create_team(TeamCreate(name="Enterprise", department="Sales"), db, admin, fake_request())
    manager = create_user(
        AdminUserCreate(
            email="manager@example.com",
            full_name="Sales Manager",
            password="managerpass1",
            role=UserRole.SALES_MANAGER,
            team_id=team.id,
        ),
        db,
        admin,
        fake_request(),
    )
    agent = create_user(
        AdminUserCreate(
            email="rep@example.com",
            full_name="Sales Agent",
            password="agentpass1",
            role=UserRole.SALES_REPRESENTATIVE,
            team_id=team.id,
            manager_id=manager.id,
        ),
        db,
        admin,
        fake_request(),
    )
    assert set(visible_owner_ids(db, manager)) == {manager.id, agent.id}

    # Superadmin creates accounts; the Manager owns customer records.
    lead = create_lead(
        LeadCreate(first_name="Ada", last_name="Lovelace", email="ada@example.com"),
        db,
        manager,
        fake_request(),
    )
    assign_record(
        AssignmentRequest(entity_type="lead", entity_id=lead.id, owner_id=agent.id),
        db,
        manager,
        fake_request(),
    )
    db.refresh(lead)
    assert lead.owner_id == agent.id
    logs = list_audit_logs(db, admin, action="record.reassigned", limit=100, offset=0)
    assert logs and logs[0].entity_id == lead.id
    assert logs[0].actor_name == "Sales Manager"
    assert db.query(Team).count() == 1
    assert db.query(Lead).count() == 1
    db.close()
