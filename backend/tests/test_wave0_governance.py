import os
from datetime import datetime, timedelta

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from fastapi import HTTPException
import pytest
from starlette.requests import Request

from app.api.admin import create_user
from app.api.leads import create_lead, update_lead
from app.api.reports import generate_report, list_reports, read_report
from app.core.access import require_business_access, visible_owner_ids
from app.core.audit_middleware import summarize_body
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models import AuditLog, Lead, Notification, Team, User
from app.models.lead import LeadStatus
from app.models.user import UserRole
from app.schemas.admin import AdminUserCreate
from app.schemas.lead import LeadCreate, LeadUpdate
from app.services.employee_ids import EMPLOYEE_ID_PATTERN, ensure_employee_id, generate_employee_id, validate_employee_id


def setup_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    superadmin = User(
        email="it@example.com",
        full_name="Super Admin",
        hashed_password=hash_password("superpass1"),
        role=UserRole.IT_ADMIN,
    )
    db.add(superadmin)
    db.flush()
    ensure_employee_id(db, superadmin)
    db.commit()
    db.refresh(superadmin)
    return db, superadmin


def fake_request() -> Request:
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/",
            "headers": [],
            "client": ("127.0.0.1", 5000),
            "query_string": b"",
            "scheme": "http",
            "server": ("testserver", 80),
        }
    )


def seed_team(db, superadmin):
    team = Team(name="Enterprise")
    db.add(team)
    db.flush()
    manager = create_user(
        AdminUserCreate(
            email="manager@example.com",
            full_name="Team Manager",
            password="managerpass1",
            role=UserRole.ADMIN,
            team_id=team.id,
        ),
        db,
        superadmin,
        fake_request(),
    )
    agent = create_user(
        AdminUserCreate(
            email="agent@example.com",
            full_name="Sales Agent",
            password="agentpass1",
            role=UserRole.SALES_REPRESENTATIVE,
            team_id=team.id,
            manager_id=manager.id,
        ),
        db,
        superadmin,
        fake_request(),
    )
    db.refresh(manager)
    db.refresh(agent)
    return team, manager, agent


def test_employee_ids_are_unique_role_prefixed_and_immutable():
    db, superadmin = setup_database()
    team, manager, agent = seed_team(db, superadmin)

    assert EMPLOYEE_ID_PATTERN.fullmatch(superadmin.employee_id or "")
    assert superadmin.employee_id.startswith("SUP-")
    assert manager.employee_id.startswith("MGR-")
    assert agent.employee_id.startswith("AGT-")
    assert len({superadmin.employee_id, manager.employee_id, agent.employee_id}) == 3

    next_id = generate_employee_id(db, UserRole.SALES_REPRESENTATIVE)
    assert next_id.startswith("AGT-")
    assert next_id != agent.employee_id
    with pytest.raises(ValueError):
        validate_employee_id("MGR-2026-00001", UserRole.SALES_REPRESENTATIVE)

    original = agent.employee_id
    agent.full_name = "Renamed Agent"
    db.commit()
    assert agent.employee_id == original
    db.close()


def test_superadmin_has_no_business_data_or_reports():
    db, superadmin = setup_database()
    team, manager, agent = seed_team(db, superadmin)
    create_lead(
        LeadCreate(first_name="Ada", last_name="Lovelace", email="ada@example.com"),
        db,
        agent,
        fake_request(),
    )
    report = generate_report(db, manager, period="weekly")

    with pytest.raises(HTTPException) as denied:
        require_business_access(superadmin)
    assert denied.value.status_code == 403
    assert visible_owner_ids(db, superadmin) == []
    assert list_reports(db, superadmin, period=None, limit=30, offset=0) == []
    with pytest.raises(HTTPException) as hidden:
        read_report(report.id, db, superadmin)
    assert hidden.value.status_code == 404
    # The Manager sees the team report; the Agent cannot see another user's report.
    assert [item.id for item in list_reports(db, manager, period=None, limit=30, offset=0)] == [report.id]
    assert list_reports(db, agent, period=None, limit=30, offset=0) == []
    db.close()


def test_status_reversal_requires_reason_and_alerts_manager():
    db, superadmin = setup_database()
    team, manager, agent = seed_team(db, superadmin)
    lead = create_lead(
        LeadCreate(first_name="Grace", last_name="Hopper", email="grace@example.com"),
        db,
        agent,
        fake_request(),
    )
    update_lead(lead.id, LeadUpdate(status=LeadStatus.CONTACTED), db, agent, fake_request())
    update_lead(lead.id, LeadUpdate(status=LeadStatus.QUALIFIED), db, agent, fake_request())

    with pytest.raises(HTTPException) as missing_reason:
        update_lead(lead.id, LeadUpdate(status=LeadStatus.LOST), db, agent, fake_request())
    assert missing_reason.value.status_code == 422
    db.rollback()

    update_lead(
        lead.id,
        LeadUpdate(status=LeadStatus.LOST, status_reason="Budget approved for another vendor"),
        db,
        agent,
        fake_request(),
    )
    alert = (
        db.query(Notification)
        .filter(Notification.user_id == manager.id, Notification.event == "lead.status_reversed")
        .first()
    )
    assert alert is not None
    assert "qualified → lost" in alert.body
    audit = db.query(AuditLog).filter(AuditLog.action == "lead.status_reversed").first()
    assert audit is not None
    assert audit.details["actor_employee_id"] == agent.employee_id
    db.close()


def test_audit_request_summary_redacts_secrets():
    summary = summarize_body(b'{"password":"secret123","notes":"private","amount":25000}')
    assert summary["password"] == "[redacted]"
    assert summary["notes"] == "[redacted]"
    assert summary["amount"] == 25000


def test_legacy_roles_are_inactive_and_outside_business_scope():
    db, superadmin = setup_database()
    legacy = User(
        email="legacy@example.com",
        full_name="Legacy Viewer",
        hashed_password=hash_password("legacy123"),
        role=UserRole.VIEWER,
    )
    db.add(legacy)
    db.commit()
    db.refresh(legacy)
    assert visible_owner_ids(db, legacy) == []
    with pytest.raises(HTTPException) as denied:
        require_business_access(legacy)
    assert denied.value.status_code == 403
    db.close()
