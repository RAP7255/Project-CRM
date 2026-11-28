import asyncio
import io
import os
import types

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from fastapi import HTTPException, UploadFile
from starlette.requests import Request

from app.api import activities as activities_api
from app.api.activities import create_activity, list_activities, upload_attachment
from app.api.leads import create_lead
from app.api.timeline import get_timeline
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models import Activity, Attachment, Lead, Team, User
from app.models.activity import ActivityType, ActivityVisibility
from app.models.user import UserRole
from app.schemas.activity import ActivityCreate
from app.schemas.lead import LeadCreate


def fake_request() -> Request:
    return Request({"type": "http", "method": "POST", "path": "/", "headers": [], "client": ("127.0.0.1", 5000), "query_string": b"", "scheme": "http", "server": ("testserver", 80)})


def setup_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    team = Team(name="Enterprise")
    db.add(team)
    db.flush()
    manager = User(email="manager@example.com", full_name="Manager", hashed_password=hash_password("managerpass1"), role=UserRole.SALES_MANAGER, team_id=team.id)
    agent = User(email="agent@example.com", full_name="Agent", hashed_password=hash_password("agentpass1"), role=UserRole.SALES_REPRESENTATIVE, team_id=team.id, manager_id=manager.id)
    db.add_all([manager, agent])
    db.commit()
    db.refresh(manager)
    db.refresh(agent)
    return db, manager, agent


def test_private_notes_are_author_only_and_timeline_is_unified():
    db, manager, agent = setup_database()
    lead = create_lead(LeadCreate(first_name="Ada", last_name="Lovelace", email="ada@example.com"), db, agent, fake_request())
    shared = create_activity(
        ActivityCreate(
            type=ActivityType.CALL,
            subject="Discovery call",
            description="Discussed rollout",
            lead_id=lead.id,
            outcome="positive",
            pain_points="Manual reporting",
            objections="Budget timing",
            budget_signal="approved",
            decision_maker="Ada Lovelace",
            next_action="Send proposal",
            visibility=ActivityVisibility.SHARED,
        ),
        db,
        agent,
        fake_request(),
    )
    private = create_activity(
        ActivityCreate(
            type=ActivityType.NOTE,
            subject="My private read",
            description="Champion is nervous about procurement",
            lead_id=lead.id,
            visibility=ActivityVisibility.PRIVATE,
        ),
        db,
        agent,
        fake_request(),
    )
    assert shared.outcome == "positive"

    agent_activities = list_activities(db, agent, lead_id=lead.id, limit=100)
    manager_activities = list_activities(db, manager, lead_id=lead.id, limit=100)
    assert {item.id for item in agent_activities} == {shared.id, private.id}
    assert {item.id for item in manager_activities} == {shared.id}

    manager_timeline = get_timeline("lead", lead.id, db, manager, limit=200)
    agent_timeline = get_timeline("lead", lead.id, db, agent, limit=200)
    assert all(event.title != "My private read" for event in manager_timeline.events)
    assert any(event.title == "My private read" for event in agent_timeline.events)
    assert any(event.kind == "record" for event in manager_timeline.events)
    assert db.query(Lead).count() == 1
    db.close()


def test_attachment_validation_and_storage(tmp_path, monkeypatch):
    db, manager, agent = setup_database()
    lead = create_lead(LeadCreate(first_name="Grace", last_name="Hopper", email="grace@example.com"), db, agent, fake_request())
    activity = create_activity(ActivityCreate(type=ActivityType.MEETING, subject="Proposal review", lead_id=lead.id), db, agent, fake_request())
    monkeypatch.setattr(activities_api, "get_settings", lambda: types.SimpleNamespace(attachment_dir=str(tmp_path), attachment_max_mb=1))

    upload = UploadFile(file=io.BytesIO(b"%PDF-1.4 proposal"), filename="proposal.pdf", headers={"content-type": "application/pdf"})
    attachment = asyncio.run(upload_attachment(activity.id, db, agent, fake_request(), upload))
    assert attachment.original_name == "proposal.pdf"
    assert (tmp_path / attachment.stored_name).exists()
    assert db.query(Attachment).count() == 1

    bad = UploadFile(file=io.BytesIO(b"malware"), filename="payload.exe", headers={"content-type": "application/octet-stream"})
    with pytest.raises(HTTPException) as rejected:
        asyncio.run(upload_attachment(activity.id, db, agent, fake_request(), bad))
    assert rejected.value.status_code == 415

    large = UploadFile(file=io.BytesIO(b"x" * (1024 * 1024 + 10)), filename="large.pdf", headers={"content-type": "application/pdf"})
    with pytest.raises(HTTPException) as too_large:
        asyncio.run(upload_attachment(activity.id, db, agent, fake_request(), large))
    assert too_large.value.status_code == 413
    db.close()
