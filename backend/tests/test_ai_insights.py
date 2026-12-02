import json
import os
from datetime import datetime, timedelta

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from fastapi import HTTPException

from app.api.ai import lead_next_action, list_deal_risks, opportunity_risk, summarize_meeting, today
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models import Activity, Lead, Opportunity, Team, User
from app.models.activity import ActivityType
from app.models.opportunity import OpportunityStage
from app.models.user import UserRole
from app.schemas.ai import MeetingSummaryRequest
from app.services.ai_insights import build_today, deal_risk_for_opportunity, deal_risks, next_action_for_lead
from app.services.ai_provider import OllamaProvider, OpenAICompatibleProvider, extract_json


def setup_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    team = Team(name="Enterprise")
    db.add(team)
    db.flush()
    manager = User(email="manager@example.com", full_name="Manager", hashed_password=hash_password("managerpass1"), role=UserRole.SALES_MANAGER, team_id=team.id)
    db.add(manager)
    db.commit()
    db.refresh(manager)
    agent = User(email="agent@example.com", full_name="Agent", hashed_password=hash_password("agentpass1"), role=UserRole.SALES_REPRESENTATIVE, team_id=team.id, manager_id=manager.id)
    outsider = User(email="outsider@example.com", full_name="Outsider", hashed_password=hash_password("outsider1"), role=UserRole.SALES_REPRESENTATIVE)
    db.add_all([agent, outsider])
    db.commit()
    for user in (manager, agent, outsider):
        db.refresh(user)
    return db, manager, agent, outsider


def test_next_action_flags_an_overdue_follow_up():
    db, manager, agent, outsider = setup_database()
    now = datetime.utcnow()
    lead = Lead(first_name="Ada", last_name="Lovelace", email="ada@example.com", status="contacted", owner_id=agent.id, created_at=now - timedelta(days=10))
    db.add(lead)
    db.commit()
    db.add(Activity(type=ActivityType.FOLLOW_UP, subject="Call Ada", owner_id=agent.id, lead_id=lead.id, due_at=now - timedelta(days=2)))
    db.commit()

    insight = next_action_for_lead(db, lead, agent, now=now, with_ai=False)
    assert insight.priority == "high"
    assert insight.action == "Complete the overdue follow-up"
    assert insight.channel == "call"
    assert insight.days_since_activity == 0
    assert any("overdue" in reason for reason in insight.reasons)

    with pytest.raises(HTTPException) as error:
        lead_next_action(lead.id, db, outsider)
    assert error.value.status_code == 404

    manager_insight = next_action_for_lead(db, lead, manager, now=now, with_ai=False)
    assert manager_insight.lead_id == lead.id
    db.close()


def test_deal_risk_uses_close_date_and_recent_movement():
    db, manager, agent, outsider = setup_database()
    now = datetime.utcnow()
    deal = Opportunity(
        name="Rollout",
        amount=250000,
        stage=OpportunityStage.PROPOSAL,
        probability=40,
        owner_id=agent.id,
        expected_close_date=now - timedelta(days=5),
        created_at=now - timedelta(days=40),
        updated_at=now - timedelta(days=20),
    )
    db.add(deal)
    db.commit()
    risky = deal_risk_for_opportunity(db, deal, agent, now=now, with_ai=False)
    assert risky.risk_level == "high"
    assert risky.risk_score >= 55
    assert any("close date" in reason.lower() for reason in risky.reasons)

    healthy = Opportunity(
        name="Healthy deal",
        amount=100000,
        stage=OpportunityStage.PROPOSAL,
        probability=70,
        owner_id=agent.id,
        expected_close_date=now + timedelta(days=20),
        updated_at=now - timedelta(days=1),
    )
    db.add(healthy)
    db.commit()
    db.add(Activity(type=ActivityType.MEETING, subject="Catch up", owner_id=agent.id, opportunity_id=healthy.id, created_at=now - timedelta(days=1), interaction_at=now - timedelta(days=1)))
    db.commit()
    healthy_risk = deal_risk_for_opportunity(db, healthy, agent, now=now, with_ai=False, last_activity=now - timedelta(days=1))
    assert healthy_risk.risk_level == "low"

    with pytest.raises(HTTPException):
        opportunity_risk(deal.id, db, outsider)

    assert any(item.opportunity_id == deal.id for item in deal_risks(db, agent, limit=10, now=now))
    assert deal_risks(db, outsider, limit=10, now=now) == []
    db.close()


def test_opportunity_risk_endpoint_uses_logged_activity():
    db, manager, agent, outsider = setup_database()
    now = datetime.utcnow()
    deal = Opportunity(
        name="Active deal",
        amount=100000,
        stage=OpportunityStage.PROPOSAL,
        probability=70,
        owner_id=agent.id,
        expected_close_date=now + timedelta(days=20),
        updated_at=now - timedelta(days=1),
    )
    db.add(deal)
    db.commit()
    db.add(Activity(type=ActivityType.CALL, subject="Discovery call", owner_id=agent.id, opportunity_id=deal.id, interaction_at=now, created_at=now))
    db.commit()

    risk = opportunity_risk(deal.id, db, agent)
    assert not any("No customer interaction" in reason for reason in risk.reasons)
    assert risk.risk_level == "low"
    db.close()


def test_today_queue_is_role_scoped_and_prioritised():
    db, manager, agent, outsider = setup_database()
    now = datetime.utcnow()
    lead = Lead(first_name="Grace", last_name="Hopper", email="grace@example.com", status="new", owner_id=agent.id, created_at=now - timedelta(days=5))
    db.add(lead)
    db.commit()
    db.add_all([
        Activity(type=ActivityType.FOLLOW_UP, subject="Call Grace", owner_id=agent.id, lead_id=lead.id, due_at=now - timedelta(days=1)),
        Opportunity(name="Stalled rollout", amount=400000, stage=OpportunityStage.NEGOTIATION, probability=30, owner_id=agent.id, expected_close_date=now - timedelta(days=3), updated_at=now - timedelta(days=30)),
    ])
    db.commit()

    agent_today = build_today(db, agent, now=now)
    assert agent_today.counts.overdue >= 1
    assert agent_today.counts.at_risk_deals >= 1
    assert agent_today.items[0].priority == "high"
    assert all(item.key.startswith(("activity-", "lead-", "deal-")) for item in agent_today.items)

    manager_today = build_today(db, manager, now=now)
    assert manager_today.counts.overdue >= 1
    assert today(db, manager).counts.overdue >= 1

    outsider_today = build_today(db, outsider, now=now)
    assert outsider_today.items == []
    assert outsider_today.counts.overdue == 0

    risks = list_deal_risks(db, agent, limit=5)
    assert risks.items
    db.close()


def test_ai_json_helpers_fall_back_safely():
    assert extract_json('Here is the result: {"subject": "Hi", "body": "Hello"}') == {"subject": "Hi", "body": "Hello"}
    assert extract_json("not json") is None


class FakeResponse:
    def __init__(self, payload: dict):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self) -> bytes:
        return json.dumps(self.payload).encode()


def test_openai_compatible_provider_parses_chat_completion(monkeypatch):
    captured = {}

    def fake_urlopen(http_request, timeout):
        captured["body"] = json.loads(http_request.data.decode())
        captured["timeout"] = timeout
        return FakeResponse({"choices": [{"message": {"content": "  hello  "}}]})

    monkeypatch.setattr("app.services.ai_provider.request.urlopen", fake_urlopen)
    provider = OpenAICompatibleProvider("http://model.test/v1", "secret", "test-model", 9)
    assert provider.generate("system", "prompt") == "hello"
    assert captured["body"]["model"] == "test-model"
    assert captured["timeout"] == 9


def test_ollama_provider_parses_chat_response(monkeypatch):
    def fake_urlopen(http_request, timeout):
        return FakeResponse({"message": {"content": "local answer"}})

    monkeypatch.setattr("app.services.ai_provider.request.urlopen", fake_urlopen)
    provider = OllamaProvider("http://localhost:11434", "llama-test", 9)
    assert provider.generate("system", "prompt") == "local answer"


def test_meeting_summary_extracts_objections_and_creates_tasks(monkeypatch):
    db, manager, agent, outsider = setup_database()
    now = datetime.utcnow()
    monkeypatch.setattr("app.services.meeting_summary.generate_json", lambda *args, **kwargs: (None, None))
    lead = Lead(
        first_name="Sarah",
        last_name="Connor",
        email="sarah@example.com",
        status="contacted",
        owner_id=agent.id,
    )
    db.add(lead)
    db.commit()
    payload = MeetingSummaryRequest(
        transcript=(
            "Sarah said the pricing feels too expensive for the current budget. "
            "We will send a revised proposal with a smaller package on Friday. "
            "She needs approval from her finance director before signing. "
            "I will call her next Tuesday to confirm the next step."
        ),
        lead_id=lead.id,
        create_tasks=True,
        task_due_at=now + timedelta(days=1),
    )

    result = summarize_meeting(payload, db, agent)
    db.commit()

    assert result.source == "rules"
    assert result.lead_id == lead.id
    assert "expensive" in result.summary.lower()
    assert any("budget" in objection.lower() for objection in result.objections)
    assert any("send" in action.lower() for action in result.next_actions)
    assert result.recommended_follow_up
    assert result.tasks
    task = db.get(Activity, result.tasks[0].id)
    assert task is not None
    assert task.type == ActivityType.TASK
    assert task.owner_id == agent.id
    assert task.lead_id == lead.id
    assert task.due_at is not None

    repeated = summarize_meeting(payload, db, agent)
    assert repeated.tasks
    assert all(item.created is False for item in repeated.tasks)

    with pytest.raises(HTTPException) as error:
        summarize_meeting(payload, db, outsider)
    assert error.value.status_code == 404
    db.close()