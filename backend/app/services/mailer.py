"""Outgoing email delivery.

Three layers of configuration are supported:

1. A per-user mailbox (``user_mail_accounts``) configured in Settings. When the
   sender has one, it is tried first.
2. A workspace HTTPS email API (Brevo or Resend) configured through
   ``BREVO_API_KEY``/``RESEND_API_KEY`` and ``EMAIL_FROM``. This works on hosts
   that block outbound SMTP, including Render Free.
3. A workspace SMTP relay configured through ``SMTP_*`` environment variables.

When none is configured the CRM still works: sends return a failed result with
a helpful message, and invitations keep the one-time link in the admin UI.
"""

from __future__ import annotations

import html
import json
import logging
import smtplib
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import decrypt_secret
from app.models.invite import UserInvite
from app.models.mail_account import UserMailAccount
from app.models.user import User, UserRole

logger = logging.getLogger(__name__)

HTTPS_PROVIDER_LABELS = {"resend": "Resend", "brevo": "Brevo"}


@dataclass
class MailResult:
    delivered: bool
    detail: str


def _build_message(*, to: str, subject: str, text: str, html_body: str | None, from_email: str, from_name: str) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = formataddr((from_name, from_email))
    message["To"] = to
    message.set_content(text)
    if html_body:
        message.add_alternative(html_body, subtype="html")
    return message


def _send_smtp(
    *,
    host: str,
    port: int,
    username: str | None,
    password: str | None,
    from_email: str,
    from_name: str,
    use_tls: bool,
    use_ssl: bool,
    timeout: int,
    to: str,
    subject: str,
    text: str,
    html_body: str | None,
    source: str,
) -> MailResult:
    try:
        message = _build_message(
            to=to,
            subject=subject,
            text=text,
            html_body=html_body,
            from_email=from_email,
            from_name=from_name,
        )
        if use_ssl:
            client: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=timeout)
        else:
            client = smtplib.SMTP(host, port, timeout=timeout)
        with client:
            client.ehlo()
            if use_tls and not use_ssl:
                client.starttls(context=ssl.create_default_context())
                client.ehlo()
            if username:
                client.login(username, password or "")
            client.send_message(message)
    except Exception as error:  # Email is best-effort; never block the caller.
        logger.warning("Email delivery failed via %s: %s", source, error)
        return MailResult(False, f"Could not send email through {source}. Check the mail account settings and try again.")
    return MailResult(True, f"Email sent through {source}.")


def _post_json(url: str, payload: dict, headers: dict[str, str], timeout: int) -> tuple[int, bytes]:
    """POST JSON over HTTPS. Kept separate so tests never touch the network."""

    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status), response.read(2048)
    except urllib.error.HTTPError as error:
        return int(error.code), error.read(2048)


def _provider_error(body: bytes) -> str | None:
    """Extract a short, non-secret explanation from a provider error body."""

    try:
        payload = json.loads(body.decode("utf-8", "replace"))
    except (ValueError, UnicodeDecodeError):
        return None
    message = payload.get("message") if isinstance(payload, dict) else None
    if not isinstance(message, str):
        return None
    cleaned = " ".join(message.split())[:160]
    return cleaned or None


def _https_payload(
    provider: str,
    *,
    message: EmailMessage,
    from_email: str,
    from_name: str,
    api_key: str,
    to: str,
    subject: str,
    text: str,
    html_body: str | None,
) -> tuple[dict[str, object], dict[str, str]]:
    """Build the provider payload and headers. Keys never leave this function."""

    common = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "Clarity-CRM",
    }
    if provider == "brevo":
        payload: dict[str, object] = {
            "sender": {"name": from_name, "email": from_email},
            "to": [{"email": to}],
            "subject": subject,
            "textContent": text,
        }
        if html_body:
            payload["htmlContent"] = html_body
        return payload, {**common, "api-key": api_key}

    payload = {
        "from": str(message["From"]),
        "to": [to],
        "subject": subject,
        "text": text,
    }
    if html_body:
        payload["html"] = html_body
    return payload, {**common, "Authorization": f"Bearer {api_key}"}


def _send_https(
    *,
    provider: str,
    from_email: str,
    from_name: str,
    api_key: str,
    api_url: str,
    timeout: int,
    to: str,
    subject: str,
    text: str,
    html_body: str | None,
) -> MailResult:
    label = HTTPS_PROVIDER_LABELS.get(provider, provider.title())
    key_variable = "BREVO_API_KEY" if provider == "brevo" else "RESEND_API_KEY"
    try:
        message = _build_message(
            to=to,
            subject=subject,
            text=text,
            html_body=html_body,
            from_email=from_email,
            from_name=from_name,
        )
    except Exception as error:
        logger.warning("Could not prepare HTTPS email: %s", error)
        return MailResult(False, "Could not prepare the email. Check the sender and recipient addresses.")

    payload, headers = _https_payload(
        provider,
        message=message,
        from_email=from_email,
        from_name=from_name,
        api_key=api_key,
        to=to,
        subject=subject,
        text=text,
        html_body=html_body,
    )
    try:
        status, body = _post_json(api_url, payload, headers, timeout)
    except Exception as error:  # DNS, TLS, firewall, timeout...
        logger.warning("Email delivery failed via %s: %s", label, error)
        return MailResult(False, f"Could not reach {label} from this server. Check outbound HTTPS access and try again.")

    if 200 <= status < 300:
        return MailResult(True, f"Email sent through {label}.")

    detail = _provider_error(body)
    logger.warning("%s rejected email: HTTP %s%s", label, status, f" ({detail})" if detail else "")
    if status in {401, 403}:
        if detail and "ip address" in detail.lower():
            return MailResult(
                False,
                f"{label} blocked this server's IP address. Disable IP access restrictions "
                f"or allowlist this server's IP in {label}, then try again.",
            )
        return MailResult(False, f"{label} rejected the API key. Check {key_variable} in the workspace settings.")
    if status == 429:
        return MailResult(False, f"{label} rate limit reached. The message will be retried.")
    if status in {400, 402, 422}:
        hint = (
            " Verify EMAIL_FROM is an activated sender in Brevo."
            if provider == "brevo"
            else " Verify EMAIL_FROM uses a domain verified in Resend."
        )
        reason = f" {detail}" if detail else hint
        return MailResult(False, f"{label} rejected the message.{reason}")
    return MailResult(False, f"{label} could not accept the message (HTTP {status}). Check the provider status and try again.")


def _send_workspace(
    *,
    to: str,
    subject: str,
    text: str,
    html_body: str | None,
) -> MailResult:
    settings = get_settings()
    provider = settings.email_provider_name
    if provider in HTTPS_PROVIDER_LABELS:
        return _send_https(
            provider=provider,
            from_email=settings.workspace_from_email,
            from_name=settings.workspace_from_name,
            api_key=settings.https_api_key,
            api_url=settings.https_api_endpoint,
            timeout=settings.email_api_timeout_seconds,
            to=to,
            subject=subject,
            text=text,
            html_body=html_body,
        )
    if provider == "smtp":
        return _send_smtp(
            host=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_username or None,
            password=settings.smtp_password or None,
            from_email=settings.smtp_from_email,
            from_name=settings.workspace_from_name,
            use_tls=settings.smtp_use_tls,
            use_ssl=settings.smtp_use_ssl,
            timeout=settings.smtp_timeout_seconds,
            to=to,
            subject=subject,
            text=text,
            html_body=html_body,
            source="the workspace mail server",
        )

    selected = (settings.email_provider or "auto").strip().lower()
    if selected == "brevo":
        return MailResult(
            False,
            "Brevo is selected but not configured. Set BREVO_API_KEY and EMAIL_FROM in the workspace settings.",
        )
    if selected in {"resend", "http", "https"}:
        return MailResult(
            False,
            "The HTTPS email provider is selected but not configured. "
            "Set BREVO_API_KEY or RESEND_API_KEY and EMAIL_FROM in the workspace settings.",
        )
    if selected == "smtp":
        return MailResult(
            False,
            "SMTP is selected but not configured. Set SMTP_HOST and SMTP_FROM_EMAIL, "
            "or switch EMAIL_PROVIDER to auto.",
        )
    return MailResult(
        False,
        "Email delivery is not configured. Set BREVO_API_KEY and EMAIL_FROM "
        "(Brevo can verify a single sender address, so no domain is needed) or "
        "RESEND_API_KEY with a verified domain, or configure SMTP_HOST and SMTP_FROM_EMAIL.",
    )


def send_email(
    db: Session,
    *,
    to: str,
    subject: str,
    text: str,
    html_body: str | None = None,
    sender: User | None = None,
) -> MailResult:
    settings = get_settings()
    account = (
        db.query(UserMailAccount).filter(UserMailAccount.user_id == sender.id).first()
        if sender
        else None
    )
    if account:
        result = _send_smtp(
            host=account.smtp_host,
            port=account.smtp_port,
            username=account.smtp_username,
            password=decrypt_secret(account.smtp_password_encrypted),
            from_email=account.email_address,
            from_name=account.display_name or sender.full_name,
            use_tls=account.use_tls,
            use_ssl=account.use_ssl,
            timeout=settings.smtp_timeout_seconds,
            to=to,
            subject=subject,
            text=text,
            html_body=html_body,
            source="your mail account",
        )
        if result.delivered:
            return result
        # A personal mailbox may be blocked or misconfigured. Fall back to the
        # workspace provider so an invitation is not lost.
        if not settings.workspace_email_preferred:
            return result
        fallback = _send_workspace(to=to, subject=subject, text=text, html_body=html_body)
        if fallback.delivered:
            return MailResult(
                True,
                "Email sent through the workspace mail service because your mail account could not deliver it.",
            )
        return MailResult(
            False,
            "Your mail account could not deliver the message, and the workspace mail service failed too. "
            + fallback.detail,
        )

    return _send_workspace(to=to, subject=subject, text=text, html_body=html_body)


def _invite_copy(invite: UserInvite, invite_url: str, inviter: User, expires_at: datetime) -> tuple[str, str, str]:
    name = html.escape(invite.full_name)
    inviter_name = html.escape(inviter.full_name)
    url = html.escape(invite_url, quote=True)
    expiry = expires_at.strftime("%d %b %Y, %H:%M UTC")
    role = UserRole.LABELS.get(invite.role, invite.role)
    subject = f"You're invited to Clarity CRM — {role}"
    text = (
        f"Hello {invite.full_name},\n\n"
        f"{inviter.full_name} invited you to Clarity CRM as {role}.\n"
        f"Activate your account here:\n{invite_url}\n\n"
        f"This link expires on {expiry} and can be used once.\n"
        "If you were not expecting this invitation, you can ignore this email.\n"
    )
    html_body = f"""\
<!doctype html>
<html lang="en">
  <body style="margin:0;padding:24px;background:#f4f7f5;font-family:Arial,Helvetica,sans-serif;color:#0f172a">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
      <tr><td align="center">
        <table role="presentation" width="100%" style="max-width:560px;background:#ffffff;border-radius:16px;overflow:hidden">
          <tr>
            <td style="background:#047857;padding:20px 28px;color:#ffffff;font-size:18px;font-weight:700">Clarity CRM</td>
          </tr>
          <tr>
            <td style="padding:28px">
              <h1 style="margin:0 0 12px;font-size:22px">Hello {name},</h1>
              <p style="margin:0 0 16px;line-height:1.6">
                {inviter_name} invited you to Clarity CRM as <strong>{html.escape(role)}</strong>.
                Activate your account by choosing a password.
              </p>
              <p style="margin:24px 0">
                <a href="{url}" style="background:#059669;color:#ffffff;text-decoration:none;padding:12px 22px;border-radius:10px;font-weight:600;display:inline-block">Activate my account</a>
              </p>
              <p style="margin:0 0 8px;line-height:1.6;color:#475569;font-size:13px">
                This link expires on {html.escape(expiry)} and can be used once.
              </p>
              <p style="margin:0;line-height:1.6;color:#64748b;font-size:12px">
                If you were not expecting this invitation, you can ignore this email.
              </p>
            </td>
          </tr>
        </table>
      </td></tr>
    </table>
  </body>
</html>"""
    return subject, text, html_body


def send_invite_email(
    db: Session,
    invite: UserInvite,
    invite_url: str,
    inviter: User,
) -> MailResult:
    subject, text, html_body = _invite_copy(invite, invite_url, inviter, invite.expires_at)
    return send_email(
        db,
        to=invite.email,
        subject=subject,
        text=text,
        html_body=html_body,
        sender=inviter,
    )


def _password_reset_copy(user: User, reset_url: str, expires_at: datetime) -> tuple[str, str, str]:
    name = html.escape(user.full_name)
    url = html.escape(reset_url, quote=True)
    expiry = expires_at.strftime("%d %b %Y, %H:%M UTC")
    subject = "Reset your Clarity CRM password"
    text = (
        f"Hello {user.full_name},\n\n"
        "We received a request to reset the password for your Clarity CRM account.\n"
        f"Choose a new password here:\n{reset_url}\n\n"
        f"This link expires on {expiry} and can be used once. "
        "If you did not request a reset, you can ignore this email; your password "
        "will not change.\n"
    )
    html_body = f"""\
<!doctype html>
<html lang="en">
  <body style="margin:0;padding:24px;background:#f4f7f5;font-family:Arial,Helvetica,sans-serif;color:#0f172a">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
      <tr><td align="center">
        <table role="presentation" width="100%" style="max-width:560px;background:#ffffff;border-radius:16px;overflow:hidden">
          <tr>
            <td style="background:#047857;padding:20px 28px;color:#ffffff;font-size:18px;font-weight:700">Clarity CRM</td>
          </tr>
          <tr>
            <td style="padding:28px">
              <h1 style="margin:0 0 12px;font-size:22px">Hello {name},</h1>
              <p style="margin:0 0 16px;line-height:1.6">
                We received a request to reset the password for your Clarity CRM account.
              </p>
              <p style="margin:24px 0">
                <a href="{url}" style="background:#059669;color:#ffffff;text-decoration:none;padding:12px 22px;border-radius:10px;font-weight:600;display:inline-block">Choose a new password</a>
              </p>
              <p style="margin:0 0 8px;line-height:1.6;color:#475569;font-size:13px">
                This link expires on {html.escape(expiry)} and can be used once.
              </p>
              <p style="margin:0;line-height:1.6;color:#64748b;font-size:12px">
                If you did not request a reset, you can ignore this email; your password will not change.
              </p>
            </td>
          </tr>
        </table>
      </td></tr>
    </table>
  </body>
</html>"""
    return subject, text, html_body


def send_password_reset_email(
    db: Session,
    user: User,
    reset_url: str,
    expires_at: datetime,
) -> MailResult:
    """Send the reset link from the workspace relay.

    No sender mailbox is used: a reset request comes from someone who cannot sign
    in, so delivery must not depend on that person's own SMTP settings.
    """

    subject, text, html_body = _password_reset_copy(user, reset_url, expires_at)
    return send_email(db, to=user.email, subject=subject, text=text, html_body=html_body)


def send_welcome_email(db: Session, user: User, actor: User) -> MailResult:
    settings = get_settings()
    sign_in_url = f"{settings.frontend_url}/login"
    subject = "Your Clarity CRM account is ready"
    text = (
        f"Hello {user.full_name},\n\n"
        f"{actor.full_name} created your Clarity CRM account.\n"
        f"Work email: {user.email}\n"
        f"Sign in: {sign_in_url}\n\n"
        "Use the password provided by your Superadmin. You can change it at any "
        "time from Settings > Security.\n"
    )
    html_body = f"""\
<!doctype html>
<html lang="en">
  <body style="margin:0;padding:24px;background:#f4f7f5;font-family:Arial,Helvetica,sans-serif;color:#0f172a">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
      <tr><td align="center">
        <table role="presentation" width="100%" style="max-width:560px;background:#ffffff;border-radius:16px;overflow:hidden">
          <tr><td style="background:#047857;padding:20px 28px;color:#ffffff;font-size:18px;font-weight:700">Clarity CRM</td></tr>
          <tr>
            <td style="padding:28px">
              <h1 style="margin:0 0 12px;font-size:22px">Hello {html.escape(user.full_name)},</h1>
              <p style="margin:0 0 16px;line-height:1.6">
                {html.escape(actor.full_name)} created your Clarity CRM account.
                Sign in with <strong>{html.escape(user.email)}</strong> and the password your Superadmin provided.
              </p>
              <p style="margin:24px 0">
                <a href="{html.escape(sign_in_url, quote=True)}" style="background:#059669;color:#ffffff;text-decoration:none;padding:12px 22px;border-radius:10px;font-weight:600;display:inline-block">Open Clarity CRM</a>
              </p>
              <p style="margin:0;line-height:1.6;color:#64748b;font-size:12px">
                You can change your password at any time from Settings &gt; Security.
              </p>
            </td>
          </tr>
        </table>
      </td></tr>
    </table>
  </body>
</html>"""
    return send_email(db, to=user.email, subject=subject, text=text, html_body=html_body, sender=actor)
