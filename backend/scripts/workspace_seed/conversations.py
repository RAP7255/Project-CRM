"""Seed end-to-end encrypted direct and group conversations.

The server stores only ciphertext. Each user gets an RSA key pair whose private
key is encrypted with a browser-derived user key, plus a passphrase-wrapped chat
secret backup so the seeded conversations can be restored in a fresh browser.
"""

from __future__ import annotations

import base64
import hashlib
import os
from datetime import datetime, timedelta
from typing import Any

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from sqlalchemy.orm import Session

from app.models.chat import (
    Conversation,
    ConversationKey,
    ConversationMember,
    Message,
    MessageRead,
    MessageStatus,
    UserChatKey,
    UserChatKeyBackup,
)
from app.models.user import User

CHAT_BACKUP_PASSPHRASE = os.getenv("SEED_CHAT_BACKUP_PASSPHRASE", "ClarityChat!2026")
CHAT_BACKUP_ITERATIONS = 600_000
OAEP = padding.OAEP(
    mgf=padding.MGF1(algorithm=hashes.SHA256()),
    algorithm=hashes.SHA256(),
    label=None,
)
INFO = b"clarity-crm-chat-user-v1"


def _b64e(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _b64d(value: str) -> bytes:
    return base64.b64decode(value)


def seeded_chat_secret(email: str, employee_id: str) -> str:
    digest = hashlib.sha256(f"clarity-crm-chat-seed-v1:{email}:{employee_id}".encode()).digest()
    return _b64e(digest)


def derive_chat_user_key(secret: str, employee_id: str, salt_b64: str) -> bytes:
    material = f"{employee_id}:{secret}".encode("utf-8")
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_b64d(salt_b64),
        info=INFO,
    ).derive(material)


DIRECT_SPECS: list[dict[str, Any]] = [
    {
        "key": "anish_ritesh",
        "members": ["anish_sontakke", "ritesh_deshpande"],
        "created_by": "anish_sontakke",
        "unread_for": ["anish_sontakke"],
        "messages": [
            ("anish_sontakke", "Ritesh, please review the Enterprise forecast before the Monday pipeline call. Sahyadri and Deccan need clear next steps.", 74),
            ("ritesh_deshpande", "I have updated both deals. Sahyadri is on track, and I am sending Deccan the revised margin sheet this evening.", 71),
            ("anish_sontakke", "Good. Keep the Deccan negotiation focused on delivery milestones rather than a flat discount.", 68),
            ("ritesh_deshpande", "Understood. I will share the margin sheet after the account review and flag any risk to the forecast.", 3),
        ],
    },
    {
        "key": "anish_karan",
        "members": ["anish_sontakke", "karan_khabale"],
        "created_by": "anish_sontakke",
        "unread_for": ["anish_sontakke"],
        "messages": [
            ("anish_sontakke", "Karan, the quarterly report shows a strong cloud pipeline. Can you confirm the renewal dates for Telangana Fintech and Meenakshi Automotive?", 70),
            ("karan_khabale", "Telangana Fintech renews in three weeks and Meenakshi is due in under two months. Both account owners have the notices.", 66),
            ("anish_sontakke", "Please make sure the Telangana team has the true-up quantities ready before the renewal call.", 62),
            ("karan_khabale", "Done. Omkar and I will review the Telangana quantities tomorrow morning.", 5),
        ],
    },
    {
        "key": "ritesh_prachi",
        "members": ["ritesh_deshpande", "prachi_kumbhar"],
        "created_by": "ritesh_deshpande",
        "unread_for": ["prachi_kumbhar"],
        "messages": [
            ("prachi_kumbhar", "Ritesh, the Sahyadri security team asked for the key isolation note. I have shared the architecture summary and offered a review call.", 30),
            ("ritesh_deshpande", "Share the review call invite with me as well. I want to hear their objections directly.", 28),
            ("prachi_kumbhar", "Will do. I will also add the revised implementation phases to the opportunity.", 26),
            ("ritesh_deshpande", "Thanks. Keep the Girishwar proposal separate and confirm their tender document deadline.", 4),
        ],
    },
    {
        "key": "ritesh_aryan",
        "members": ["ritesh_deshpande", "aryan_nikam"],
        "created_by": "ritesh_deshpande",
        "unread_for": ["ritesh_deshpande"],
        "messages": [
            ("aryan_nikam", "Ritesh, Deccan wants the pilot validation plan before they move to negotiation. I am preparing the line-three schedule.", 22),
            ("ritesh_deshpande", "Include the rollback approach and the acceptance checks. Operations will ask about production disruption.", 20),
            ("aryan_nikam", "I have added both. The revised proposal will be ready for your review tomorrow.", 5),
        ],
    },
    {
        "key": "karan_omkar_bagade",
        "members": ["karan_khabale", "omkar_bagade"],
        "created_by": "karan_khabale",
        "unread_for": ["omkar_bagade"],
        "messages": [
            ("omkar_bagade", "Karan, Cauvery asked for a short readout on the FinOps guardrails. I have scheduled it for Thursday.", 34),
            ("karan_khabale", "Good. Also check whether Coromandel is ready to move from qualification. It has been quiet for a while.", 32),
            ("omkar_bagade", "Coromandel is waiting on their quality team. I will set a follow-up with the regulatory operations lead.", 29),
            ("karan_khabale", "Great. Add the compliance validation milestones to the blueprint.", 7),
        ],
    },
    {
        "key": "karan_audumbar",
        "members": ["karan_khabale", "audumbar_sawant"],
        "created_by": "karan_khabale",
        "unread_for": ["karan_khabale"],
        "messages": [
            ("audumbar_sawant", "Karan, Godavari Power shared the tender requirements list. One item asks for passive monitoring references in utilities.", 46),
            ("karan_khabale", "Send me the list. I will review the compliance section before we submit.", 44),
            ("audumbar_sawant", "I have updated the opportunity notes and booked a review for tomorrow.", 2),
        ],
    },
    {
        "key": "karan_saish",
        "members": ["karan_khabale", "saish_patil"],
        "created_by": "karan_khabale",
        "unread_for": ["saish_patil"],
        "messages": [
            ("karan_khabale", "Saish, Chettinad wants a module-wise phasing plan. Please include the weaving pilot and the processing rollout milestones.", 27),
            ("saish_patil", "I will send the revised plan today and set up a call with their ERP programme lead.", 24),
            ("karan_khabale", "Include the customer responsibilities as well so there are no surprises during contracting.", 6),
        ],
    },
    {
        "key": "ritesh_tanvi",
        "members": ["ritesh_deshpande", "tanvi_patil"],
        "created_by": "ritesh_deshpande",
        "unread_for": ["ritesh_deshpande"],
        "messages": [
            ("tanvi_patil", "Ritesh, Aster's clinical informatics review is set for Friday. They want a validation checklist before the portal rollout.", 50),
            ("ritesh_deshpande", "Share the checklist with me once it is ready. I will join the review if clinical governance raises concerns.", 48),
            ("tanvi_patil", "The checklist is ready. I have also shared the imaging archive scope with their data team.", 3),
        ],
    },
    {
        "key": "ritesh_soham",
        "members": ["ritesh_deshpande", "soham_mane"],
        "created_by": "ritesh_deshpande",
        "unread_for": ["soham_mane"],
        "messages": [
            ("soham_mane", "Ritesh, Konkan Logistics confirmed the tender due date. I am finalising the compliance matrix with the bid team.", 40),
            ("ritesh_deshpande", "Check the OEM authorisation letter and the port reference case studies. Those are usually scored heavily.", 39),
            ("soham_mane", "Both are included. I will send the draft bid for your review on Tuesday.", 6),
        ],
    },
    {
        "key": "karan_omkar_jadhav",
        "members": ["karan_khabale", "omkar_jadhav"],
        "created_by": "karan_khabale",
        "unread_for": ["karan_khabale"],
        "messages": [
            ("omkar_jadhav", "Karan, Krishna Delta pushed back on the application managed services margin. Procurement wants a 12 percent discount.", 18),
            ("karan_khabale", "Hold at the current price for now. Offer a phased service ramp instead of a flat discount.", 16),
            ("omkar_jadhav", "I will propose the phased ramp on the next call and keep the target margin intact.", 2),
        ],
    },
]

GROUP_SPECS: list[dict[str, Any]] = [
    {
        "key": "enterprise_team",
        "name": "Enterprise Solutions Team",
        "members": [
            "ritesh_deshpande",
            "prachi_kumbhar",
            "aryan_nikam",
            "purva_patil",
            "tanvi_patil",
            "soham_mane",
        ],
        "created_by": "ritesh_deshpande",
        "unread_for": ["prachi_kumbhar", "aryan_nikam"],
        "messages": [
            ("ritesh_deshpande", "Team, please update your opportunity next steps before the weekly review. Focus on close dates and any stalled deals.", 60),
            ("prachi_kumbhar", "Sahyadri is progressing well. Girishwar needs their tender documents confirmed this week.", 57),
            ("aryan_nikam", "Deccan is ready for the negotiation review. I am waiting on the line-three validation plan.", 55),
            ("tanvi_patil", "Aster's clinical review is scheduled for Friday and the patient portal kickoff is complete.", 53),
            ("soham_mane", "Konkan's tender pack is nearly ready. I will share the draft with Ritesh tomorrow.", 50),
            ("ritesh_deshpande", "Thanks everyone. Keep the margin notes current so the forecast stays reliable.", 8),
        ],
    },
    {
        "key": "digital_team",
        "name": "Digital Transformation Team",
        "members": [
            "karan_khabale",
            "omkar_bagade",
            "audumbar_sawant",
            "saish_patil",
            "shivraj_patil",
            "omkar_jadhav",
        ],
        "created_by": "karan_khabale",
        "unread_for": ["saish_patil", "shivraj_patil"],
        "messages": [
            ("karan_khabale", "Team, the monthly report is due soon. Please log completed activities and update pipeline hygiene.", 58),
            ("omkar_bagade", "Cauvery is on track and Coromandel has a follow-up scheduled with their quality team.", 55),
            ("audumbar_sawant", "Godavari's OT security review is set for tomorrow and the tender requirements list is complete.", 51),
            ("saish_patil", "Chettinad asked for a module-wise phasing plan. I am sending it today.", 49),
            ("shivraj_patil", "Meenakshi is moving to kickoff planning and Periyar needs a follow-up on data ownership.", 47),
            ("karan_khabale", "Good progress. Flag any deal below the margin floor so we can review pricing together.", 9),
        ],
    },
    {
        "key": "leadership_sync",
        "name": "Sales Leadership Sync",
        "members": ["anish_sontakke", "ritesh_deshpande", "karan_khabale"],
        "created_by": "anish_sontakke",
        "unread_for": ["ritesh_deshpande", "karan_khabale"],
        "messages": [
            ("anish_sontakke", "Let us use this channel for weekly forecast alignment and any escalations that need cross-team decisions.", 42),
            ("ritesh_deshpande", "Enterprise has two renewals within 90 days and a few follow-ups to clear this week.", 40),
            ("karan_khabale", "Digital has a strong cloud pipeline. I will push the quiet qualification follow-ups this week.", 38),
            ("anish_sontakke", "Please nominate one deal per team for the joint deal review on Thursday.", 10),
        ],
    },
]


def _create_chat_keys(db: Session, users: dict[str, User], now: datetime) -> dict[str, dict[str, Any]]:
    identities: dict[str, dict[str, Any]] = {}
    for index, (slug, user) in enumerate(users.items()):
        if not user.employee_id:
            raise RuntimeError(f"{user.email} has no employee ID; cannot register chat keys")
        secret = seeded_chat_secret(user.email.lower(), user.employee_id)
        salt = _b64e(os.urandom(16))
        user_key = derive_chat_user_key(secret, user.employee_id, salt)
        private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public_der = private.public_key().public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        private_der = private.private_bytes(
            serialization.Encoding.DER,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        private_iv = os.urandom(12)
        encrypted_private = AESGCM(user_key).encrypt(private_iv, private_der, None)
        registered_at = now - timedelta(days=110 - index)
        db.add(
            UserChatKey(
                user_id=user.id,
                key_version=1,
                public_key=_b64e(public_der),
                encrypted_private_key=_b64e(encrypted_private),
                private_iv=_b64e(private_iv),
                salt=salt,
                created_at=registered_at,
                updated_at=registered_at,
            )
        )

        backup_salt = os.urandom(16)
        backup_iv = os.urandom(12)
        backup_key = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=backup_salt,
            iterations=CHAT_BACKUP_ITERATIONS,
        ).derive(CHAT_BACKUP_PASSPHRASE.encode("utf-8"))
        wrapped = AESGCM(backup_key).encrypt(backup_iv, secret.encode("utf-8"), None)
        backup_at = now - timedelta(days=14)
        db.add(
            UserChatKeyBackup(
                user_id=user.id,
                wrapped_secret=_b64e(wrapped),
                salt=_b64e(backup_salt),
                iv=_b64e(backup_iv),
                kdf_iterations=CHAT_BACKUP_ITERATIONS,
                created_at=backup_at,
                updated_at=backup_at,
            )
        )
        identities[slug] = {
            "public_key": private.public_key(),
            "public_key_b64": _b64e(public_der),
        }
    db.flush()
    return identities


def _wrap_key(public_key, raw_key: bytes) -> str:
    return _b64e(public_key.encrypt(raw_key, OAEP))


def _encrypt_message(raw_key: bytes, plaintext: str) -> tuple[str, str]:
    iv = os.urandom(12)
    ciphertext = AESGCM(raw_key).encrypt(iv, plaintext.encode("utf-8"), None)
    return _b64e(ciphertext), _b64e(iv)


def _seed_conversation(
    db: Session,
    *,
    spec: dict[str, Any],
    conversation_type: str,
    name: str | None,
    users: dict[str, User],
    identities: dict[str, dict[str, Any]],
    now: datetime,
) -> Conversation:
    created_by = users[spec["created_by"]]
    messages = spec["messages"]
    created_at = now - timedelta(hours=messages[0][2] + 2)

    raw_key = os.urandom(32)
    conversation = Conversation(
        type=conversation_type,
        name=name,
        created_by_id=created_by.id,
        created_at=created_at,
        updated_at=now - timedelta(hours=messages[-1][2]),
    )
    db.add(conversation)
    db.flush()

    for member_slug in spec["members"]:
        member = users[member_slug]
        db.add(
            ConversationMember(
                conversation_id=conversation.id,
                user_id=member.id,
                joined_at=created_at,
            )
        )
        db.add(
            ConversationKey(
                conversation_id=conversation.id,
                user_id=member.id,
                encrypted_key=_wrap_key(identities[member_slug]["public_key"], raw_key),
                key_version=1,
                created_at=created_at,
            )
        )

    last_index = len(messages) - 1
    unread_for = set(spec.get("unread_for", []))
    for index, (sender_slug, plaintext, hours_ago) in enumerate(messages):
        sender = users[sender_slug]
        sent_at = now - timedelta(hours=hours_ago)
        ciphertext, iv = _encrypt_message(raw_key, plaintext)
        message = Message(
            conversation_id=conversation.id,
            sender_id=sender.id,
            kind="text",
            ciphertext=ciphertext,
            iv=iv,
            deleted_for_all=False,
            created_at=sent_at,
        )
        db.add(message)
        db.flush()

        for member_slug in spec["members"]:
            member = users[member_slug]
            is_sender = member.id == sender.id
            unread_here = index == last_index and not is_sender and member_slug in unread_for
            if is_sender:
                status = "sent"
                status_at = sent_at + timedelta(seconds=1)
            elif unread_here:
                status = "delivered"
                status_at = sent_at + timedelta(seconds=3)
            else:
                status = "read"
                status_at = min(sent_at + timedelta(minutes=6), now - timedelta(minutes=2))
                db.add(
                    MessageRead(
                        message_id=message.id,
                        user_id=member.id,
                        read_at=status_at,
                    )
                )
            db.add(
                MessageStatus(
                    message_id=message.id,
                    user_id=member.id,
                    status=status,
                    updated_at=status_at,
                )
            )
    db.flush()
    return conversation


def provision_conversations(db: Session, context: dict[str, Any]) -> list[Conversation]:
    now = context["now"]
    users: dict[str, User] = context["users"]
    identities = _create_chat_keys(db, users, now)
    conversations: list[Conversation] = []
    team_group_by_slug: dict[str, dict[str, Any]] = {}

    for spec in DIRECT_SPECS:
        conversation = _seed_conversation(
            db,
            spec=spec,
            conversation_type="direct",
            name=None,
            users=users,
            identities=identities,
            now=now,
        )
        conversations.append(conversation)
    for spec in GROUP_SPECS:
        conversation = _seed_conversation(
            db,
            spec=spec,
            conversation_type="group",
            name=spec["name"],
            users=users,
            identities=identities,
            now=now,
        )
        conversations.append(conversation)
        group_info = {
            "conversation_id": conversation.id,
            "name": conversation.name,
            "member_ids": [users[slug].id for slug in spec["members"]],
            "created_by_name": users[spec["created_by"]].full_name,
        }
        for slug in spec["members"]:
            team_group_by_slug[slug] = group_info

    context["conversations"] = conversations
    context["team_group_by_slug"] = team_group_by_slug
    context["chat_identities"] = {
        slug: identity["public_key_b64"] for slug, identity in identities.items()
    }
    context["chat_backup_passphrase"] = CHAT_BACKUP_PASSPHRASE
    return conversations
