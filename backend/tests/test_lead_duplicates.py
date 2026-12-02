import os
from datetime import datetime, timedelta

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from fastapi import HTTPException

from app.api.leads import get_lead_duplicates, merge_lead
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models import Activity, Company, Lead, Team, User
from app.models.activity import ActivityType
from app.models.lead import LeadStatus
from app.models.user import UserRole
from app.schemas.lead import LeadMergeRequest
from app.services.lead_duplicates import find_duplicate_leads, merge_leads, normalize_phone


def setup_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    team = Team(name="Enterprise")
    db.add(team)
    db.flush()
    company = Company(name="Analytical Engines")
    db.add(company)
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
    )
    db.add_all([agent, outsider])
    db.commit()
    for user in (manager, agent, outsider):
        db.refresh(user)
    return db, company, manager, agent, outsider


def create_leads(db, company, agent, outsider):
    now = datetime.utcnow()
    target = Lead(
        first_name="Ada",
        last_name="Lovelace",
        email="Ada@Example.com",
        phone="+91 98765 43210",
        status=LeadStatus.CONTACTED,
        notes="Original note",
        company_id=company.id,
        owner_id=agent.id,
        created_at=now - timedelta(days=4),
        updated_at=now - timedelta(days=4),
    )
    same_email = Lead(
        first_name="Ada",
        last_name="Lovelace",
        email="ada@example.com",
        status=LeadStatus.NEW,
        notes="Met at the conference",
        company_id=company.id,
        owner_id=agent.id,
        created_at=now - timedelta(days=3),
        updated_at=now - timedelta(days=3),
    )
    same_phone = Lead(
        first_name="Augusta",
        last_name="King",
        phone="9876543210",
        status=LeadStatus.NEW,
        company_id=company.id,
        owner_id=agent.id,
        created_at=now - timedelta(days=2),
        updated_at=now - timedelta(days=2),
    )
    same_name = Lead(
        first_name="Ada",
        last_name="Lovelace",
        status=LeadStatus.NEW,
        company_id=company.id,
        owner_id=agent.id,
        created_at=now - timedelta(days=1),
        updated_at=now - timedelta(days=1),
    )
    outsider_lead = Lead(
        first_name="Ada",
        last_name="Lovelace",
        email="ada@example.com",
        status=LeadStatus.NEW,
        owner_id=outsider.id,
    )
    archived_lead = Lead(
        first_name="Ada",
        last_name="Lovelace",
        email="ada@example.com",
        status=LeadStatus.NEW,
        owner_id=agent.id,
        is_archived=True,
    )
    db.add_all([target, same_email, same_phone, same_name, outsider_lead, archived_lead])
    db.commit()
    for lead in (target, same_email, same_phone, same_name, outsider_lead, archived_lead):
        db.refresh(lead)
    return target, same_email, same_phone, same_name, outsider_lead, archived_lead


def test_duplicate_detection_is_scoped_and_explains_matches():
    db, company, manager, agent, outsider = setup_database()
    target, same_email, same_phone, same_name, outsider_lead, archived_lead = create_leads(db, company, agent, outsider)

    assert normalize_phone("+91 98765 43210") == "9876543210"
    matches = find_duplicate_leads(db, target, agent)
    ids = {match.id for match in matches}

    assert same_email.id in ids
    assert same_phone.id in ids
    assert same_name.id in ids
    assert outsider_lead.id not in ids
    assert archived_lead.id not in ids
    assert matches[0].id == same_email.id
    assert matches[0].confidence == "high"
    assert any("email" in reason.lower() for reason in matches[0].reasons)

    manager_matches = find_duplicate_leads(db, target, manager)
    assert same_email.id in {match.id for match in manager_matches}
    assert outsider_lead.id not in {match.id for match in manager_matches}

    listed = get_lead_duplicates(target.id, db, agent)
    assert listed.checked_lead_id == target.id
    assert {item.id for item in listed.items} == ids

    with pytest.raises(HTTPException) as error:
        get_lead_duplicates(target.id, db, outsider)
    assert error.value.status_code == 404
    db.close()


def test_merge_moves_activities_and_archives_duplicates_safely():
    db, company, manager, agent, outsider = setup_database()
    target, same_email, same_phone, same_name, outsider_lead, archived_lead = create_leads(db, company, agent, outsider)
    target.source = None
    same_email.source = "Referral"
    db.add_all(
        [
            Activity(type=ActivityType.CALL, subject="First call", owner_id=agent.id, lead_id=same_email.id),
            Activity(type=ActivityType.NOTE, subject="Discovery note", owner_id=agent.id, lead_id=same_email.id),
        ]
    )
    db.commit()

    moved, archived = merge_leads(db, target, [same_email, same_phone])
    db.commit()
    db.refresh(target)
    db.refresh(same_email)
    db.refresh(same_phone)

    assert moved == 2
    assert archived == 2
    assert same_email.is_archived is True
    assert same_phone.is_archived is True
    assert target.source == "Referral"
    assert "Met at the conference" in (target.notes or "")
    assert db.query(Activity).filter(Activity.lead_id == target.id).count() == 2

    response = merge_lead(
        target.id,
        LeadMergeRequest(duplicate_ids=[same_name.id]),
        db,
        agent,
        None,
    )
    assert response.target.id == target.id
    assert response.merged_ids == [same_name.id]
    assert response.archived_count == 1
    db.refresh(same_name)
    assert same_name.is_archived is True

    with pytest.raises(HTTPException) as self_merge:
        merge_lead(target.id, LeadMergeRequest(duplicate_ids=[target.id]), db, agent, None)
    assert self_merge.value.status_code == 422

    with pytest.raises(HTTPException) as inaccessible:
        merge_lead(target.id, LeadMergeRequest(duplicate_ids=[target.id + 1000]), db, outsider, None)
    assert inaccessible.value.status_code == 404
    db.close()
