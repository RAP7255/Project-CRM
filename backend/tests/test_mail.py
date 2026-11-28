import os

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from fastapi import HTTPException
import pytest
from pydantic import ValidationError

from app.api import mail as mail_api
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models import AuditLog, Lead, Team, User
from app.models.user import UserRole
from app.schemas.mail import EmailSendRequest


class FakeProvider:
    def send(self, recipients, subject, body, cc=None):
        return "smtp:fake:1"


def setup_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    team = Team(name="Sales")
    db.add(team)
    db.flush()
    manager = User(email="manager@example.com", full_name="Manager", hashed_password=hash_password("managerpass1"), role=UserRole.ADMIN, team_id=team.id, employee_id="MGR-2026-00001")
    agent = User(email="agent@example.com", full_name="Agent", hashed_password=hash_password("agentpass1"), role=UserRole.SALES_REPRESENTATIVE, team_id=team.id, manager_id=manager.id, employee_id="AGT-2026-00001")
    outsider = User(email="outsider@example.com", full_name="Outsider", hashed_password=hash_password("outsider1"), role=UserRole.SALES_REPRESENTATIVE, employee_id="AGT-2026-00002")
    db.add_all([manager, agent, outsider])
    db.commit()
    for user in (manager, agent, outsider):
        db.refresh(user)
    lead = Lead(first_name="Ada", last_name="Lovelace", email="ada@example.com", owner_id=agent.id)
    db.add(lead)
    db.commit()
    db.refresh(lead)
    return db, manager, agent, outsider, lead


def test_send_email_records_delivery_and_scoped_history(monkeypatch):
    db, manager, agent, outsider, lead = setup_database()
    monkeypatch.setattr(mail_api, "get_provider", FakeProvider)

    sent = mail_api.send_email(
        EmailSendRequest(
            recipient_email="ada@example.com",
            subject="Proposal",
            body="Hello Ada, please find the proposal attached.",
            lead_id=lead.id,
        ),
        db,
        agent,
    )
    assert sent.status == "sent"
    assert sent.provider_message_id == "smtp:fake:1"
    assert sent.sent_at is not None

    assert [item.id for item in mail_api.list_messages(db, manager, limit=50, offset=0).items] == [sent.id]
    assert [item.id for item in mail_api.list_messages(db, agent, limit=50, offset=0).items] == [sent.id]
    assert mail_api.list_messages(db, outsider, limit=50, offset=0).items == []
    with pytest.raises(HTTPException) as hidden:
        mail_api.read_message(sent.id, db, outsider)
    assert hidden.value.status_code == 404

    audit = db.query(AuditLog).filter(AuditLog.action == "mail.sent").first()
    assert audit.details["recipient_email"] == "ada@example.com"
    assert "Hello Ada" not in str(audit.details)
    db.close()


def test_failed_delivery_is_recorded_without_raising(monkeypatch):
    db, manager, agent, outsider, lead = setup_database()

    class FailingProvider:
        def send(self, recipients, subject, body, cc=None):
            raise RuntimeError("SMTP unavailable")

    monkeypatch.setattr(mail_api, "get_provider", FailingProvider)
    sent = mail_api.send_email(
        EmailSendRequest(recipient_email="ada@example.com", subject="Proposal", body="Hello"),
        db,
        agent,
    )
    assert sent.status == "failed"
    assert "SMTP unavailable" in sent.error
    db.close()


def test_invalid_recipient_is_rejected():
    with pytest.raises(ValidationError):
        EmailSendRequest(recipient_email="not-an-email", subject="Proposal", body="Hello")


def test_whatsapp_status_is_disabled():
    assert mail_api.whatsapp_status()["enabled"] is False
