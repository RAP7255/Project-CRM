import os
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.api import auth as auth_api
from app.api.auth import (
    create_user_session,
    forgot_password,
    reset_password,
    validate_reset_token,
)
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password, hash_token, verify_password
from app.models import AuditLog, PasswordResetToken, Team, User
from app.models.user import UserRole
from app.schemas.auth import (
    PasswordResetConfirm,
    PasswordResetRequest,
    PasswordResetValidate,
)
from app.services.mailer import MailResult


def fake_request() -> Request:
    return Request({
        "type": "http",
        "method": "POST",
        "path": "/api/v1/auth/forgot-password",
        "headers": [],
        "client": ("203.0.113.12", 5000),
        "query_string": b"",
        "scheme": "http",
        "server": ("testserver", 80),
    })


def setup_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    team = Team(name="Enterprise")
    db.add(team)
    db.flush()
    user = User(
        email="agent@example.com",
        full_name="Agent Example",
        hashed_password=hash_password("oldpassword1"),
        role=UserRole.SALES_REPRESENTATIVE,
        team_id=team.id,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return db, user


class Mailbox:
    """Capture reset emails and return a configurable delivery result."""

    def __init__(self, delivered: bool = True):
        self.delivered = delivered
        self.sent: list[dict] = []

    def __call__(self, db, user, reset_url, expires_at) -> MailResult:
        self.sent.append({
            "user_id": user.id,
            "email": user.email,
            "reset_url": reset_url,
            "expires_at": expires_at,
        })
        return MailResult(self.delivered, "sent" if self.delivered else "smtp is not configured")

    @property
    def last_token(self) -> str:
        query = parse_qs(urlparse(self.sent[-1]["reset_url"]).query)
        return query["token"][0]


def issue_token(monkeypatch, db, user, delivered: bool = True) -> tuple[Mailbox, str]:
    mailbox = Mailbox(delivered=delivered)
    monkeypatch.setattr(auth_api, "send_password_reset_email", mailbox)
    response = forgot_password(
        PasswordResetRequest(email=user.email.upper()),
        db,
        fake_request(),
    )
    assert response.detail.startswith("If that email belongs to an active account")
    return mailbox, (mailbox.last_token if mailbox.sent else "")


def test_request_issues_a_hashed_single_use_token(monkeypatch):
    db, user = setup_database()
    mailbox, raw_token = issue_token(monkeypatch, db, user)

    assert mailbox.sent[0]["email"] == "agent@example.com"
    record = db.query(PasswordResetToken).one()
    assert record.user_id == user.id
    assert record.token_hash == hash_token(raw_token)
    assert record.token_hash != raw_token
    assert record.used_at is None
    assert record.expires_at > datetime.utcnow()
    assert record.requested_ip == "203.0.113.12"

    audit = db.query(AuditLog).filter(AuditLog.action == "auth.password_reset_requested").one()
    assert audit.actor_id == user.id
    assert audit.entity_id == user.id
    assert audit.details["delivery"] == "sent"
    assert raw_token not in str(audit.details)
    db.close()


def test_new_request_retires_older_links(monkeypatch):
    db, user = setup_database()
    _, first = issue_token(monkeypatch, db, user)
    _, second = issue_token(monkeypatch, db, user)

    records = db.query(PasswordResetToken).order_by(PasswordResetToken.id).all()
    assert len(records) == 2
    assert records[0].used_at is not None
    assert records[1].used_at is None
    assert records[1].token_hash == hash_token(second)
    assert first != second

    with pytest.raises(HTTPException) as error:
        validate_reset_token(PasswordResetValidate(token=first), db)
    assert error.value.status_code == 400
    db.close()


def test_unknown_email_gets_the_same_answer_and_no_token(monkeypatch):
    db, _ = setup_database()
    mailbox = Mailbox()
    monkeypatch.setattr(auth_api, "send_password_reset_email", mailbox)

    response = forgot_password(PasswordResetRequest(email="nobody@example.com"), db, fake_request())

    assert response.detail.startswith("If that email belongs to an active account")
    assert mailbox.sent == []
    assert db.query(PasswordResetToken).count() == 0
    audit = db.query(AuditLog).filter(AuditLog.action == "auth.password_reset_requested").one()
    assert audit.entity_id is None
    assert audit.details["delivery"] == "no_match"
    db.close()


def test_failed_delivery_does_not_leave_a_usable_token(monkeypatch):
    db, user = setup_database()
    mailbox, raw_token = issue_token(monkeypatch, db, user, delivered=False)

    assert mailbox.sent
    assert raw_token
    assert db.query(PasswordResetToken).count() == 0
    with pytest.raises(HTTPException):
        validate_reset_token(PasswordResetValidate(token=raw_token), db)
    audit = db.query(AuditLog).filter(AuditLog.action == "auth.password_reset_requested").one()
    assert audit.details["delivery"] == "failed"
    db.close()


def test_validate_returns_the_account_email(monkeypatch):
    db, user = setup_database()
    _, raw_token = issue_token(monkeypatch, db, user)

    response = validate_reset_token(PasswordResetValidate(token=raw_token), db)

    assert response.email == user.email
    assert response.expires_at > datetime.utcnow()
    db.close()


def test_reset_changes_password_consumes_token_and_revokes_sessions(monkeypatch):
    db, user = setup_database()
    _, raw_token = issue_token(monkeypatch, db, user)
    session, _ = create_user_session(db, user, fake_request())
    db.commit()

    reset_password(
        PasswordResetConfirm(token=raw_token, new_password="Newpassword123"),
        db,
        fake_request(),
    )

    db.refresh(user)
    assert verify_password("Newpassword123", user.hashed_password)
    assert not verify_password("oldpassword1", user.hashed_password)
    record = db.query(PasswordResetToken).one()
    assert record.used_at is not None
    db.refresh(session)
    assert session.revoked_at is not None

    audit = db.query(AuditLog).filter(AuditLog.action == "auth.password_reset_completed").one()
    assert audit.actor_id == user.id
    assert audit.details["revoked_sessions"] == 1

    with pytest.raises(HTTPException) as error:
        reset_password(
            PasswordResetConfirm(token=raw_token, new_password="Anotherpass123"),
            db,
            fake_request(),
        )
    assert error.value.status_code == 400
    db.close()


def test_reset_clears_lockout_state(monkeypatch):
    db, user = setup_database()
    _, raw_token = issue_token(monkeypatch, db, user)
    user.failed_login_attempts = 4
    user.locked_until = datetime.utcnow() + timedelta(minutes=10)
    db.commit()

    reset_password(
        PasswordResetConfirm(token=raw_token, new_password="Freshpassword123"),
        db,
        fake_request(),
    )

    db.refresh(user)
    assert user.failed_login_attempts == 0
    assert user.locked_until is None
    db.close()


def test_expired_token_is_rejected(monkeypatch):
    db, user = setup_database()
    _, raw_token = issue_token(monkeypatch, db, user)
    record = db.query(PasswordResetToken).one()
    record.expires_at = datetime.utcnow() - timedelta(minutes=1)
    db.commit()

    with pytest.raises(HTTPException) as error:
        validate_reset_token(PasswordResetValidate(token=raw_token), db)
    assert error.value.status_code == 400
    assert "invalid or has expired" in error.value.detail

    with pytest.raises(HTTPException):
        reset_password(
            PasswordResetConfirm(token=raw_token, new_password="Newpassword123"),
            db,
            fake_request(),
        )
    db.refresh(user)
    assert verify_password("oldpassword1", user.hashed_password)
    db.close()


def test_inactive_accounts_cannot_reset(monkeypatch):
    db, user = setup_database()
    _, raw_token = issue_token(monkeypatch, db, user)
    user.is_active = False
    db.commit()

    with pytest.raises(HTTPException) as error:
        validate_reset_token(PasswordResetValidate(token=raw_token), db)
    assert error.value.status_code == 400
    db.close()
