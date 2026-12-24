import os
from dataclasses import replace

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.api import auth as auth_api
from app.api.admin import create_invite, resend_invite
from app.core import crypto
from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models import Notification, User, UserInvite, UserMailAccount
from app.models.user import UserRole
from app.schemas.admin import InviteAcceptRequest, InviteCreate
from app.schemas.mail import InviteValidateRequest
from app.services import email_outbox, mailer
from app.services.email_outbox import queue_notification_email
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


def https_settings(**overrides):
    settings = replace(
        get_settings(),
        email_provider="resend",
        resend_api_key="re_test_key",
        brevo_api_key="",
        email_from_email="crm@clarity.test",
        email_from_name="Administrator - Clarity",
        email_api_url="https://api.resend.test/emails",
        email_api_timeout_seconds=5,
        smtp_host="",
        smtp_from_email="",
    )
    return replace(settings, **overrides)


def use_resend(monkeypatch, **overrides):
    settings = https_settings(**overrides)
    monkeypatch.setattr(mailer, "get_settings", lambda: settings)
    return settings


def brevo_settings(**overrides):
    settings = replace(
        get_settings(),
        email_provider="brevo",
        brevo_api_key="xkeysib_test_key",
        resend_api_key="",
        email_from_email="owner@example.com",
        email_from_name="Administrator - Clarity",
        email_api_url="",
        email_api_timeout_seconds=5,
        smtp_host="",
        smtp_from_email="",
    )
    return replace(settings, **overrides)


def use_brevo(monkeypatch, **overrides):
    settings = brevo_settings(**overrides)
    monkeypatch.setattr(mailer, "get_settings", lambda: settings)
    return settings


def fake_post(monkeypatch, *, status: int = 200, body: bytes = b'{"id":"email_1"}') -> list[dict]:
    calls: list[dict] = []

    def post(url, payload, headers, timeout):
        calls.append({"url": url, "payload": payload, "headers": headers, "timeout": timeout})
        return status, body

    monkeypatch.setattr(mailer, "_post_json", post)
    return calls


def test_auto_provider_prefers_https_over_smtp():
    settings = replace(
        get_settings(),
        email_provider="auto",
        resend_api_key="re_test_key",
        brevo_api_key="",
        email_from_email="crm@clarity.test",
        smtp_host="smtp.workspace.test",
        smtp_from_email="crm@workspace.test",
    )
    assert settings.email_provider_name == "resend"


def test_auto_provider_prefers_brevo_over_resend():
    settings = replace(
        get_settings(),
        email_provider="auto",
        brevo_api_key="xkeysib_test_key",
        resend_api_key="re_test_key",
        email_from_email="owner@example.com",
    )
    assert settings.email_provider_name == "brevo"


def test_brevo_provider_sends_json_to_default_endpoint(monkeypatch):
    db, admin = setup_database()
    use_brevo(monkeypatch)
    calls = fake_post(monkeypatch, status=201, body=b'{"messageId":"<abc@brevo>"}')

    result = send_email(
        db,
        to="agent@example.com",
        subject="Invitation",
        text="Plain body",
        html_body="<p>HTML body</p>",
    )

    assert result.delivered is True
    assert result.detail == "Email sent through Brevo."
    call = calls[0]
    assert call["url"] == "https://api.brevo.com/v3/smtp/email"
    assert call["headers"]["api-key"] == "xkeysib_test_key"
    assert "Authorization" not in call["headers"]
    assert call["payload"] == {
        "sender": {"name": "Administrator - Clarity", "email": "owner@example.com"},
        "to": [{"email": "agent@example.com"}],
        "subject": "Invitation",
        "textContent": "Plain body",
        "htmlContent": "<p>HTML body</p>",
    }
    assert "xkeysib_test_key" not in result.detail
    db.close()


def test_brevo_ip_block_error_explains_the_cause(monkeypatch):
    db, admin = setup_database()
    use_brevo(monkeypatch)
    fake_post(
        monkeypatch,
        status=401,
        body=b'{"message":"We have detected you are using an unrecognised IP address 2409:40c2::1"}',
    )

    result = send_email(db, to="agent@example.com", subject="Invitation", text="Body")

    assert result.delivered is False
    assert "blocked this server's IP address" in result.detail
    assert "IP access restrictions" in result.detail
    assert "xkeysib_test_key" not in result.detail
    db.close()


def test_brevo_error_is_actionable_without_secrets(monkeypatch):
    db, admin = setup_database()
    use_brevo(monkeypatch)
    fake_post(monkeypatch, status=400, body=b'{"code":"invalid_parameter","message":"sender is not valid"}')

    result = send_email(db, to="agent@example.com", subject="Invitation", text="Body")

    assert result.delivered is False
    assert "Brevo rejected the message" in result.detail
    assert "sender is not valid" in result.detail
    assert "xkeysib_test_key" not in result.detail
    db.close()


def test_disabled_provider_is_not_configured():
    settings = replace(
        get_settings(),
        email_provider="none",
        resend_api_key="re_test_key",
        brevo_api_key="xkeysib_test_key",
        email_from_email="crm@clarity.test",
        smtp_host="smtp.workspace.test",
        smtp_from_email="crm@workspace.test",
    )
    assert settings.email_provider_name is None
    assert settings.workspace_email_preferred is False


def test_https_provider_sends_json(monkeypatch):
    db, admin = setup_database()
    use_resend(monkeypatch)
    calls = fake_post(monkeypatch)

    result = send_email(
        db,
        to="agent@example.com",
        subject="Invitation",
        text="Plain body",
        html_body="<p>HTML body</p>",
    )

    assert result.delivered is True
    assert result.detail == "Email sent through Resend."
    assert len(calls) == 1
    call = calls[0]
    assert call["url"] == "https://api.resend.test/emails"
    assert call["headers"]["Authorization"] == "Bearer re_test_key"
    assert call["payload"]["from"] == "Administrator - Clarity <crm@clarity.test>"
    assert call["payload"]["to"] == ["agent@example.com"]
    assert call["payload"]["subject"] == "Invitation"
    assert call["payload"]["text"] == "Plain body"
    assert call["payload"]["html"] == "<p>HTML body</p>"
    db.close()


def test_https_provider_error_is_actionable_without_secrets(monkeypatch):
    db, admin = setup_database()
    use_resend(monkeypatch)
    fake_post(monkeypatch, status=422, body=b'{"message":"The clarity.test domain is not verified"}')

    result = send_email(
        db,
        to="agent@example.com",
        subject="Invitation",
        text="Body",
    )

    assert result.delivered is False
    assert "Resend rejected the message" in result.detail
    assert "not verified" in result.detail
    assert "re_test_key" not in result.detail
    db.close()


def test_https_provider_falls_back_to_email_from_name(monkeypatch):
    db, admin = setup_database()
    use_resend(monkeypatch, email_from_email="", smtp_from_email="legacy@clarity.test")
    calls = fake_post(monkeypatch)

    result = send_email(db, to="agent@example.com", subject="Hello", text="Body")

    assert result.delivered is True
    assert calls[0]["payload"]["from"] == "Administrator - Clarity <legacy@clarity.test>"
    db.close()


def test_invite_uses_https_provider_without_smtp(monkeypatch):
    db, admin = setup_database()
    use_resend(monkeypatch)
    calls = fake_post(monkeypatch)

    created = create_invite(
        InviteCreate(email="agent@example.com", full_name="New Agent", role=UserRole.SALES_REPRESENTATIVE),
        db,
        admin,
        fake_request(),
    )

    assert created.email_sent is True
    assert created.email_detail == "Email sent through Resend."
    assert created.token in calls[0]["payload"]["text"]
    invite = db.query(UserInvite).one()
    assert invite.email_sent_at is not None
    assert invite.email_last_error is None
    db.close()


def test_resend_invite_rotates_link_and_keeps_fallback(monkeypatch):
    db, admin = setup_database()
    use_resend(monkeypatch)
    calls = fake_post(monkeypatch)
    created = create_invite(
        InviteCreate(email="agent@example.com", full_name="New Agent", role=UserRole.SALES_REPRESENTATIVE),
        db,
        admin,
        fake_request(),
    )
    old_token = created.token

    resent = resend_invite(created.id, db, admin, fake_request())

    assert resent.email_sent is True
    assert resent.token != old_token
    assert resent.invite_url.endswith(f"/accept-invite?token={resent.token}")
    assert resent.token in calls[-1]["payload"]["text"]
    with pytest.raises(HTTPException) as error:
        auth_api.validate_invite(InviteValidateRequest(token=old_token), db)
    assert error.value.status_code == 400
    db.close()


def test_accept_invite_notifies_the_inviter(monkeypatch):
    db, admin = setup_database()
    use_resend(monkeypatch)
    fake_post(monkeypatch)
    created = create_invite(
        InviteCreate(email="agent@example.com", full_name="New Agent", role=UserRole.SALES_REPRESENTATIVE),
        db,
        admin,
        fake_request(),
    )

    auth_api.accept_invite(
        InviteAcceptRequest(token=created.token, password="StrongPass123!"),
        db,
        fake_request(),
    )

    notification = (
        db.query(Notification)
        .filter(Notification.user_id == admin.id, Notification.event == "invite.accepted")
        .one()
    )
    assert "accepted your invitation" in notification.title
    assert notification.entity_type == "user"
    assert notification.link == "/admin"
    db.close()


def test_personal_mailbox_failure_falls_back_to_https_provider(monkeypatch):
    db, admin = setup_database()
    use_resend(monkeypatch)
    calls = fake_post(monkeypatch)
    db.add(
        UserMailAccount(
            user_id=admin.id,
            email_address="admin@personal.test",
            smtp_host="smtp.personal.test",
            smtp_port=587,
            smtp_username="admin@personal.test",
            smtp_password_encrypted=crypto.encrypt_secret("personal-pass"),
        )
    )
    db.commit()
    monkeypatch.setattr(mailer, "_send_smtp", lambda **kwargs: MailResult(False, "personal SMTP failed"))

    result = send_email(
        db,
        to="agent@example.com",
        subject="Hello",
        text="Body",
        sender=admin,
    )

    assert result.delivered is True
    assert "workspace mail service" in result.detail
    assert len(calls) == 1
    db.close()


def test_notification_outbox_prefers_workspace_provider(monkeypatch):
    db, admin = setup_database()
    settings = use_resend(monkeypatch)
    monkeypatch.setattr(email_outbox, "get_settings", lambda: settings)
    calls = []
    monkeypatch.setattr(
        email_outbox,
        "send_email",
        lambda db_arg, **kwargs: calls.append(kwargs) or MailResult(True, "sent"),
    )
    db.add(
        UserMailAccount(
            user_id=admin.id,
            email_address="admin@personal.test",
            smtp_host="smtp.personal.test",
            smtp_port=587,
            smtp_password_encrypted=crypto.encrypt_secret("personal-pass"),
        )
    )
    queue_notification_email(
        db,
        admin,
        event="lead.assigned",
        title="Lead assigned",
        body="Body",
        link="/leads/1",
    )
    db.commit()

    email_outbox.process_email_outbox(db)

    assert calls[0]["sender"] is None
    db.close()
