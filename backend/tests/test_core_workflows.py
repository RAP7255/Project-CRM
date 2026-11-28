import os

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from starlette.requests import Request

from app.api.ai import draft_email, score_lead
from app.api.dashboard import get_summary
from app.api.leads import create_lead, update_lead
from app.api.notifications import due_reminders, list_notifications, mark_read
from app.core.database import Base, SessionLocal, engine
from app.models import Activity, Lead, Notification, Opportunity, User
from app.models.activity import ActivityType
from app.models.lead import LeadStatus
from app.models.opportunity import OpportunityStage
from app.schemas.ai import EmailDraftRequest
from app.schemas.lead import LeadCreate, LeadUpdate


def setup_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    user = User(email="rep@example.com", full_name="Representative", hashed_password="test")
    db.add(user); db.commit(); db.refresh(user)
    return db, user


def fake_request() -> Request:
    return Request({"type": "http", "method": "POST", "path": "/", "headers": [], "client": ("127.0.0.1", 5000), "query_string": b"", "scheme": "http", "server": ("testserver", 80)})


def test_lead_scoring_dashboard_and_reminders():
    db, user = setup_database()
    lead = create_lead(LeadCreate(first_name="Ada", last_name="Lovelace", email="ada@example.com", phone="123", source="Referral"), db, user, fake_request())
    lead = update_lead(lead.id, LeadUpdate(status=LeadStatus.QUALIFIED), db, user, fake_request())
    db.add(Opportunity(name="AI rollout", amount=25000, stage=OpportunityStage.PROPOSAL, owner_id=user.id))
    db.add(Activity(type=ActivityType.FOLLOW_UP, subject="Call Ada", owner_id=user.id))
    notification = Notification(user_id=user.id, title="Follow-up due", body="Call Ada")
    db.add(notification); db.commit()

    score = score_lead(lead.id, db, user)
    summary = get_summary(db, user)
    assert score.classification == "hot"
    assert summary.total_leads == 1 and summary.pipeline_value == 25000
    assert len(list_notifications(db, user, limit=50)) >= 1
    assert mark_read(notification.id, db, user).is_read
    assert due_reminders(db, user) == []
    db.close()


def test_email_draft():
    response = draft_email(EmailDraftRequest(recipient_name="Ada", purpose="the proposal", sender_name="Jordan"), None)
    assert response.subject.startswith("Following up")
    assert "Ada" in response.body
