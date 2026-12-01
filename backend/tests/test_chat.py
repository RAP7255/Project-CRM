import asyncio
import os
from datetime import datetime

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from fastapi import HTTPException

from app.api.auth import get_onboarding  # noqa: F401 - keeps schema import order stable
from app.api.chat import (
    create_conversation,
    delete_message,
    list_conversations,
    list_messages,
    read_public_chat_key,
    register_keys,
    send_message,
    update_message_status,
)
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models import AuditLog, Conversation, Message, MessageHidden, MessageStatus, Notification, Team, User
from app.models.user import UserRole
from app.schemas.chat import ChatKeyRegister, ConversationCreate, ConversationSummary, MessageCreate, MessageStatusUpdate, WrappedKey


def setup_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    superadmin = User(
        email="it@example.com", full_name="IT Admin", hashed_password=hash_password("superpass1"), role=UserRole.IT_ADMIN
    )
    manager = User(
        email="manager@example.com", full_name="Manager", hashed_password=hash_password("managerpass1"), role=UserRole.ADMIN, employee_id="MGR-2026-00001"
    )
    agent = User(
        email="agent@example.com", full_name="Agent", hashed_password=hash_password("agentpass1"), role=UserRole.SALES_REPRESENTATIVE, employee_id="AGT-2026-00001"
    )
    db.add_all([superadmin, manager, agent])
    db.commit()
    for user in (superadmin, manager, agent):
        db.refresh(user)
    return db, superadmin, manager, agent


def register(db, user, marker: str) -> None:
    register_keys(
        ChatKeyRegister(
            public_key=f"public-{marker}-" + "x" * 30,
            encrypted_private_key=f"private-{marker}-" + "y" * 30,
            private_iv="a" * 12,
            salt="b" * 16,
        ),
        db,
        user,
    )


def test_chat_stores_only_ciphertext_and_audits_metadata():
    db, superadmin, manager, agent = setup_database()
    register(db, manager, "manager")
    register(db, agent, "agent")

    # Another participant only receives the public key.
    public = read_public_chat_key(agent.id, db, manager)
    assert public.encrypted_private_key is None
    assert public.salt is None

    conversation = create_conversation(
        ConversationCreate(
            member_id=agent.id,
            wrapped_keys=[
                WrappedKey(user_id=manager.id, encrypted_key="wrapped-manager-" + "m" * 20),
                WrappedKey(user_id=agent.id, encrypted_key="wrapped-agent-" + "a" * 20),
            ],
        ),
        db,
        manager,
    )
    assert sorted(conversation.member_ids) == sorted([manager.id, agent.id])

    asyncio.run(
        send_message(conversation.id, MessageCreate(ciphertext="ENCRYPTED-CIPHERTEXT", iv="c" * 12), db, manager)
    )
    stored = db.query(Message).one()
    assert stored.ciphertext == "ENCRYPTED-CIPHERTEXT"
    assert "secret" not in stored.ciphertext

    messages = list_messages(conversation.id, db, agent, limit=50, offset=0)
    assert messages.items[0].ciphertext == "ENCRYPTED-CIPHERTEXT"
    assert len(list_conversations(db, agent)) == 1

    audit = db.query(AuditLog).filter(AuditLog.action == "chat.message_sent").first()
    assert audit is not None
    assert audit.details["employee_id"] == manager.employee_id
    assert audit.details["ciphertext_bytes"] == len("ENCRYPTED-CIPHERTEXT")
    assert "ENCRYPTED-CIPHERTEXT" not in str(audit.details)
    db.close()


def test_chat_timestamps_serialise_as_utc_instants():
    summary = ConversationSummary(
        id=1,
        type="direct",
        member_ids=[1, 2],
        member_names=["A", "B"],
        last_message_at=datetime(2026, 12, 1, 7, 10, 17, 793970),
    )
    assert '"last_message_at":"2026-12-01T07:10:17.793Z"' in summary.model_dump_json()


def test_message_status_tickers_and_chat_notifications():
    db, superadmin, manager, agent = setup_database()
    register(db, manager, "manager")
    register(db, agent, "agent")
    conversation = create_conversation(
        ConversationCreate(
            member_id=agent.id,
            wrapped_keys=[
                WrappedKey(user_id=manager.id, encrypted_key="wrapped-manager-" + "m" * 20),
                WrappedKey(user_id=agent.id, encrypted_key="wrapped-agent-" + "a" * 20),
            ],
        ),
        db,
        manager,
    )
    asyncio.run(send_message(conversation.id, MessageCreate(ciphertext="ENCRYPTED", iv="c" * 12), db, manager))

    statuses = db.query(MessageStatus).all()
    assert len(statuses) == 2
    assert {entry.user_id for entry in statuses} == {manager.id, agent.id}
    assert all(entry.status == "sent" for entry in statuses)

    delivered = asyncio.run(update_message_status(
        conversation.id,
        statuses[0].message_id,
        MessageStatusUpdate(status="delivered"),
        db,
        agent,
    ))
    assert delivered.status == "delivered"
    assert delivered.updated_at is not None
    read = asyncio.run(update_message_status(
        conversation.id,
        statuses[0].message_id,
        MessageStatusUpdate(status="read"),
        db,
        agent,
    ))
    assert read.status == "read"

    notification = (
        db.query(Notification)
        .filter(Notification.user_id == agent.id, Notification.event == "chat.message")
        .first()
    )
    assert notification is not None
    assert notification.link == f"/chat?conversation={conversation.id}"
    assert "ENCRYPTED" not in (notification.body or "")

    listed = list_messages(conversation.id, db, manager, limit=10, offset=0)
    assert any(entry.status == "read" for entry in listed.items[0].statuses)
    db.close()


def test_group_chat_creation_and_member_notifications():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    team = Team(name="Group QA")
    db.add(team)
    db.flush()
    users = [
        User(email=f"user{index}@example.com", full_name=f"User {index}", hashed_password=hash_password("userpass12"), role=UserRole.ADMIN if index == 0 else UserRole.SALES_REPRESENTATIVE, team_id=team.id, employee_id=f"AGT-2026-0000{index + 1}")
        for index in range(3)
    ]
    db.add_all(users)
    db.commit()
    for user in users:
        db.refresh(user)
        register(db, user, f"user{user.id}")

    group = create_conversation(
        ConversationCreate(
            member_ids=[users[1].id, users[2].id],
            name="Launch team",
            wrapped_keys=[
                WrappedKey(user_id=user.id, encrypted_key="wrapped-" + "x" * 20) for user in users
            ],
        ),
        db,
        users[0],
    )
    assert group.type == "group"
    assert group.name == "Launch team"
    assert sorted(group.member_ids) == sorted(user.id for user in users)
    for user in users[1:]:
        assert (
            db.query(Notification)
            .filter(Notification.user_id == user.id, Notification.event == "chat.group_created")
            .first()
        ) is not None

    solo_group = create_conversation(
        ConversationCreate(
            member_ids=[users[1].id],
            name="Solo group",
            wrapped_keys=[WrappedKey(user_id=user.id, encrypted_key="wrapped-" + "y" * 20) for user in users[:2]],
        ),
        db,
        users[0],
    )
    assert solo_group.type == "group"
    assert solo_group.name == "Solo group"
    db.close()


def test_delete_for_me_and_everyone_and_file_messages():
    db, superadmin, manager, agent = setup_database()
    register(db, manager, "manager")
    register(db, agent, "agent")
    conversation = create_conversation(
        ConversationCreate(
            member_id=agent.id,
            wrapped_keys=[
                WrappedKey(user_id=manager.id, encrypted_key="wrapped-manager-" + "m" * 20),
                WrappedKey(user_id=agent.id, encrypted_key="wrapped-agent-" + "a" * 20),
            ],
        ),
        db,
        manager,
    )
    file_message = asyncio.run(send_message(
        conversation.id,
        MessageCreate(kind="file", ciphertext="ENCRYPTED-FILE", iv="c" * 12),
        db,
        manager,
    ))
    assert file_message.kind == "file"
    assert any(item.kind == "file" for item in list_messages(conversation.id, db, agent, limit=10, offset=0).items)

    failed = asyncio.run(update_message_status(
        conversation.id,
        file_message.id,
        MessageStatusUpdate(status="failed", reason="Unable to decrypt"),
        db,
        manager,
    ))
    assert failed.status == "failed"

    asyncio.run(delete_message(conversation.id, file_message.id, db, agent, scope="me"))
    assert db.get(MessageHidden, (file_message.id, agent.id)) is not None
    assert not any(item.id == file_message.id for item in list_messages(conversation.id, db, agent, limit=10, offset=0).items)
    assert any(item.id == file_message.id for item in list_messages(conversation.id, db, manager, limit=10, offset=0).items)

    with __import__("pytest").raises(HTTPException) as denied:
        asyncio.run(delete_message(conversation.id, file_message.id, db, agent, scope="everyone"))
    assert denied.value.status_code == 403

    asyncio.run(delete_message(conversation.id, file_message.id, db, manager, scope="everyone"))
    viewed = next(item for item in list_messages(conversation.id, db, manager, limit=10, offset=0).items if item.id == file_message.id)
    assert viewed.deleted_for_all is True
    assert viewed.ciphertext == ""
    assert viewed.deleted_at is not None
    db.close()


def test_superadmin_cannot_use_business_role_guard_for_chat():
    db, superadmin, manager, agent = setup_database()
    from app.core.access import require_business_access

    with __import__("pytest").raises(HTTPException) as denied:
        require_business_access(superadmin)
    assert denied.value.status_code == 403
    db.close()
