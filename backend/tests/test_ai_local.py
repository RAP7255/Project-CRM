import json
import os
from datetime import datetime, timedelta

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from fastapi import HTTPException

from app.api.ai import (
    ai_search,
    ai_status,
    draft_email,
    score_lead,
    summarize_conversation,
)
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models import Activity, Company, Contact, Lead, Opportunity, Team, User
from app.models.activity import ActivityType
from app.models.lead import LeadStatus
from app.models.opportunity import OpportunityStage
from app.models.user import UserRole
from app.schemas.ai import ConversationSummaryRequest, EmailDraftRequest
from app.services.ai_copilot import ask_copilot
from app.services.ai_insights import deal_risk_for_opportunity
from app.services.ai_search import search_records
from app.services.lead_duplicates import duplicate_score
from app.services.local_models import (
    DEAL_RISK_ARTIFACT,
    LEAD_SCORE_ARTIFACT,
    artifact_path,
    local_model_status,
    predict_intent,
)
from app.services.meeting_summary import analyze_call_transcript


def setup_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    team = Team(name="Enterprise")
    other_team = Team(name="SMB")
    db.add_all([team, other_team])
    db.flush()
    manager = User(
        email="manager@example.com",
        full_name="Manager",
        hashed_password=hash_password("managerpass1"),
        role=UserRole.SALES_MANAGER,
        team_id=team.id,
    )
    db.add(manager)
    db.commit()
    db.refresh(manager)
    agent = User(
        email="agent@example.com",
        full_name="Agent",
        hashed_password=hash_password("agentpass1"),
        role=UserRole.SALES_REPRESENTATIVE,
        team_id=team.id,
        manager_id=manager.id,
    )
    outsider = User(
        email="outsider@example.com",
        full_name="Outsider",
        hashed_password=hash_password("outsider1"),
        role=UserRole.SALES_REPRESENTATIVE,
        team_id=other_team.id,
    )
    db.add_all([agent, outsider])
    db.commit()
    for user in (manager, agent, outsider):
        db.refresh(user)
    return db, manager, agent, outsider


def seed_crm(db, agent, outsider):
    now = datetime.utcnow()
    company = Company(name="Sahyadri Textiles", industry="Manufacturing", website="sahyadri.example")
    other_company = Company(name="Other Corp", industry="Logistics")
    db.add_all([company, other_company])
    db.flush()
    lead = Lead(
        first_name="Meera",
        last_name="Iyer",
        email="meera@sahyadri.example",
        phone="+91 98765 43210",
        source="Referral",
        status=LeadStatus.QUALIFIED,
        notes="Public lead note about the textile rollout",
        company_id=company.id,
        owner_id=agent.id,
    )
    outsider_lead = Lead(
        first_name="Secret",
        last_name="Outsider",
        email="secret@other.example",
        source="Web",
        status=LeadStatus.NEW,
        company_id=other_company.id,
        owner_id=outsider.id,
    )
    deal = Opportunity(
        name="Sahyadri rollout",
        amount=250000,
        stage=OpportunityStage.PROPOSAL,
        probability=60,
        expected_close_date=now + timedelta(days=20),
        renewal_date=now + timedelta(days=10),
        company_id=company.id,
        owner_id=agent.id,
    )
    risky = Opportunity(
        name="Stalled renewal",
        amount=100000,
        stage=OpportunityStage.NEGOTIATION,
        probability=20,
        expected_close_date=now - timedelta(days=5),
        tender_due_date=now + timedelta(days=5),
        gross_margin_percent=8,
        updated_at=now - timedelta(days=30),
        company_id=company.id,
        owner_id=agent.id,
    )
    contact = Contact(
        first_name="Meera",
        last_name="Iyer",
        email="meera@sahyadri.example",
        title="Operations Head",
        company_id=company.id,
        owner_id=agent.id,
    )
    db.add_all([lead, outsider_lead, deal, risky, contact])
    db.commit()
    db.refresh(lead)
    db.refresh(deal)
    db.refresh(risky)
    db.refresh(contact)
    private_note = Activity(
        type=ActivityType.NOTE,
        subject="Private board note",
        description="Secret pricing concession should stay author-only",
        visibility="private",
        owner_id=agent.id,
        lead_id=lead.id,
    )
    shared_call = Activity(
        type=ActivityType.CALL,
        subject="Discovery call Sahyadri",
        description="Discussed the rollout timeline",
        visibility="shared",
        owner_id=agent.id,
        lead_id=lead.id,
        opportunity_id=deal.id,
        outcome="Interested",
        next_action="Send the revised proposal",
        interaction_at=now - timedelta(days=1),
    )
    overdue = Activity(
        type=ActivityType.FOLLOW_UP,
        subject="Overdue callback",
        visibility="shared",
        owner_id=agent.id,
        lead_id=lead.id,
        due_at=now - timedelta(days=2),
    )
    upcoming = Activity(
        type=ActivityType.DEMO,
        subject="Upcoming demo",
        visibility="shared",
        owner_id=agent.id,
        opportunity_id=deal.id,
        due_at=now + timedelta(days=2),
    )
    db.add_all([private_note, shared_call, overdue, upcoming])
    db.commit()
    for item in (private_note, shared_call, overdue, upcoming):
        db.refresh(item)
    return {
        "company": company,
        "other_company": other_company,
        "lead": lead,
        "outsider_lead": outsider_lead,
        "deal": deal,
        "risky": risky,
        "contact": contact,
        "private_note": private_note,
        "shared_call": shared_call,
        "overdue": overdue,
        "upcoming": upcoming,
    }


def test_local_model_artifacts_and_text_pipeline():
    models = {item["name"]: item for item in local_model_status()}
    assert models["clarity-copilot-intent"]["available"] is True
    assert models["clarity-lead-score"]["available"] is True
    assert models["clarity-deal-risk"]["available"] is True
    assert models["clarity-local-search"]["available"] is True
    assert models["clarity-copilot-intent"]["version"] == "1.0.0"

    lead_artifact = json.loads(artifact_path(LEAD_SCORE_ARTIFACT).read_text(encoding="utf-8"))
    lead_training = lead_artifact["training"]
    assert lead_training["dataset"].startswith("X Education")
    assert "Leads.csv" in lead_training["source"]
    assert lead_training["samples"] == 9240
    assert lead_training["metrics"]["roc_auc"] >= 0.8
    assert lead_training["metrics"]["cv_roc_auc"] >= 0.8

    deal_artifact = json.loads(artifact_path(DEAL_RISK_ARTIFACT).read_text(encoding="utf-8"))
    deal_training = deal_artifact["training"]
    assert deal_training["dataset"].startswith("SALVIRT")
    assert deal_training["license"] == "CC-BY-4.0"
    assert deal_training["samples"] == 448
    assert deal_training["metrics"]["cv_accuracy"] >= 0.7
    assert deal_training["metrics"]["roc_auc"] >= 0.7

    prediction = predict_intent("Which deals are at risk this quarter?")
    assert prediction is not None
    assert prediction["intent"] == "at_risk_deals"
    assert prediction["provider"] == "clarity-copilot-intent"
    assert prediction["confidence"] > 0.3

    analysis = analyze_call_transcript(
        "The customer said the pricing is too expensive for the current budget. "
        "We will send a revised proposal on Friday. "
        "She is not ready to sign until finance approves the contract."
    )
    assert "expensive" in analysis["summary"].lower()
    assert analysis["objections"]
    assert analysis["next_actions"]
    assert analysis["sentiment"] in {"negative", "neutral"}

    db, manager, agent, _outsider = setup_database()
    status = ai_status(agent)
    assert status.fallback == "rules"
    assert status.external_provider_configured is False
    assert any(model.name == "clarity-copilot-intent" and model.available for model in status.models)
    lead_status = next(model for model in status.models if model.name == "clarity-lead-score")
    assert lead_status.dataset is not None and lead_status.dataset.startswith("X Education")
    assert lead_status.source is not None and "Leads.csv" in lead_status.source
    assert lead_status.samples == 9240
    deal_status = next(model for model in status.models if model.name == "clarity-deal-risk")
    assert deal_status.dataset is not None and deal_status.dataset.startswith("SALVIRT")
    assert deal_status.license == "CC-BY-4.0"
    summary = summarize_conversation(
        ConversationSummaryRequest(
            transcript=(
                "The customer said the price is too expensive and budget is frozen. "
                "We will send a revised quote tomorrow and schedule a follow-up call."
            )
        ),
        agent,
    )
    assert summary.source == "rules"
    assert summary.provider == "clarity-local-nlp"
    assert summary.model_version == "1.0.0"
    assert summary.objections
    assert summary.key_points
    assert summary.next_actions
    assert summary.sentiment in {"negative", "neutral", "positive"}
    db.close()


def test_lead_and_deal_scoring_use_local_model_with_fallback(monkeypatch):
    db, manager, agent, outsider = setup_database()
    now = datetime.utcnow()
    lead = Lead(
        first_name="Ada",
        last_name="Lovelace",
        email="ada@example.com",
        phone="12345",
        source="Referral",
        status=LeadStatus.QUALIFIED,
        owner_id=agent.id,
        created_at=now - timedelta(days=5),
    )
    db.add(lead)
    db.commit()
    db.refresh(lead)

    scored = score_lead(lead.id, db, agent)
    assert scored.source == "rules+model"
    assert scored.provider == "clarity-lead-score"
    assert scored.model_version == "1.0.0"
    assert scored.model_probability is not None
    assert scored.classification == "hot"
    assert any("Local lead model" in reason for reason in scored.reasons)

    monkeypatch.setattr("app.services.ai_insights.score_lead_model", lambda features: None)
    fallback = score_lead(lead.id, db, agent)
    assert fallback.source == "rules"
    assert fallback.provider is None
    assert fallback.model_probability is None
    assert fallback.classification == "hot"

    deal = Opportunity(
        name="Stalled deal",
        amount=250000,
        stage=OpportunityStage.PROPOSAL,
        probability=40,
        owner_id=agent.id,
        expected_close_date=now - timedelta(days=5),
        updated_at=now - timedelta(days=20),
    )
    db.add(deal)
    db.commit()
    db.refresh(deal)
    risky = deal_risk_for_opportunity(db, deal, agent, now=now, with_ai=False)
    assert risky.source == "rules+model"
    assert risky.provider == "clarity-deal-risk"
    assert risky.model_version == "1.0.0"
    assert risky.model_probability is not None
    assert risky.risk_level == "high"
    assert any("Local risk model" in reason for reason in risky.reasons)

    monkeypatch.setattr("app.services.ai_insights.score_deal_risk_model", lambda features: None)
    rules_only = deal_risk_for_opportunity(db, deal, agent, now=now, with_ai=False)
    assert rules_only.source == "rules"
    assert rules_only.provider is None
    assert rules_only.risk_level == "high"

    with pytest.raises(HTTPException) as error:
        score_lead(lead.id, db, outsider)
    assert error.value.status_code == 404
    assert manager.id != agent.id
    db.close()


def test_search_and_copilot_are_scoped_and_hide_private_notes():
    db, manager, agent, outsider = setup_database()
    records = seed_crm(db, agent, outsider)
    now = datetime.utcnow()

    manager_results = search_records(db, manager, "Sahyadri", limit=20)
    assert manager_results.source == "rules"
    assert manager_results.provider == "clarity-local-search"
    assert manager_results.model_version == "1.0.0"
    kinds = {result.kind for result in manager_results.results}
    assert {"lead", "company", "opportunity"}.issubset(kinds)
    assert all("outsider" not in result.title.lower() for result in manager_results.results)

    outsider_results = search_records(db, outsider, "Sahyadri", limit=20)
    assert outsider_results.results == []
    assert all(
        not (result.kind == "lead" and result.title == "Secret Outsider")
        for result in manager_results.results
    )

    # Private notes are visible to their author only, even through search.
    manager_private = ai_search(db, manager, q="concession", limit=20)
    assert all(
        not (result.kind == "activity" and result.id == records["private_note"].id)
        for result in manager_private.results
    )
    agent_private = ai_search(db, agent, q="concession", limit=20)
    assert any(
        result.kind == "activity" and result.id == records["private_note"].id
        for result in agent_private.results
    )

    pipeline = ask_copilot(db, manager, "Show my pipeline", now=now)
    assert pipeline.intent == "pipeline_summary"
    assert pipeline.source == "rules+model"
    assert pipeline.provider == "clarity-copilot-intent"
    assert pipeline.model_version == "1.0.0"
    assert "Sahyadri rollout" in pipeline.answer
    assert any(citation.kind == "opportunity" for citation in pipeline.citations)
    assert "best_search" not in pipeline.engines

    risks = ask_copilot(db, manager, "Which deals are at risk?", now=now)
    assert risks.intent == "at_risk_deals"
    assert "Stalled renewal" in risks.answer
    assert any(citation.id == records["risky"].id for citation in risks.citations)
    assert "Stalled renewal" not in ask_copilot(db, outsider, "Which deals are at risk?", now=now).answer

    search_answer = ask_copilot(db, manager, "Find Sahyadri", now=now)
    assert search_answer.intent == "search_records"
    assert "Sahyadri" in search_answer.answer
    assert search_answer.citations
    assert all(citation.kind != "lead" or citation.label != "Secret Outsider" for citation in search_answer.citations)
    assert "clarity-local-search@1.0.0" in search_answer.engines
    outsider_search = ask_copilot(db, outsider, "Find Sahyadri", now=now)
    assert outsider_search.citations == []
    assert "couldn't find" in outsider_search.answer
    assert "Meera Iyer" not in outsider_search.answer

    lead_summary = ask_copilot(db, manager, "Summarize Meera Iyer", now=now)
    assert lead_summary.intent == "summarize_record"
    assert "Meera Iyer" in lead_summary.answer
    assert "Recommended next step" in lead_summary.answer
    assert "Private board note" not in lead_summary.answer
    assert "Secret pricing" not in lead_summary.answer
    assert any(citation.kind == "lead" and citation.id == records["lead"].id for citation in lead_summary.citations)

    overdue = ask_copilot(db, manager, "What follow-ups are overdue?", now=now)
    assert overdue.intent == "overdue_activities"
    assert "Overdue callback" in overdue.answer
    assert "Upcoming demo" not in overdue.answer
    assert "Overdue callback" not in ask_copilot(db, outsider, "What follow-ups are overdue?", now=now).answer

    upcoming = ask_copilot(db, manager, "What's due this week?", now=now)
    assert upcoming.intent == "upcoming_activities"
    assert "Upcoming demo" in upcoming.answer
    assert "Overdue callback" not in upcoming.answer

    renewals = ask_copilot(db, manager, "Which renewals are due?", now=now)
    assert renewals.intent == "renewals_tenders"
    assert "Renewal" in renewals.answer
    assert "Tender" in renewals.answer
    assert "No renewal or tender dates" in ask_copilot(db, outsider, "Which renewals are due?", now=now).answer

    top = ask_copilot(db, manager, "Who are my hottest leads?", now=now)
    assert top.intent == "top_leads"
    assert "Meera Iyer" in top.answer
    assert any(citation.kind == "lead" and citation.id == records["lead"].id for citation in top.citations)

    changes = ask_copilot(db, manager, "What changed this week?", now=now)
    assert changes.intent == "weekly_changes"
    assert "last 7 days" in changes.answer
    assert changes.citations

    help_answer = ask_copilot(db, manager, "What can you do?", now=now)
    assert help_answer.intent == "help"
    assert "Clarity Copilot" in help_answer.answer
    assert "private" in help_answer.answer.lower()
    assert help_answer.suggested_questions
    db.close()


def test_email_draft_uses_scoped_context_and_falls_back(monkeypatch):
    db, manager, agent, outsider = setup_database()
    records = seed_crm(db, agent, outsider)
    monkeypatch.setattr("app.api.ai.generate_json", lambda *args, **kwargs: (None, None))

    payload = EmailDraftRequest(
        recipient_name="Meera",
        purpose="the Sahyadri rollout proposal",
        sender_name="Agent",
        lead_id=records["lead"].id,
        opportunity_id=records["deal"].id,
        intent="proposal",
    )
    drafted = draft_email(payload, agent, db)
    assert drafted.source == "rules+context"
    assert drafted.provider == "clarity-context-draft"
    assert drafted.model_version == "1.0.0"
    assert drafted.subject.startswith("Proposal:")
    assert "Meera Iyer" in drafted.body
    assert "Sahyadri Textiles" in drafted.body
    assert "Sahyadri rollout" in drafted.body
    assert "Send the revised proposal" in drafted.body
    assert {"lead", "opportunity", "deal_stage"}.issubset(set(drafted.context_used))

    with pytest.raises(HTTPException) as error:
        draft_email(payload, outsider, db)
    assert error.value.status_code == 404

    # The direct-call compatibility path (no injected Session) still works.
    plain = draft_email(
        EmailDraftRequest(recipient_name="Ada", purpose="the proposal", sender_name="Jordan"),
        None,
    )
    assert plain.subject.startswith("Following up")
    assert "Ada" in plain.body
    db.close()


def test_copilot_and_search_fall_back_to_rules_without_local_models(monkeypatch):
    db, manager, agent, outsider = setup_database()
    seed_crm(db, agent, outsider)
    monkeypatch.setattr("app.services.ai_copilot.predict_intent", lambda _question: None)

    answered = ask_copilot(db, manager, "Show my pipeline", now=datetime.utcnow())
    assert answered.intent == "pipeline_summary"
    assert answered.source == "rules"
    assert answered.provider == "clarity-rules-copilot"
    assert answered.model_version == "1.0.0"
    assert "clarity-rules-copilot@1.0.0" in answered.engines

    # Search stays usable even when an optional embedding backend errors out.
    monkeypatch.setattr("app.services.ai_search.embedding_status", lambda: {"available": False})
    results = search_records(db, manager, "Sahyadri", limit=5)
    assert results.results
    assert results.provider == "clarity-local-search"
    assert results.source == "rules"
    db.close()


def test_duplicate_similarity_recognises_typos_and_phone_suffixes():
    target = Lead(first_name="Ada", last_name="Lovelace", email="ada@example.com", phone="+1 987 654 3210")
    candidate = Lead(first_name="Ada", last_name="Lovelase", email="ada@exmple.com", phone="654-3210")
    score, reasons = duplicate_score(target, candidate)
    assert score >= 35
    assert any("similar" in reason.lower() for reason in reasons)
    assert any("last 7 digits" in reason.lower() for reason in reasons)
