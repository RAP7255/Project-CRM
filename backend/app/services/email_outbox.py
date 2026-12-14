"""Notification email queue and background delivery.

``notify`` writes an outbox row inside the same transaction as the in-app
notification. A small background worker delivers pending rows, retries with
backoff, and gives up after a bounded number of attempts. A failure never
affects the original business action.
"""

from __future__ import annotations

import asyncio
import html
import logging
from datetime import datetime, timedelta

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models.notification import EmailOutbox
from app.models.user import User
from app.services.mailer import send_email

logger = logging.getLogger(__name__)

OUTBOX_MAX_ATTEMPTS = 5
RETRY_DELAYS_MINUTES = (1, 5, 15, 60, 180)


def _absolute_link(link: str | None) -> str:
    settings = get_settings()
    base = settings.frontend_url.rstrip("/")
    if not link:
        return base
    return link if link.startswith(("http://", "https://")) else f"{base}/{link.lstrip('/')}"


def _notification_copy(user: User, title: str, body: str | None, link: str | None) -> tuple[str, str]:
    target = _absolute_link(link)
    name = user.full_name or user.email
    summary = body or title
    text = (
        f"Hello {name},\n\n"
        f"{summary}\n\n"
        f"Open Clarity CRM: {target}\n\n"
        "You are receiving this email because you enabled email alerts in Clarity CRM. "
        "Manage them in Settings > Notifications.\n"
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
              <h1 style="margin:0 0 12px;font-size:20px">{html.escape(title)}</h1>
              <p style="margin:0 0 18px;line-height:1.6">{html.escape(summary).replace(chr(10), "<br>")}</p>
              <p style="margin:24px 0">
                <a href="{html.escape(target, quote=True)}" style="background:#059669;color:#ffffff;text-decoration:none;padding:12px 22px;border-radius:10px;font-weight:600;display:inline-block">Open Clarity CRM</a>
              </p>
              <p style="margin:0;line-height:1.6;color:#64748b;font-size:12px">
                You are receiving this email because you enabled email alerts. Manage them in Settings &gt; Notifications.
              </p>
            </td>
          </tr>
        </table>
      </td></tr>
    </table>
  </body>
</html>"""
    return text, html_body


def queue_notification_email(
    db: Session,
    user: User,
    *,
    event: str,
    title: str,
    body: str | None,
    link: str | None,
    entity_type: str | None = None,
    entity_id: int | None = None,
) -> EmailOutbox:
    text, html_body = _notification_copy(user, title, body, link)
    row = EmailOutbox(
        user_id=user.id,
        recipient=user.email,
        subject=title[:255],
        text_body=text,
        html_body=html_body,
        event=event,
        entity_type=entity_type,
        entity_id=entity_id,
    )
    db.add(row)
    return row


def recent_email_exists(
    db: Session,
    *,
    user_id: int,
    event: str,
    entity_type: str | None,
    entity_id: int | None,
    since: datetime,
) -> bool:
    query = db.query(EmailOutbox.id).filter(
        EmailOutbox.user_id == user_id,
        EmailOutbox.event == event,
        EmailOutbox.created_at >= since,
    )
    if entity_type:
        query = query.filter(EmailOutbox.entity_type == entity_type)
    if entity_id is not None:
        query = query.filter(EmailOutbox.entity_id == entity_id)
    return query.first() is not None


def process_email_outbox(db: Session, limit: int = 20) -> dict[str, int]:
    """Deliver due pending rows. Commits after each row so progress is durable."""

    now = datetime.utcnow()
    query = (
        db.query(EmailOutbox)
        .filter(
            EmailOutbox.status == "pending",
            or_(EmailOutbox.next_attempt_at.is_(None), EmailOutbox.next_attempt_at <= now),
        )
        .order_by(EmailOutbox.created_at.asc())
        .limit(limit)
    )
    if db.bind is not None and db.bind.dialect.name != "sqlite":
        query = query.with_for_update(skip_locked=True)
    rows = query.all()

    sent = retried = failed = 0
    for row in rows:
        user = db.get(User, row.user_id)
        if user is None or not user.is_active:
            row.status = "failed"
            row.attempts += 1
            row.last_error = "Recipient account is unavailable."
            failed += 1
            db.commit()
            continue

        # Prefer the workspace provider (HTTPS first, then SMTP) for system mail;
        # only use the recipient's own mailbox when no workspace provider is
        # selected. That keeps alert email off a blocked SMTP path.
        settings = get_settings()
        sender = None if settings.workspace_email_preferred else user
        result = send_email(
            db,
            to=row.recipient,
            subject=row.subject,
            text=row.text_body,
            html_body=row.html_body,
            sender=sender,
        )
        if result.delivered:
            row.status = "sent"
            row.sent_at = now
            row.last_error = None
            sent += 1
        else:
            row.attempts += 1
            row.last_error = result.detail[:500]
            if row.attempts >= OUTBOX_MAX_ATTEMPTS:
                row.status = "failed"
                failed += 1
            else:
                delay = RETRY_DELAYS_MINUTES[min(row.attempts - 1, len(RETRY_DELAYS_MINUTES) - 1)]
                row.next_attempt_at = now + timedelta(minutes=delay)
                retried += 1
        db.commit()

    return {"processed": len(rows), "sent": sent, "retried": retried, "failed": failed}


def _process_once() -> dict[str, int]:
    db = SessionLocal()
    try:
        return process_email_outbox(db)
    finally:
        db.close()


async def email_outbox_worker() -> None:
    settings = get_settings()
    while True:
        try:
            # SMTP/HTTPS delivery is blocking, so it runs off the event loop.
            result = await asyncio.to_thread(_process_once)
            if result["processed"]:
                logger.info("email outbox: %s", result)
        except Exception:  # pragma: no cover - background safety net
            logger.exception("email outbox cycle failed")
        await asyncio.sleep(max(10, settings.email_outbox_interval_seconds))
