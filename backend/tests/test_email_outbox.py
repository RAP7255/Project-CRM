import os
from datetime import datetime, timedelta

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models import EmailOutbox, Notification, User
from app.models.notification import NotificationPreference
from app.models.user import UserRole
from app.services import email_outbox
from app.services.email_outbox import process_email_outbox, queue_notification_email
from app.services.mailer import MailResult
from app.services.notifications import notify


def setup_database() -> tuple:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    user = User(
        email="agent@example.com",
        full_name="Email Agent",
        hashed_password=hash_password("password1"),
        role=UserRole.SALES_REPRESENTATIVE,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return db, user


def set_preference(db, user: User, event: str, channel: str, enabled: bool) -> None:
    db.add(NotificationPreference(user_id=user.id, event=event, channel=channel, enabled=enabled))
    db.commit()


def send_notification(db, user: User, *, dedupe_hours: int | None = 1) -> list[Notification]:
    created = notify(
        db,
        [user.id],
        event="lead.assigned",
        title="Lead assigned to you",
        body="A new lead is waiting for review.",
        kind="lead",
        entity_type="lead",
        entity_id=42,
        link="/leads/42",
        dedupe_hours=dedupe_hours,
    )
    # The session disables autoflush, so tests persist before asserting like a
    # real request would.
    db.commit()
    return created


def test_email_is_off_by_default():
    db, user = setup_database()
    send_notification(db, user)

    assert db.query(Notification).filter(Notification.user_id == user.id).count() == 1
    assert db.query(EmailOutbox).count() == 0
    db.close()


def test_email_preference_queues_delivery():
    db, user = setup_database()
    set_preference(db, user, "lead.assigned", "email", True)

    send_notification(db, user)

    rows = db.query(EmailOutbox).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.recipient == user.email
    assert row.subject == "Lead assigned to you"
    assert row.status == "pending"
    assert row.attempts == 0
    assert "/leads/42" in row.text_body
    assert "Clarity CRM" in row.html_body
    db.close()


def test_email_only_preference_skips_in_app_notification():
    db, user = setup_database()
    set_preference(db, user, "lead.assigned", "in_app", False)
    set_preference(db, user, "lead.assigned", "email", True)

    created = send_notification(db, user)

    assert created == []
    assert db.query(Notification).filter(Notification.user_id == user.id).count() == 0
    assert db.query(EmailOutbox).filter(EmailOutbox.user_id == user.id).count() == 1
    db.close()


def test_repeated_event_does_not_duplicate_the_email():
    db, user = setup_database()
    set_preference(db, user, "lead.assigned", "in_app", False)
    set_preference(db, user, "lead.assigned", "email", True)

    send_notification(db, user)
    send_notification(db, user)

    assert db.query(EmailOutbox).filter(EmailOutbox.user_id == user.id).count() == 1
    db.close()


def test_burst_of_events_is_throttled_to_one_email():
    db, user = setup_database()
    set_preference(db, user, "lead.assigned", "in_app", False)
    set_preference(db, user, "lead.assigned", "email", True)

    notify(db, [user.id], event="lead.assigned", title="One", kind="lead")
    notify(db, [user.id], event="lead.assigned", title="Two", kind="lead")
    db.commit()

    assert db.query(EmailOutbox).filter(EmailOutbox.user_id == user.id).count() == 1
    db.close()


def test_worker_marks_successful_delivery(monkeypatch):
    db, user = setup_database()
    set_preference(db, user, "lead.assigned", "email", True)
    send_notification(db, user)

    calls = []

    def fake_send_email(db_arg, **kwargs):
        calls.append(kwargs)
        return MailResult(True, "sent")

    monkeypatch.setattr(email_outbox, "send_email", fake_send_email)
    result = process_email_outbox(db)

    row = db.query(EmailOutbox).one()
    assert result == {"processed": 1, "sent": 1, "retried": 0, "failed": 0}
    assert row.status == "sent"
    assert row.sent_at is not None
    assert calls[0]["to"] == user.email
    db.close()


def test_worker_retries_failures_with_backoff(monkeypatch):
    db, user = setup_database()
    set_preference(db, user, "lead.assigned", "email", True)
    send_notification(db, user)

    monkeypatch.setattr(email_outbox, "send_email", lambda db_arg, **kwargs: MailResult(False, "relay rejected the message"))
    before = datetime.utcnow()
    result = process_email_outbox(db)

    row = db.query(EmailOutbox).one()
    assert result == {"processed": 1, "sent": 0, "retried": 1, "failed": 0}
    assert row.status == "pending"
    assert row.attempts == 1
    assert row.last_error == "relay rejected the message"
    assert row.next_attempt_at is not None
    assert row.next_attempt_at > before
    db.close()


def test_worker_stops_after_maximum_attempts(monkeypatch):
    db, user = setup_database()
    set_preference(db, user, "lead.assigned", "email", True)
    send_notification(db, user)

    row = db.query(EmailOutbox).one()
    row.attempts = email_outbox.OUTBOX_MAX_ATTEMPTS - 1
    db.commit()

    monkeypatch.setattr(email_outbox, "send_email", lambda db_arg, **kwargs: MailResult(False, "still failing"))
    result = process_email_outbox(db)

    db.refresh(row)
    assert result == {"processed": 1, "sent": 0, "retried": 0, "failed": 1}
    assert row.status == "failed"
    assert row.attempts == email_outbox.OUTBOX_MAX_ATTEMPTS
    assert row.next_attempt_at is None
    db.close()


def test_inactive_recipient_is_not_emailed(monkeypatch):
    db, user = setup_database()
    row = queue_notification_email(
        db,
        user,
        event="lead.assigned",
        title="Lead assigned",
        body="Body",
        link="/leads/1",
    )
    db.commit()
    user.is_active = False
    db.commit()

    calls = []
    monkeypatch.setattr(email_outbox, "send_email", lambda *args, **kwargs: calls.append(1))
    result = process_email_outbox(db)

    db.refresh(row)
    assert result == {"processed": 1, "sent": 0, "retried": 0, "failed": 1}
    assert row.status == "failed"
    assert row.last_error == "Recipient account is unavailable."
    assert calls == []
    db.close()


def test_future_retry_is_not_picked_early(monkeypatch):
    db, user = setup_database()
    row = queue_notification_email(
        db,
        user,
        event="lead.assigned",
        title="Lead assigned",
        body="Body",
        link="/leads/1",
    )
    row.next_attempt_at = datetime.utcnow() + timedelta(minutes=10)
    db.commit()

    monkeypatch.setattr(email_outbox, "send_email", lambda *args, **kwargs: MailResult(True, "sent"))
    result = process_email_outbox(db)

    assert result == {"processed": 0, "sent": 0, "retried": 0, "failed": 0}
    db.close()
