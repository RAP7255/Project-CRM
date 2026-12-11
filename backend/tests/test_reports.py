import os
from datetime import datetime, timedelta

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from fastapi import HTTPException
import pytest
from starlette.requests import Request

from app.api.reports import download_report_csv, generate_report, list_reports, read_report
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models import Activity, Lead, Opportunity, Team, User
from app.models.activity import ActivityType
from app.models.opportunity import OpportunityStage
from app.models.user import UserRole


def fake_request() -> Request:
    return Request({"type": "http", "method": "GET", "path": "/api/v1/reports/1/csv", "headers": [], "client": ("127.0.0.1", 5000), "query_string": b"", "scheme": "http", "server": ("testserver", 80)})


def setup_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    team = Team(name="Enterprise")
    db.add(team)
    db.flush()
    admin = User(email="sales@example.com", full_name="Sales Admin", hashed_password=hash_password("salespass1"), role=UserRole.SALES_ADMIN, team_id=team.id)
    manager = User(email="manager@example.com", full_name="Manager", hashed_password=hash_password("managerpass1"), role=UserRole.SALES_MANAGER, team_id=team.id)
    db.add_all([admin, manager])
    db.commit()
    db.refresh(manager)
    agent = User(email="agent@example.com", full_name="Agent", hashed_password=hash_password("agentpass1"), role=UserRole.SALES_REPRESENTATIVE, team_id=team.id, manager_id=manager.id)
    outsider = User(email="outsider@example.com", full_name="Outsider", hashed_password=hash_password("outsider1"), role=UserRole.SALES_REPRESENTATIVE)
    db.add_all([agent, outsider])
    db.commit()
    for user in (admin, manager, agent, outsider):
        db.refresh(user)
    return db, admin, manager, agent, outsider


def test_weekly_report_metrics_lost_reasons_and_private_notes():
    db, admin, manager, agent, outsider = setup_database()
    now = datetime.utcnow()
    db.add_all([
        Lead(first_name="Ada", last_name="Lovelace", email="ada@example.com", source="Referral", status="qualified", owner_id=agent.id),
        Lead(first_name="Grace", last_name="Hopper", email="grace@example.com", source="Website", owner_id=agent.id),
        Opportunity(name="Won rollout", amount=300000, stage=OpportunityStage.WON, source="Referral", owner_id=agent.id, created_at=now - timedelta(days=40), updated_at=now - timedelta(days=2), solution_type="software_licensing", gross_margin_percent=18, renewal_date=now + timedelta(days=40)),
        Opportunity(name="Lost pilot", amount=120000, stage=OpportunityStage.LOST, lost_reason="Budget", source="Website", owner_id=agent.id, updated_at=now - timedelta(days=1)),
        Opportunity(name="Cloud migration", amount=250000, stage=OpportunityStage.PROPOSAL, source="Referral", owner_id=agent.id, solution_type="cloud", gross_margin_percent=9, renewal_date=now + timedelta(days=15)),
        Activity(type=ActivityType.MEETING, subject="Discovery", owner_id=agent.id, is_completed=True, completed_at=now - timedelta(days=1), visibility="shared"),
        Activity(type=ActivityType.NOTE, subject="Private coaching note", owner_id=agent.id, is_completed=True, completed_at=now - timedelta(days=1), visibility="private"),
    ])
    db.commit()

    report = generate_report(db, manager, period="weekly")
    metrics = report.payload["metrics"]
    assert metrics["won_deals"] == 1
    assert metrics["lost_deals"] == 1
    assert metrics["won_revenue"] == 300000
    assert metrics["win_rate"] == 50.0
    assert metrics["avg_cycle_days"] == 38.0
    assert report.payload["lost_reasons"][0]["reason"] == "Budget"
    assert report.payload["lost_reasons"][0]["deals"] == 1
    assert any(source["source"] == "Referral" and source["won_revenue"] == 300000 for source in report.payload["sources"])

    agent_row = next(row for row in report.payload["agents"] if row["name"] == "Agent")
    # Private notes are never counted for a manager's report.
    assert agent_row["activities_completed"] == 1
    assert agent_row["won_revenue"] == 300000
    assert report.payload["recommendations"]
    assert report.payload["funnel"]

    # IT solution metrics are now part of the report and drive recommendations.
    assert metrics["solution_open_deals"] == 1
    assert metrics["renewals_due_90d"] == 2
    assert metrics["low_margin_deals"] == 1
    assert {row["solution"] for row in report.payload["solutions"]} == {"Software licensing", "Cloud services"}
    assert any(item["kind"] == "renewal" for item in report.payload["renewals"])
    assert any("renewal" in recommendation.lower() for recommendation in report.payload["recommendations"])
    assert any("gross margin" in recommendation.lower() for recommendation in report.payload["recommendations"])

    csv_response = download_report_csv(report.id, fake_request(), db, manager)
    body = csv_response.body.decode()
    assert "Metrics,won_revenue,300000" in body
    assert "Lost reasons,Budget" in body
    assert "Solutions,Cloud services" in body
    assert "Renewals,renewal" in body

    # Archived reports are scoped to the creator's visible team.
    assert [item.id for item in list_reports(db, manager, period=None, limit=30, offset=0)] == [report.id]
    assert list_reports(db, outsider, period=None, limit=30, offset=0) == []
    assert [item.id for item in list_reports(db, admin, period=None, limit=30, offset=0)] == [report.id]
    with pytest.raises(HTTPException) as denied:
        read_report(report.id, db, outsider)
    assert denied.value.status_code == 404
    db.close()


def test_monthly_and_quarterly_reports_include_targets():
    db, admin, manager, agent, outsider = setup_database()
    monthly = generate_report(db, admin, period="monthly")
    quarterly = generate_report(db, admin, period="quarterly")
    assert monthly.payload["metrics"]["revenue_target"] == 1000000
    assert quarterly.payload["metrics"]["revenue_target"] == 3000000
    assert datetime.fromisoformat(monthly.payload["period_start"]).day == 1
    assert datetime.fromisoformat(quarterly.payload["period_start"]).month in (1, 4, 7, 10)
    db.close()
