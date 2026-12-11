import json
import os
from datetime import datetime, timedelta

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.api import leads as leads_api
from app.api.leads import export_leads
from app.api.reports import download_report_csv
from app.core.database import Base, SessionLocal, engine
from app.core.rate_limit import limiter
from app.core.security import hash_password
from app.models import AuditLog, Lead, Report, Team, User
from app.models.lead import LeadStatus
from app.models.user import UserRole


def fake_request() -> Request:
    return Request({
        "type": "http",
        "method": "GET",
        "path": "/api/v1/leads/export",
        "headers": [],
        "client": ("203.0.113.9", 5000),
        "query_string": b"",
        "scheme": "http",
        "server": ("testserver", 80),
    })


def setup_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    limiter._hits.clear()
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
    db.flush()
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
        hashed_password=hash_password("outsiderpass1"),
        role=UserRole.SALES_REPRESENTATIVE,
    )
    db.add_all([agent, outsider])
    db.commit()
    for user in (manager, agent, outsider):
        db.refresh(user)
    return db, manager, agent, outsider


def add_lead(db, owner: User, first: str, last: str, status: LeadStatus = LeadStatus.NEW) -> Lead:
    lead = Lead(first_name=first, last_name=last, email=f"{first.lower()}@example.com", owner_id=owner.id, status=status)
    db.add(lead)
    db.commit()
    db.refresh(lead)
    return lead


def run_export(db, user: User, status=None, search=None, owner_id=None):
    return export_leads(fake_request(), db, user, status, search, owner_id)


def test_lead_export_is_scoped_to_the_caller_and_audited():
    db, manager, agent, outsider = setup_database()
    add_lead(db, agent, "Ada", "Lovelace")
    add_lead(db, outsider, "Grace", "Hopper")

    response = run_export(db, agent)
    body = response.body.decode("utf-8")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment; filename=\"clarity-leads-" in response.headers["content-disposition"]
    assert response.headers["x-export-rows"] == "1"
    assert "Ada" in body
    assert "Grace" not in body

    audit = db.query(AuditLog).filter(AuditLog.action == "data.exported").one()
    assert audit.actor_id == agent.id
    assert audit.entity_type == "lead"
    assert audit.ip_address == "203.0.113.9"
    assert audit.details["dataset"] == "leads"
    assert audit.details["format"] == "csv"
    assert audit.details["rows"] == 1
    assert audit.details["truncated"] is False
    db.close()


def test_lead_export_applies_status_and_search_filters():
    db, _, agent, _ = setup_database()
    add_lead(db, agent, "Ada", "Lovelace", LeadStatus.QUALIFIED)
    add_lead(db, agent, "Alan", "Turing", LeadStatus.NEW)

    qualified = run_export(db, agent, status=LeadStatus.QUALIFIED)
    new_leads = run_export(db, agent, status=LeadStatus.NEW)
    searched = run_export(db, agent, search="turing")

    assert "Ada" in qualified.body.decode("utf-8")
    assert "Alan" not in qualified.body.decode("utf-8")
    assert "Alan" in new_leads.body.decode("utf-8")
    assert "Alan" in searched.body.decode("utf-8")
    assert "Ada" not in searched.body.decode("utf-8")
    assert db.query(AuditLog).filter(AuditLog.action == "data.exported").count() == 3
    db.close()


def test_lead_export_caps_rows_and_flags_truncation(monkeypatch):
    db, _, agent, _ = setup_database()
    for index in range(4):
        add_lead(db, agent, f"Lead{index}", "Example")
    monkeypatch.setattr(leads_api, "EXPORT_MAX_ROWS", 2)

    response = run_export(db, agent)

    assert response.headers["x-export-rows"] == "2"
    assert response.headers["x-export-truncated"] == "true"
    audit = db.query(AuditLog).filter(AuditLog.action == "data.exported").one()
    assert audit.details["rows"] == 2
    assert audit.details["truncated"] is True
    db.close()


def test_repeated_exports_are_throttled():
    db, _, agent, _ = setup_database()
    add_lead(db, agent, "Ada", "Lovelace")

    for _ in range(leads_api.EXPORT_LIMIT_PER_MINUTE):
        assert run_export(db, agent).status_code == 200

    with pytest.raises(HTTPException) as error:
        run_export(db, agent)
    assert error.value.status_code == 429
    assert "Retry-After" in error.value.headers
    db.close()


def test_report_export_is_audited():
    db, manager, agent, _ = setup_database()
    payload = {
        "period": "monthly",
        "period_start": "2026-11-01T00:00:00",
        "period_end": "2026-11-30T23:59:59",
        "metrics": {"won_revenue": 120000},
        "funnel": [{"label": "New", "count": 4}],
        "agents": [],
        "sources": [],
        "solutions": [],
        "renewals": [],
        "lost_reasons": [],
        "risks": [],
        "recommendations": [],
    }
    report = Report(
        period="monthly",
        period_start=datetime(2026, 11, 1),
        period_end=datetime(2026, 11, 30),
        title="Monthly report",
        payload=json.dumps(payload),
        created_by_id=agent.id,
    )
    db.add(report)
    db.commit()
    db.refresh(report)

    response = download_report_csv(report.id, fake_request(), db, agent)
    audit = db.query(AuditLog).filter(AuditLog.action == "report.exported").one()

    assert response.status_code == 200
    assert response.headers["x-export-rows"] == "5"
    assert audit.actor_id == agent.id
    assert audit.entity_type == "report"
    assert audit.entity_id == report.id
    assert audit.details["format"] == "csv"
    assert audit.details["period"] == "monthly"
    assert audit.ip_address == "203.0.113.9"
    db.close()


def test_report_export_hides_other_agents_reports():
    db, manager, agent, outsider = setup_database()
    report = Report(
        period="weekly",
        period_start=datetime.utcnow() - timedelta(days=7),
        period_end=datetime.utcnow(),
        title="Private report",
        payload=json.dumps({
            "period": "weekly",
            "period_start": "2026-11-01T00:00:00",
            "period_end": "2026-11-07T23:59:59",
            "metrics": {},
            "funnel": [],
            "agents": [],
            "sources": [],
            "solutions": [],
            "renewals": [],
            "lost_reasons": [],
            "risks": [],
            "recommendations": [],
        }),
        created_by_id=outsider.id,
    )
    db.add(report)
    db.commit()
    db.refresh(report)

    with pytest.raises(HTTPException) as error:
        download_report_csv(report.id, fake_request(), db, agent)
    assert error.value.status_code == 404
    assert db.query(AuditLog).filter(AuditLog.action == "report.exported").count() == 0
    db.close()
