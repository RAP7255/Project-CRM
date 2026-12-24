import os
from dataclasses import replace
from datetime import datetime, timedelta

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from starlette.requests import Request

from app.api import admin as admin_api
from app.api import auth as auth_api
from app.core.config import DEFAULT_FROM_NAME, get_settings
from app.core.database import Base, SessionLocal, engine
from app.core.dependencies import require_roles
from app.core.security import hash_password
from app.models import AuditLog, EmailTemplate, User, UserMailAccount
from app.models.user import UserRole
from app.schemas.admin import (
    AdminUserCreate,
    EmailTemplatePreviewRequest,
    EmailTemplateTestRequest,
    EmailTemplateUpdate,
    InviteCreate,
)
from app.services import mailer
from app.services.email_outbox import queue_notification_email
from app.services.email_templates import (
    BRAND_NAME,
    SUPPORT_FOOTER,
    TemplateNotFoundError,
    TemplateValidationError,
    get_definition,
    get_template_view,
    list_template_views,
    preview_template,
    render_email_template,
    reset_template,
    sample_variables,
    save_template,
    template_keys,
    validate_template_content,
)
from app.services.mailer import (
    MailResult,
    send_email,
    send_password_reset_email,
    send_welcome_email,
)


def fake_request() -> Request:
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/admin/email-templates",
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
    agent = User(
        email="agent@example.com",
        full_name="Sales Agent",
        hashed_password=hash_password("agentpass1"),
        role=UserRole.SALES_REPRESENTATIVE,
    )
    db.add_all([admin, agent])
    db.commit()
    db.refresh(admin)
    db.refresh(agent)
    return db, admin, agent


def test_default_templates_are_branded_complete_and_ready():
    db, _, _ = setup_database()
    settings = get_settings()
    logo_url = settings.workspace_logo_url

    assert list(template_keys()) == [
        "invite",
        "welcome",
        "password_reset",
        "notification",
        "mail_test",
    ]
    views = list_template_views(db)
    assert [view["key"] for view in views] == list(template_keys())

    for view in views:
        assert view["is_customized"] is False
        assert view["name"]
        assert view["description"]
        assert view["updated_at"] is None
        assert view["updated_by_name"] is None
        names = {variable["name"] for variable in view["variables"]}
        assert {"company_name", "logo_url"} <= names
        assert all(variable["description"] for variable in view["variables"])

        preview = preview_template(db, view["key"])
        assert preview.html_body
        assert preview.text_body
        assert "{{" not in preview.html_body and "}}" not in preview.html_body
        assert "{{" not in preview.subject and "}}" not in preview.subject
        assert BRAND_NAME in preview.html_body
        assert SUPPORT_FOOTER in preview.html_body
        assert logo_url in preview.html_body
        assert f'src="{logo_url}"' in preview.html_body
        assert "#047857" in preview.html_body
        assert "#059669" in preview.html_body
        assert "Clarity CRM" in preview.html_body
        assert "<title>" not in preview.text_body
        assert "<img" not in preview.text_body
        assert "Clarity" in preview.text_body
        assert "support:- pilankarrajvardhan@gmail.com , 9146405670" in preview.text_body
        assert "copyright reserved Rajvardhan Pilankar" in preview.text_body

    invite = preview_template(db, "invite")
    assert "Rajvardhan Pilankar" in invite.subject
    assert "sample-invite-token" in invite.html_body
    assert "sample-invite-token" in invite.text_body
    assert "Aarav Mehta" in invite.html_body

    welcome = preview_template(db, "welcome")
    assert "Welcome to Clarity, Aarav Mehta" == welcome.subject
    assert "aarav.mehta@clarity.com" in welcome.html_body
    assert "aarav.mehta@clarity.com" in welcome.text_body

    reset = preview_template(db, "password_reset")
    assert reset.subject == "Reset your Clarity password"
    assert "sample-reset-token" in reset.html_body
    assert "sample-reset-token" in reset.text_body

    notification = preview_template(db, "notification")
    assert notification.subject == "New lead assigned to you"
    assert "A new enterprise lead" in notification.html_body
    assert "New lead assigned to you" in notification.text_body

    mail_test = preview_template(db, "mail_test")
    assert mail_test.subject == "Clarity mail account test"
    assert "Delivery verified" in mail_test.html_body
    assert "Delivery verified" in mail_test.text_body
    assert f"{settings.frontend_url.rstrip('/')}/login" in mail_test.html_body

    samples = sample_variables("invite")
    assert samples["logo_url"] == logo_url
    assert samples["company_name"] == "Clarity"


def test_workspace_from_name_and_logo_url_defaults():
    settings = replace(
        get_settings(),
        email_from_name="",
        smtp_from_name="",
        frontend_url="https://clarity.example/",
        email_logo_url="",
    )
    assert DEFAULT_FROM_NAME == "Administrator - Clarity"
    assert settings.workspace_from_name == "Administrator - Clarity"
    assert settings.workspace_logo_url == "https://clarity.example/clarity-logo.png"

    legacy = replace(
        settings,
        email_from_name="Clarity CRM",
        smtp_from_name="Clarity CRM",
    )
    assert legacy.workspace_from_name == "Administrator - Clarity"

    legacy_override = replace(
        settings,
        email_from_name="Clarity CRM",
        smtp_from_name="Explicit SMTP Sender",
    )
    assert legacy_override.workspace_from_name == "Explicit SMTP Sender"

    custom = replace(
        settings,
        email_from_name="Custom Sender",
        smtp_from_name="Legacy Sender",
        email_logo_url="https://cdn.example/logo.png",
    )
    assert custom.workspace_from_name == "Custom Sender"
    assert custom.workspace_logo_url == "https://cdn.example/logo.png"


def test_workspace_email_uses_default_from_display_name(monkeypatch):
    db, _, _ = setup_database()
    settings = replace(
        get_settings(),
        email_provider="brevo",
        brevo_api_key="test-key",
        resend_api_key="",
        email_from_email="crm@clarity.test",
        email_from_name="",
        smtp_from_name="",
        smtp_host="",
        email_api_url="https://brevo.example/send",
        email_api_timeout_seconds=5,
    )
    monkeypatch.setattr(mailer, "get_settings", lambda: settings)
    captured: list[dict] = []

    def fake_post(url, payload, headers, timeout):
        captured.append(payload)
        return 201, b'{"messageId":"one"}'

    monkeypatch.setattr(mailer, "_post_json", fake_post)
    result = send_email(
        db,
        to="agent@example.com",
        subject="Hello",
        text="Plain body",
        html_body="<p>HTML body</p>",
    )

    assert result.delivered is True
    assert captured[0]["sender"] == {
        "name": "Administrator - Clarity",
        "email": "crm@clarity.test",
    }
    db.close()


def test_template_validation_accepts_safe_html_and_cleans_input():
    subject, html_body = validate_template_content(
        "invite",
        "  Hello   {{invitee_name}}  ",
        "<table><tr><td><img src=\"{{logo_url}}\" alt=\"Clarity\">"
        "<p style=\"color:#047857\">Hi {{invitee_name}}</p>"
        "<a href=\"{{invite_url}}\">Join</a></td></tr></table>",
    )

    assert subject == "Hello {{invitee_name}}"
    assert "<img" in html_body
    assert "{{invite_url}}" in html_body


@pytest.mark.parametrize(
    "html_body",
    [
        "<p>Hello</p><script>alert(1)</script>",
        '<img src="{{logo_url}}" onerror="alert(1)">',
        '<a href="javascript:alert(1)">Click</a>',
        '<a href="java\tscript:alert(1)">Click</a>',
        '<img src="data:image/png;base64,AAAA">',
        '<iframe src="https://example.com"></iframe>',
        "<p>Hello</p><style>body{color:red}</style>",
        "<svg><circle></circle></svg>",
        '<form action="https://example.com"><input></form>',
        '<object data="https://example.com"></object>',
        '<embed src="https://example.com">',
        '<link rel="stylesheet" href="https://example.com/a.css">',
        '<meta http-equiv="refresh" content="0;url=https://example.com">',
        '<div style="width: expression(alert(1))">x</div>',
        '<div srcdoc="<p>x</p>">x</div>',
    ],
)
def test_template_validation_rejects_unsafe_html(html_body):
    with pytest.raises(TemplateValidationError):
        validate_template_content("invite", "Hello {{invitee_name}}", html_body)


@pytest.mark.parametrize(
    ("subject", "html_body"),
    [
        ("Hello {{password}}", "<p>Hello {{invitee_name}}</p>"),
        ("Hello {{invitee_name}}", "<p>Hello {{user_name}}</p>"),
        ("Hello {{invitee_name}", "<p>Hello</p>"),
        ("Hello }}", "<p>Hello</p>"),
        ("   ", "<p>Hello</p>"),
        ("Hello {{invitee_name}}", "   "),
        ("x" * 256, "<p>Hello</p>"),
    ],
)
def test_template_validation_rejects_bad_placeholders_and_limits(subject, html_body):
    with pytest.raises(TemplateValidationError):
        validate_template_content("invite", subject, html_body)


def test_unknown_template_key_is_rejected():
    with pytest.raises(TemplateNotFoundError):
        get_definition("missing")
    with pytest.raises(TemplateNotFoundError):
        sample_variables("missing")


def test_save_render_preview_and_reset_are_scoped_per_template():
    db, admin, _ = setup_database()
    custom_subject = "Join {{company_name}}, {{invitee_name}}"
    custom_html = (
        "<div><img src=\"{{logo_url}}\" alt=\"Clarity\">"
        "<h1>Hello {{invitee_name}}</h1>"
        "<p>From {{inviter_name}} as {{role}}</p>"
        "<a href=\"{{invite_url}}\">Accept</a></div>"
    )
    updated = save_template(db, "invite", custom_subject, custom_html, admin)
    db.commit()

    assert updated["is_customized"] is True
    assert updated["subject"] == custom_subject
    assert updated["updated_by_name"] == "IT Admin"
    assert updated["updated_at"] is not None
    row = db.query(EmailTemplate).one()
    assert row.key == "invite"
    assert row.updated_by_id == admin.id
    assert get_template_view(db, "welcome")["is_customized"] is False

    rendered = render_email_template(
        db,
        "invite",
        {
            "invitee_name": "<Aarav & Co>",
            "inviter_name": "Rajvardhan",
            "role": "Sales Agent",
            "invite_url": "https://clarity.test/accept?token=abc&next=1",
            "expires_at": "1 Jan 2027",
        },
    )
    assert rendered.subject == "Join Clarity, <Aarav & Co>"
    assert "Hello &lt;Aarav &amp; Co&gt;" in rendered.html_body
    assert "From Rajvardhan as Sales Agent" in rendered.html_body
    assert "https://clarity.test/accept?token=abc&amp;next=1" in rendered.html_body
    assert "https://clarity.test/accept?token=abc&next=1" in rendered.text_body
    assert "Accept" in rendered.text_body

    preview = preview_template(
        db,
        "invite",
        "Draft {{invitee_name}}",
        "<p>Draft for {{invitee_name}}</p>",
    )
    assert preview.subject == "Draft Aarav Mehta"
    assert "Draft for Aarav Mehta" in preview.html_body
    assert get_template_view(db, "invite")["subject"] == custom_subject

    second = save_template(
        db,
        "invite",
        "Updated {{invitee_name}}",
        "<p>Updated {{invitee_name}}</p>",
        admin,
    )
    db.commit()
    assert second["is_customized"] is True
    assert db.query(EmailTemplate).count() == 1

    restored, existed = reset_template(db, "invite")
    db.commit()
    assert existed is True
    assert restored["is_customized"] is False
    assert db.query(EmailTemplate).count() == 0
    assert get_template_view(db, "invite")["subject"] == get_definition("invite").subject
    db.close()


def test_admin_template_endpoints_crud_preview_test_and_audit(monkeypatch):
    db, admin, _ = setup_database()

    views = admin_api.list_email_templates(db, admin)
    assert len(views) == 5
    assert admin_api.get_email_template("welcome", db, admin)["key"] == "welcome"

    with pytest.raises(HTTPException) as missing:
        admin_api.get_email_template("missing", db, admin)
    assert missing.value.status_code == 404

    saved = admin_api.update_email_template(
        "welcome",
        EmailTemplateUpdate(
            subject="Hello {{user_name}} from {{company_name}}",
            html_body="<p>Welcome {{user_name}} ({{role}})</p>",
        ),
        db,
        admin,
        fake_request(),
    )
    assert saved["is_customized"] is True
    assert saved["subject"] == "Hello {{user_name}} from {{company_name}}"
    update_audit = (
        db.query(AuditLog)
        .filter(AuditLog.action == "email_template.updated")
        .one()
    )
    assert update_audit.actor_id == admin.id
    assert update_audit.entity_type == "email_template"
    assert update_audit.details["key"] == "welcome"
    assert "Welcome {{user_name}}" not in str(update_audit.details)

    with pytest.raises(HTTPException) as unsafe:
        admin_api.update_email_template(
            "welcome",
            EmailTemplateUpdate(
                subject="Hello {{user_name}}",
                html_body="<p>Hi</p><script>alert(1)</script>",
            ),
            db,
            admin,
            fake_request(),
        )
    assert unsafe.value.status_code == 422
    assert get_template_view(db, "welcome")["html_body"] == saved["html_body"]

    preview = admin_api.preview_email_template(
        "welcome",
        EmailTemplatePreviewRequest(
            subject="Preview {{user_name}}",
            html_body="<p>Preview for {{user_name}}</p>",
        ),
        db,
        admin,
    )
    assert preview.subject == "Preview Aarav Mehta"
    assert "Preview for Aarav Mehta" in preview.html_body
    assert "Preview for Aarav Mehta" in preview.text_body

    with pytest.raises(HTTPException) as unsafe_preview:
        admin_api.preview_email_template(
            "welcome",
            EmailTemplatePreviewRequest(html_body="<style>p{}</style>"),
            db,
            admin,
        )
    assert unsafe_preview.value.status_code == 422

    with pytest.raises(HTTPException) as unsafe_test:
        admin_api.send_test_email_template(
            "welcome",
            EmailTemplateTestRequest(html_body='<a href="javascript:alert(1)">x</a>'),
            db,
            admin,
            fake_request(),
        )
    assert unsafe_test.value.status_code == 422

    sent: list[dict] = []

    def fake_send(db_arg, **kwargs):
        sent.append(kwargs)
        return MailResult(True, "Email sent through Brevo.")

    monkeypatch.setattr(admin_api, "send_email", fake_send)
    result = admin_api.send_test_email_template(
        "welcome",
        EmailTemplateTestRequest(
            to="QA@Clarity.com",
            subject="Draft {{user_name}}",
            html_body="<p>Draft for {{user_name}}</p>",
        ),
        db,
        admin,
        fake_request(),
    )
    assert result.delivered is True
    assert result.to == "qa@clarity.com"
    assert sent[0]["to"] == "qa@clarity.com"
    assert sent[0]["subject"] == "Draft Aarav Mehta"
    assert "Draft for Aarav Mehta" in sent[0]["html_body"]
    assert "Draft for Aarav Mehta" in sent[0]["text"]
    assert sent[0]["sender"] is admin
    test_audit = (
        db.query(AuditLog)
        .filter(AuditLog.action == "email_template.test_sent")
        .one()
    )
    assert test_audit.success is True
    assert test_audit.details["key"] == "welcome"
    assert test_audit.details["to"] == "qa@clarity.com"
    assert "Draft for" not in str(test_audit.details)

    with pytest.raises(ValidationError):
        EmailTemplateTestRequest(to="not-an-email")

    sent.clear()
    own_copy = admin_api.send_test_email_template(
        "welcome",
        EmailTemplateTestRequest(html_body="<p>Own inbox</p>"),
        db,
        admin,
        fake_request(),
    )
    assert own_copy.to == admin.email
    assert sent[0]["to"] == admin.email

    reset = admin_api.reset_email_template("welcome", db, admin, fake_request())
    assert reset["is_customized"] is False
    assert db.query(EmailTemplate).count() == 0
    reset_audit = (
        db.query(AuditLog)
        .filter(AuditLog.action == "email_template.reset")
        .one()
    )
    assert reset_audit.details == {"key": "welcome", "was_customized": True}
    db.close()


def test_email_template_admin_permissions_allow_only_it_admin():
    checker = require_roles(*UserRole.USER_ADMIN_ROLES)
    it_admin = User(role=UserRole.IT_ADMIN)
    assert checker(it_admin) is it_admin

    for role in (
        UserRole.SALES_DIRECTOR,
        UserRole.SALES_MANAGER,
        UserRole.SALES_REPRESENTATIVE,
    ):
        user = User(role=role)
        with pytest.raises(HTTPException) as error:
            checker(user)
        assert error.value.status_code == 403


def test_custom_templates_drive_invite_welcome_and_reset_emails(monkeypatch):
    db, admin, agent = setup_database()
    save_template(
        db,
        "invite",
        "Custom invite for {{invitee_name}}",
        "<p>Invite {{invitee_name}} as {{role}}."
        " <a href=\"{{invite_url}}\">Activate {{company_name}}</a></p>",
        admin,
    )
    save_template(
        db,
        "welcome",
        "Custom welcome {{user_name}}",
        "<p>Welcome {{user_name}} ({{email}}) as {{role}}."
        " <a href=\"{{sign_in_url}}\">Sign in</a></p>",
        admin,
    )
    save_template(
        db,
        "password_reset",
        "Custom reset {{user_name}}",
        "<p>Reset for {{user_name}}."
        " <a href=\"{{reset_url}}\">Choose password</a></p>",
        admin,
    )
    db.commit()

    sent: list[dict] = []

    def fake_send(db_arg, **kwargs):
        sent.append(kwargs)
        return MailResult(True, "Email sent through Brevo.")

    monkeypatch.setattr(mailer, "send_email", fake_send)

    created = admin_api.create_invite(
        InviteCreate(
            email="new.agent@clarity.com",
            full_name="New Agent",
            role=UserRole.SALES_REPRESENTATIVE,
        ),
        db,
        admin,
        fake_request(),
    )
    assert created.email_sent is True
    assert sent[0]["to"] == "new.agent@clarity.com"
    assert sent[0]["subject"] == "Custom invite for New Agent"
    assert created.token in sent[0]["text"]
    assert created.token in sent[0]["html_body"]
    assert "Invite New Agent as Sales Agent" in sent[0]["html_body"]

    welcome = send_welcome_email(db, agent, admin)
    assert welcome.delivered is True
    assert sent[1]["to"] == agent.email
    assert sent[1]["subject"] == "Custom welcome Sales Agent"
    assert "Welcome Sales Agent (agent@example.com) as Sales Agent" in sent[1]["html_body"]
    assert "Sign in" in sent[1]["text"]

    reset = send_password_reset_email(
        db,
        agent,
        "https://clarity.test/reset-password?token=raw-reset-token",
        datetime.utcnow() + timedelta(minutes=30),
    )
    assert reset.delivered is True
    assert sent[2]["subject"] == "Custom reset Sales Agent"
    assert "raw-reset-token" in sent[2]["text"]
    assert "raw-reset-token" in sent[2]["html_body"]
    assert len(sent) == 3
    db.close()


def test_custom_notification_and_mail_test_templates(monkeypatch):
    db, admin, agent = setup_database()
    save_template(
        db,
        "notification",
        "Alert: {{title}}",
        "<p>Hello {{user_name}}, {{body}}"
        " <a href=\"{{action_url}}\">Open Clarity</a></p>",
        admin,
    )
    save_template(
        db,
        "mail_test",
        "Mail check for {{email}}",
        "<p>{{user_name}} verified {{email}} on {{company_name}}.</p>",
        admin,
    )
    db.commit()

    row = queue_notification_email(
        db,
        agent,
        event="lead.assigned",
        title="Lead assigned to you",
        body="A lead <needs review>.",
        link="/leads/42",
    )
    db.commit()
    assert row.subject == "Alert: Lead assigned to you"
    assert "Hello Sales Agent" in row.html_body
    assert "A lead &lt;needs review&gt;." in row.html_body
    assert "/leads/42" in row.text_body
    assert "Open Clarity" in row.text_body

    account = UserMailAccount(
        user_id=admin.id,
        email_address="admin@clarity.test",
        display_name="IT Admin",
        smtp_host="smtp.clarity.test",
        smtp_port=587,
    )
    db.add(account)
    db.commit()

    sent: list[dict] = []

    def fake_send(db_arg, **kwargs):
        sent.append(kwargs)
        return MailResult(True, "Email sent through your mail account.")

    monkeypatch.setattr(auth_api, "send_email", fake_send)
    result = auth_api.test_mail_account(db, admin, fake_request())

    assert result.delivered is True
    assert sent[0]["to"] == "admin@clarity.test"
    assert sent[0]["subject"] == "Mail check for admin@clarity.test"
    assert "IT Admin verified admin@clarity.test on Clarity." in sent[0]["html_body"]
    assert "IT Admin verified admin@clarity.test on Clarity." in sent[0]["text"]
    db.refresh(account)
    assert account.is_verified is True
    assert account.last_verified_at is not None
    db.close()


def test_invite_email_defaults_preserve_token_in_plain_text(monkeypatch):
    db, admin, _ = setup_database()
    sent: list[dict] = []

    def fake_send(db_arg, **kwargs):
        sent.append(kwargs)
        return MailResult(True, "sent")

    monkeypatch.setattr(mailer, "send_email", fake_send)
    created = admin_api.create_invite(
        InviteCreate(
            email="token.agent@clarity.com",
            full_name="Token Agent",
            role=UserRole.SALES_REPRESENTATIVE,
        ),
        db,
        admin,
        fake_request(),
    )

    assert created.email_sent is True
    assert sent[0]["subject"] == "IT Admin invited you to join Clarity"
    assert created.token in sent[0]["text"]
    assert created.invite_url in sent[0]["html_body"]
    assert "Activate my account" in sent[0]["text"]
    db.close()
