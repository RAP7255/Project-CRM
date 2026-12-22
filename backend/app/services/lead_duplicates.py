"""Find and merge duplicate leads without losing activity history.

Detection is conservative and explainable: a duplicate needs at least one
strong signal such as a matching email, phone number, or full name. The merge
keeps the chosen lead, moves its duplicate's activities across, fills any empty
fields, and archives the duplicate instead of deleting it.
"""

from __future__ import annotations

import re
from datetime import datetime
from difflib import SequenceMatcher

from sqlalchemy.orm import Session

from app.core.access import apply_owner_scope
from app.models.activity import Activity
from app.models.lead import Lead
from app.models.user import User
from app.schemas.lead import DuplicateLead

MERGE_FIELDS = ("email", "phone", "source", "company_id")
PHONE_DIGITS = re.compile(r"\D+")


def normalize_email(value: str | None) -> str | None:
    if not value:
        return None
    return value.strip().casefold() or None


def normalize_phone(value: str | None) -> str | None:
    if not value:
        return None
    digits = PHONE_DIGITS.sub("", value)
    if not digits:
        return None
    return digits[-10:] if len(digits) >= 10 else digits


def normalize_name(value: str | None) -> str:
    if not value:
        return ""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", value.lower())
    return " ".join(cleaned.split())


def _similarity(left: str, right: str) -> float:
    if not left or not right:
        return 0.0
    return SequenceMatcher(None, left, right).ratio()


def duplicate_score(target: Lead, candidate: Lead) -> tuple[int, list[str]]:
    reasons: list[str] = []
    score = 0

    target_email = normalize_email(target.email)
    candidate_email = normalize_email(candidate.email)
    if target_email and target_email == candidate_email:
        score += 70
        reasons.append("Same email address")
    elif target_email and candidate_email:
        email_similarity = _similarity(target_email, candidate_email)
        same_domain = target_email.rsplit("@", 1)[-1] == candidate_email.rsplit("@", 1)[-1]
        if email_similarity >= 0.9 or (same_domain and email_similarity >= 0.78):
            score += 20
            reasons.append("Email addresses are very similar")

    target_phone = normalize_phone(target.phone)
    candidate_phone = normalize_phone(candidate.phone)
    if target_phone and target_phone == candidate_phone:
        score += 60
        reasons.append("Same phone number")
    elif (
        target_phone
        and candidate_phone
        and len(target_phone) >= 7
        and len(candidate_phone) >= 7
        and target_phone[-7:] == candidate_phone[-7:]
    ):
        score += 25
        reasons.append("Phone numbers share the same last 7 digits")

    target_first = normalize_name(target.first_name)
    target_last = normalize_name(target.last_name)
    candidate_first = normalize_name(candidate.first_name)
    candidate_last = normalize_name(candidate.last_name)
    same_first = target_first == candidate_first
    same_last = target_last == candidate_last
    if same_first and same_last:
        score += 35
        reasons.append("Same first and last name")
    else:
        target_full = normalize_name(f"{target.first_name} {target.last_name}")
        candidate_full = normalize_name(f"{candidate.first_name} {candidate.last_name}")
        name_similarity = _similarity(target_full, candidate_full)
        if name_similarity >= 0.86:
            score += 20
            reasons.append("Names are very similar")
        elif (same_last and target_last) or (same_first and target_first):
            if _similarity(target_first, candidate_first) >= 0.7 or _similarity(target_last, candidate_last) >= 0.7:
                score += 12
                reasons.append("Names are partly similar")

    if target.company_id and target.company_id == candidate.company_id:
        score += 15
        reasons.append("Same company")

    return min(score, 100), reasons


def confidence_for(score: int) -> str:
    if score >= 85:
        return "high"
    if score >= 55:
        return "medium"
    return "low"


def find_duplicate_leads(
    db: Session,
    target: Lead,
    user: User,
    *,
    limit: int = 8,
) -> list[DuplicateLead]:
    query = apply_owner_scope(
        db.query(Lead).filter(Lead.is_archived.is_(False), Lead.id != target.id),
        Lead.owner_id,
        db,
        user,
    )
    candidates = query.order_by(Lead.updated_at.desc()).limit(1000).all()
    owner_ids = {candidate.owner_id for candidate in candidates if candidate.owner_id}
    owner_names = {
        row[0]: row[1]
        for row in db.query(User.id, User.full_name).filter(User.id.in_(owner_ids)).all()
    } if owner_ids else {}

    matches: list[DuplicateLead] = []
    for candidate in candidates:
        score, reasons = duplicate_score(target, candidate)
        if score < 35 or not reasons:
            continue
        matches.append(
            DuplicateLead(
                id=candidate.id,
                first_name=candidate.first_name,
                last_name=candidate.last_name,
                email=candidate.email,
                phone=candidate.phone,
                source=candidate.source,
                status=candidate.status,
                company_id=candidate.company_id,
                owner_id=candidate.owner_id,
                owner_name=owner_names.get(candidate.owner_id),
                score=score,
                confidence=confidence_for(score),
                reasons=reasons,
                created_at=candidate.created_at,
                updated_at=candidate.updated_at,
            )
        )

    matches.sort(key=lambda item: (-item.score, item.updated_at), reverse=False)
    return matches[:limit]


def merge_leads(
    db: Session,
    target: Lead,
    duplicates: list[Lead],
    *,
    now: datetime | None = None,
) -> tuple[int, int]:
    now = now or datetime.utcnow()
    moved_activity_count = 0
    archived_count = 0

    for duplicate in duplicates:
        moved_activity_count += (
            db.query(Activity)
            .filter(Activity.lead_id == duplicate.id)
            .update({Activity.lead_id: target.id}, synchronize_session=False)
        )

        for field in MERGE_FIELDS:
            if not getattr(target, field) and getattr(duplicate, field):
                setattr(target, field, getattr(duplicate, field))

        if duplicate.notes:
            if not target.notes:
                target.notes = duplicate.notes
            elif duplicate.notes not in target.notes:
                target.notes = (
                    f"{target.notes.rstrip()}\n\n"
                    f"Merged from {duplicate.first_name} {duplicate.last_name}:\n"
                    f"{duplicate.notes.strip()}"
                )

        duplicate.is_archived = True
        archived_count += 1

    target.updated_at = now
    db.flush()
    return moved_activity_count, archived_count
