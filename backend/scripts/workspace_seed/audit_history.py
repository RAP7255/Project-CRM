"""Seed audit history and active device sessions for the new workspace."""

from __future__ import annotations

import hashlib
import json
import random
import uuid
from collections import defaultdict
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.models.chat import ConversationMember, Message, UserChatKey, UserChatKeyBackup
from app.models.lead import LeadStatus
from app.models.session import UserSession
from app.models.user import User, UserRole

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_6_1) AppleWebKit/537.36 Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/129.0.0.0 Safari/537.36",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1",
]
OFFICE_IPS = ["103.54.12.88", "49.36.180.42", "106.51.72.19", "115.99.204.61", "136.232.18.77"]


def _request_id(rng: random.Random) -> str:
    return uuid.UUID(int=rng.getrandbits(128)).hex[:24]


def provision_sessions(db: Session, context: dict[str, Any], rng: random.Random) -> list[UserSession]:
    now = context["now"]
    users: dict[str, User] = context["users"]
    sessions: list[UserSession] = []

    for index, (slug, user) in enumerate(users.items()):
        last_login = now - timedelta(hours=2 + index * 2.7, minutes=index * 7 % 55)
        user.last_login_at = last_login

        devices = 2 if slug in {
            "anish_sontakke",
            "ritesh_deshpande",
            "karan_khabale",
            "prachi_kumbhar",
            "omkar_bagade",
            "audumbar_sawant",
        } else 1
        for device_index in range(devices):
            created_at = last_login - timedelta(hours=device_index * 26, minutes=device_index * 9)
            token_hash = hashlib.sha256(
                f"clarity-workspace-session:{user.email}:{device_index}:{user.employee_id}".encode()
            ).hexdigest()
            session = UserSession(
                user_id=user.id,
                token_hash=token_hash,
                user_agent=USER_AGENTS[(index + device_index) % len(USER_AGENTS)],
                ip_address=OFFICE_IPS[(index + device_index) % len(OFFICE_IPS)],
                created_at=created_at,
                last_used_at=min(last_login - timedelta(minutes=device_index * 3), now - timedelta(minutes=5)),
                expires_at=created_at + timedelta(days=30),
                revoked_at=None,
            )
            db.add(session)
            db.flush()
            sessions.append(session)

    # One revoked device session so oversight can review inactive sessions too.
    target = users["saish_patil"]
    revoked_created = now - timedelta(days=4, hours=2)
    revoked = UserSession(
        user_id=target.id,
        token_hash=hashlib.sha256(f"clarity-workspace-session:{target.email}:revoked".encode()).hexdigest(),
        user_agent=USER_AGENTS[2],
        ip_address=OFFICE_IPS[3],
        created_at=revoked_created,
        last_used_at=revoked_created + timedelta(hours=3),
        expires_at=revoked_created + timedelta(days=30),
        revoked_at=revoked_created + timedelta(hours=4),
    )
    db.add(revoked)
    db.flush()
    sessions.append(revoked)
    context["sessions"] = sessions
    context["revoked_session"] = revoked
    context["user_sessions"] = defaultdict(list)
    for session in sessions:
        context["user_sessions"][session.user_id].append(session)
    return sessions


def provision_audit_history(
    db: Session, context: dict[str, Any], rng: random.Random
) -> list[AuditLog]:
    now = context["now"]
    users: dict[str, User] = context["users"]
    wait_users = list(users.values())
    user_by_id = {user.id: user for user in wait_users}
    sessions_by_user = context["user_sessions"]
    manager_by_team = {
        context["teams"]["enterprise"].id: users["ritesh_deshpande"],
        context["teams"]["digital"].id: users["karan_khabale"],
    }
    logs: list[AuditLog] = []

    def add(
        *,
        action: str,
        entity_type: str,
        entity_id: int | None = None,
        actor: User | None = None,
        details: dict[str, Any] | None = None,
        changes: dict[str, Any] | None = None,
        created_at,
        success: bool = True,
        ip_address: str | None = None,
        request_id: str | None = None,
    ) -> None:
        logs.append(
            AuditLog(
                actor_id=actor.id if actor else None,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                details=details or {},
                changes=changes,
                request_id=request_id or _request_id(rng),
                ip_address=ip_address or rng.choice(OFFICE_IPS),
                success=success,
                created_at=created_at,
            )
        )

    # Sign-in history for every account, including a few failed attempts.
    for index, (slug, user) in enumerate(users.items()):
        active_sessions = [s for s in sessions_by_user[user.id] if s.revoked_at is None]
        primary_session = active_sessions[0]
        last_login = user.last_login_at or (now - timedelta(hours=3))
        for attempt in range(4):
            login_at = last_login - timedelta(hours=attempt * 22 + (index % 4))
            session_for_event = primary_session if attempt == 0 else active_sessions[-1]
            add(
                action="auth.login",
                entity_type="user",
                entity_id=user.id,
                actor=user,
                details={"email": user.email, "session_id": session_for_event.id},
                created_at=login_at,
                ip_address=session_for_event.ip_address,
            )
        add(
            action="auth.token_refreshed",
            entity_type="user",
            entity_id=user.id,
            actor=user,
            details={"session_id": primary_session.id},
            created_at=last_login + timedelta(minutes=25),
            ip_address=primary_session.ip_address,
        )

    failed_specs = [
        ("prachi_kumbhar", 26),
        ("soham_mane", 51),
        ("saish_patil", 74),
        ("omkar_jadhav", 98),
        ("shivraj_patil", 121),
        ("karan_khabale", 143),
        (None, 30),
        (None, 86),
    ]
    for slug, hours_ago in failed_specs:
        target = users.get(slug) if slug else None
        email = target.email if target else "nisha.pawar@clarity.com"
        add(
            action="auth.login",
            entity_type="user",
            entity_id=target.id if target else None,
            actor=target,
            details={"email": email, "reason": "invalid_credentials"},
            created_at=now - timedelta(hours=hours_ago),
            success=False,
        )

    # Account provisioning and team assignments performed by the IT admins.
    nexus = users["nexus"]
    rajvardhan = users["rajvardhan_pilankar"]
    swroop = users["swroop_waydende"]
    for index, (slug, user) in enumerate(users.items()):
        if slug == "nexus":
            continue
        admin = (nexus, rajvardhan, swroop)[index % 3]
        add(
            action="user.created",
            entity_type="user",
            entity_id=user.id,
            actor=admin,
            details={
                "email": user.email,
                "full_name": user.full_name,
                "role": user.role,
                "employee_id": user.employee_id,
                "job_title": user.job_title,
            },
            changes={"role": user.role, "team_id": user.team_id},
            created_at=user.created_at + timedelta(hours=1),
        )
        if user.team_id is not None:
            add(
                action="user.updated",
                entity_type="user",
                entity_id=user.id,
                actor=nexus if index % 2 == 0 else rajvardhan,
                details={"email": user.email, "employee_id": user.employee_id},
                changes={
                    "team_id": user.team_id,
                    "manager_id": user.manager_id,
                    "territory_id": user.territory_id,
                },
                created_at=user.created_at + timedelta(days=1, hours=2),
            )

    for key, team in context["teams"].items():
        territory = context["territories"][key]
        manager = users["ritesh_deshpande" if key == "enterprise" else "karan_khabale"]
        add(
            action="team.created",
            entity_type="team",
            entity_id=team.id,
            actor=nexus,
            details={"name": team.name, "department": team.department, "manager_id": manager.id},
            created_at=team.created_at,
        )
        add(
            action="territory.created",
            entity_type="territory",
            entity_id=territory.id,
            actor=rajvardhan,
            details={"name": territory.name, "region": territory.region},
            created_at=territory.created_at + timedelta(minutes=8),
        )
        add(
            action="team.updated",
            entity_type="team",
            entity_id=team.id,
            actor=nexus,
            details={"name": team.name, "manager_id": manager.id},
            changes={"is_active": True},
            created_at=team.updated_at,
        )

    # Record assignments for leads, contacts, and opportunities.
    for lead in context["leads"].values():
        owner = user_by_id[lead.owner_id]
        manager = manager_by_team.get(owner.team_id, nexus)
        add(
            action="record.assigned",
            entity_type="lead",
            entity_id=lead.id,
            actor=manager,
            details={"owner_id": owner.id, "owner_name": owner.full_name},
            created_at=lead.created_at + timedelta(minutes=6),
        )
        if lead.status == LeadStatus.CONVERTED:
            add(
                action="record.converted",
                entity_type="lead",
                entity_id=lead.id,
                actor=owner,
                details={
                    "converted_to": "opportunity",
                    "source": lead.source,
                    "company_id": lead.company_id,
                },
                created_at=lead.updated_at,
            )
    for items in context["contacts"].values():
        for contact in items:
            owner = user_by_id[contact.owner_id]
            manager = manager_by_team.get(owner.team_id, nexus)
            add(
                action="record.assigned",
                entity_type="contact",
                entity_id=contact.id,
                actor=manager,
                details={"owner_id": owner.id, "owner_name": owner.full_name},
                created_at=contact.created_at + timedelta(minutes=4),
            )
    for opportunity in context["opportunities"]:
        owner = user_by_id[opportunity.owner_id]
        manager = manager_by_team.get(owner.team_id, nexus)
        add(
            action="record.assigned",
            entity_type="opportunity",
            entity_id=opportunity.id,
            actor=manager,
            details={"owner_id": owner.id, "owner_name": owner.full_name, "stage": opportunity.stage.value},
            created_at=opportunity.created_at + timedelta(minutes=8),
        )
        if opportunity.stage.value in {"won", "lost"}:
            add(
                action="record.updated",
                entity_type="opportunity",
                entity_id=opportunity.id,
                actor=owner,
                details={
                    "name": opportunity.name,
                    "stage": opportunity.stage.value,
                    "amount": float(opportunity.amount or 0),
                },
                changes={"stage": opportunity.stage.value, "probability": opportunity.probability},
                created_at=opportunity.updated_at,
            )

    # Attachments and chat setup.
    for attachment in context.get("attachments", []):
        uploader = user_by_id[attachment.uploaded_by_id]
        add(
            action="attachment.uploaded",
            entity_type="activity",
            entity_id=attachment.activity_id,
            actor=uploader,
            details={"filename": attachment.original_name, "size": attachment.size_bytes},
            created_at=attachment.created_at,
        )

    for user in wait_users:
        key = db.get(UserChatKey, user.id)
        if key is not None:
            add(
                action="chat.key_registered",
                entity_type="user",
                entity_id=user.id,
                actor=user,
                details={"employee_id": user.employee_id, "key_version": key.key_version},
                created_at=key.created_at,
            )
        backup = db.get(UserChatKeyBackup, user.id)
        if backup is not None:
            add(
                action="chat.key_backup_saved",
                entity_type="user",
                entity_id=user.id,
                actor=user,
                details={"kdf_iterations": backup.kdf_iterations},
                created_at=backup.updated_at,
            )

    for conversation in context.get("conversations", []):
        creator = user_by_id[conversation.created_by_id]
        member_count = (
            db.query(ConversationMember)
            .filter(ConversationMember.conversation_id == conversation.id)
            .count()
        )
        add(
            action="chat.conversation_created",
            entity_type="conversation",
            entity_id=conversation.id,
            actor=creator,
            details={"type": conversation.type, "name": conversation.name, "participants": member_count},
            created_at=conversation.created_at,
        )

    messages = (
        db.query(Message, User)
        .join(User, User.id == Message.sender_id)
        .order_by(Message.id)
        .all()
    )
    for message, sender in messages:
        add(
            action="chat.message_sent",
            entity_type="conversation",
            entity_id=message.conversation_id,
            actor=sender,
            details={
                "message_id": message.id,
                "employee_id": sender.employee_id,
                "ciphertext_bytes": len(message.ciphertext),
            },
            created_at=message.created_at,
        )

    # Reports and exports.
    for report in context.get("reports", []):
        creator = user_by_id[report.created_by_id]
        payload = json.loads(report.payload)
        add(
            action="report.generated",
            entity_type="report",
            entity_id=report.id,
            actor=creator,
            details={
                "period": report.period,
                "title": report.title,
                "filters": payload.get("scope", {}).get("filters", {}),
            },
            created_at=report.created_at,
        )

    for report in context.get("reports", [])[:2]:
        creator = user_by_id[report.created_by_id]
        add(
            action="report.exported",
            entity_type="report",
            entity_id=report.id,
            actor=creator,
            details={"format": "csv", "period": report.period, "rows": 36},
            created_at=report.created_at + timedelta(minutes=22),
        )

    for slug in ("prachi_kumbhar", "audumbar_sawant"):
        agent = users[slug]
        add(
            action="data.exported",
            entity_type="lead",
            actor=agent,
            details={"format": "csv", "rows": 3, "owner_id": agent.id},
            created_at=now - timedelta(days=1, hours=2),
        )

    # Sales Director oversight activity.
    director = users["anish_sontakke"]
    revoked = context.get("revoked_session")
    if revoked is not None:
        add(
            action="oversight.session_revoked",
            entity_type="session",
            entity_id=revoked.id,
            actor=director,
            details={"user_id": revoked.user_id},
            created_at=revoked.revoked_at,
            ip_address=OFFICE_IPS[0],
        )
    for session in context.get("sessions", []):
        if session.revoked_at is not None:
            continue
        if user_by_id[session.user_id].role == UserRole.SALES_REPRESENTATIVE and rng.random() < 0.18:
            add(
                action="session.revoked",
                entity_type="session",
                entity_id=session.id,
                actor=director,
                details={"user_id": session.user_id, "source": "device review"},
                created_at=now - timedelta(days=2, hours=4),
            )

    # One service-level reminder record for a pending follow-up.
    pending = next(
        activity
        for activity in context.get("activities", [])
        if not activity.is_completed and activity.due_at and activity.due_at > now
    )
    add(
        action="reminder.created",
        entity_type="activity",
        entity_id=pending.id,
        actor=user_by_id[pending.owner_id],
        details={"subject": pending.subject, "due_at": pending.due_at.isoformat()},
        created_at=now - timedelta(days=1, hours=1),
    )

    for entry in logs:
        db.add(entry)
    db.flush()
    context["audit_logs"] = logs
    return logs
