import os
import smtplib
from dataclasses import replace
from email.utils import formataddr

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from starlette.requests import Request

from app.api import auth as auth_api
from app.api.admin import create_invite
from app.api.auth import (
    delete_mail_account,
    get_mail_account,
    test_mail_account as verify_mail_account,
    upsert_mail_account,
)
from app.core import crypto
from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models import AuditLog, User, UserInvite, UserMailAccount
from app.models.user import UserRole
from app.schemas.admin import InviteAcceptRequest, InviteCreate
from app.schemas.mail import MailAccountUpsert
from app.services import mailer
from app.services.mailer import MailResult, send_email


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


class FakeSMTP:
    instances: list["FakeSMTP"] = []

    def __init__(self, host: str, port: int, timeout: int | None = None):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.started_tls = False
        self.credentials: tuple[str, str] | None = None
        self.sent = []
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def ehlo(self):
        return None

    def starttls(self, context=None):
        self.started_tls = True

    def login(self, username: str, password: str):
        self.credentials = (username, password)

    def send_message(self, message):
        self.sent.append(message)


class FailingSMTP(FakeSMTP):
    def send_message(self, message):
        raise smtplib.SMTPException("simulated relay failure")


def use_relay(monkeypatch, **overrides):
    # Pin the provider so a developer's backend/.env (e.g. a Brevo key)
    # cannot leak real HTTPS sends into SMTP relay tests.
    settings = replace(
        get_settings(),
        email_provider="smtp",
        brevo_api_key="",
        resend_api_key="",
        email_from_email="",
        email_from_name="",
        smtp_host="smtp.workspace.test",
        smtp_port=587,
        smtp_username="relay-user",
        smtp_password="relay-pass",
        smtp_from_email="crm@workspace.test",
        smtp_from_name="Administrator - Clarity",
        smtp_use_tls=True,
        smtp_use_ssl=False,
        smtp_timeout_seconds=5,
    )
    settings = replace(settings, **overrides)
    monkeypatch.setattr(mailer, "get_settings", lambda: settings)
    return settings


def clean_fake(monkeypatch):
    FakeSMTP.instances.clear()
    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", FakeSMTP)


def test_secret_encryption_roundtrip():
    cipher = crypto.encrypt_secret("app-password-1")
    assert cipher != "app-password-1"
    assert crypto.decrypt_secret(cipher) == "app-password-1"
    assert crypto.decrypt_secret("not-a-valid-token") == ""
    assert crypto.decrypt_secret(None) == ""


def test_mail_account_crud_hides_and_encrypts_password():
    db, admin = setup_database()
    created = upsert_mail_account(
        MailAccountUpsert(
            email_address="it@example.com",
            display_name="IT Admin",
            smtp_host="smtp.example.com",
            smtp_port=587,
            smtp_username="it@example.com",
            smtp_password="app-password-1",
            use_tls=True,
        ),
        db,
        admin,
        fake_request(),
    )
    assert created.has_password is True
    assert "app-password-1" not in created.model_dump_json()

    stored = db.query(UserMailAccount).one()
    assert stored.smtp_password_encrypted != "app-password-1"
    assert crypto.decrypt_secret(stored.smtp_password_encrypted) == "app-password-1"

    fetched = get_mail_account(db, admin)
    assert fetched is not None
    assert fetched.email_address == "it@example.com"
    assert fetched.is_verified is False

    updated = upsert_mail_account(
        MailAccountUpsert(
            email_address="it@example.com",
            smtp_host="smtp.example.com",
            smtp_port=465,
            smtp_password=None,
            use_tls=False,
            use_ssl=True,
        ),
        db,
        admin,
        fake_request(),
    )
    assert updated.has_password is True
    db.refresh(stored)
    assert crypto.decrypt_secret(stored.smtp_password_encrypted) == "app-password-1"
    assert stored.use_ssl is True

    delete_mail_account(db, admin, fake_request())
    assert db.query(UserMailAccount).count() == 0
    assert get_mail_account(db, admin) is None
    assert db.query(AuditLog).filter(AuditLog.action == "mail_account.deleted").count() == 1
    db.close()


def test_test_mail_account_marks_verified(monkeypatch):
    db, admin = setup_database()
    upsert_mail_account(
        MailAccountUpsert(
            email_address="it@example.com",
            smtp_host="smtp.example.com",
            smtp_port=587,
            smtp_username="it@example.com",
            smtp_password="app-password-1",
        ),
        db,
        admin,
        fake_request(),
    )
    calls = []

    def fake_send_email(db_arg, **kwargs):
        calls.append(kwargs)
        return MailResult(True, "Email sent through your mail account.")

    monkeypatch.setattr(auth_api, "send_email", fake_send_email)
    result = verify_mail_account(db, admin, fake_request())
    assert result.delivered is True
    assert calls[0]["to"] == "it@example.com"
    account = db.query(UserMailAccount).one()
    assert account.is_verified is True
    assert account.last_verified_at is not None
    db.close()


def test_workspace_relay_sends_starttls_message(monkeypatch):
    db, admin = setup_database()
    use_relay(monkeypatch)
    clean_fake(monkeypatch)

    result = send_email(
        db,
        to="agent@example.com",
        subject="Invitation",
        text="Plain body",
        html_body="<p>HTML body</p>",
        sender=admin,
    )

    assert result.delivered is True
    assert "workspace mail server" in result.detail
    smtp = FakeSMTP.instances[-1]
    assert smtp.host == "smtp.workspace.test"
    assert smtp.port == 587
    assert smtp.started_tls is True
    assert smtp.credentials == ("relay-user", "relay-pass")
    message = smtp.sent[-1]
    assert message["To"] == "agent@example.com"
    assert message["From"] == formataddr(("Administrator - Clarity", "crm@workspace.test"))
    assert message["Subject"] == "Invitation"
    assert message.is_multipart()
    db.close()


def test_user_mail_account_takes_precedence(monkeypatch):
    db, admin = setup_database()
    use_relay(monkeypatch)
    clean_fake(monkeypatch)
    db.add(
        UserMailAccount(
            user_id=admin.id,
            email_address="admin@personal.test",
            display_name="Admin Sender",
            smtp_host="smtp.personal.test",
            smtp_port=465,
            smtp_username="admin@personal.test",
            smtp_password_encrypted=crypto.encrypt_secret("personal-pass"),
            use_tls=False,
            use_ssl=True,
        )
    )
    db.commit()

    result = send_email(
        db,
        to="agent@example.com",
        subject="Hello",
        text="Body",
        sender=admin,
    )

    assert result.delivered is True
    assert result.detail == "Email sent through your mail account."
    smtp = FakeSMTP.instances[-1]
    assert smtp.host == "smtp.personal.test"
    assert smtp.port == 465
    assert smtp.credentials == ("admin@personal.test", "personal-pass")
    assert smtp.sent[-1]["From"] == formataddr(("Admin Sender", "admin@personal.test"))
    db.close()


def test_unconfigured_mail_returns_helpful_failure(monkeypatch):
    db, admin = setup_database()
    use_relay(monkeypatch, smtp_host="", smtp_from_email="")

    result = send_email(
        db,
        to="agent@example.com",
        subject="Hello",
        text="Body",
        sender=admin,
    )

    assert result.delivered is False
    assert "not configured" in result.detail
    db.close()


def test_relay_failure_is_reported_without_leaking_details(monkeypatch):
    db, admin = setup_database()
    use_relay(monkeypatch)
    FakeSMTP.instances.clear()
    monkeypatch.setattr(mailer.smtplib, "SMTP", FailingSMTP)

    result = send_email(
        db,
        to="agent@example.com",
        subject="Hello",
        text="Body",
        sender=admin,
    )

    assert result.delivered is False
    assert "workspace mail server" in result.detail
    assert "simulated relay failure" not in result.detail
    db.close()


def test_malformed_sender_header_does_not_raise(monkeypatch):
    db, admin = setup_database()
    use_relay(monkeypatch, smtp_from_name="Bad\nName")
    clean_fake(monkeypatch)

    result = send_email(
        db,
        to="agent@example.com",
        subject="Hello",
        text="Body",
        sender=admin,
    )

    assert result.delivered is False
    assert "workspace mail server" in result.detail
    db.close()


def test_invite_creation_emails_link_and_keeps_fallback(monkeypatch):
    db, admin = setup_database()
    use_relay(monkeypatch)
    clean_fake(monkeypatch)

    created = create_invite(
        InviteCreate(email="agent@example.com", full_name="New Agent", role=UserRole.SALES_REPRESENTATIVE),
        db,
        admin,
        fake_request(),
    )

    assert created.email_sent is True
    assert created.token
    assert created.invite_url.endswith(f"/accept-invite?token={created.token}")
    invite = db.query(UserInvite).one()
    assert invite.email_sent_at is not None
    assert invite.email_last_error is None
    message = FakeSMTP.instances[-1].sent[-1]
    assert message["To"] == "agent@example.com"
    assert created.token in message.get_body(preferencelist=("plain",)).get_content()

    # A second invite still succeeds when email is not configured, and the
    # one-time link remains available for the admin to share manually.
    use_relay(monkeypatch, smtp_host="", smtp_from_email="")
    unconfigured = create_invite(
        InviteCreate(email="second@example.com", full_name="Second Agent", role=UserRole.SALES_REPRESENTATIVE),
        db,
        admin,
        fake_request(),
    )
    assert unconfigured.email_sent is False
    assert "not configured" in (unconfigured.email_detail or "")
    fallback_invite = db.query(UserInvite).filter(UserInvite.email == "second@example.com").one()
    assert fallback_invite.email_last_error
    assert unconfigured.token and unconfigured.invite_url

    auth_api.accept_invite(
        InviteAcceptRequest(token=unconfigured.token, password="agentpass1"),
        db,
        fake_request(),
    )
    assert db.query(User).filter(User.email == "second@example.com").count() == 1
    db.close()
