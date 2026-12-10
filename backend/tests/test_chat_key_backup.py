import os

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from fastapi import HTTPException

from app.api.chat import delete_key_backup, read_key_backup, register_keys, save_key_backup
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models import AuditLog, User, UserChatKeyBackup
from app.models.user import UserRole
from app.schemas.chat import ChatKeyBackupUpsert, ChatKeyRegister


def make_user(db, email: str, employee_id: str) -> User:
    user = User(
        email=email,
        full_name="Chat Agent",
        hashed_password=hash_password("password1"),
        role=UserRole.SALES_REPRESENTATIVE,
        employee_id=employee_id,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def setup_database() -> tuple:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    return db, make_user(db, "agent@example.com", "EMP-100")


def register_key(db, user) -> None:
    register_keys(
        ChatKeyRegister(
            public_key="p" * 40,
            encrypted_private_key="e" * 40,
            private_iv="aXZpdml2aXZpdg==",
            salt="c2FsdHNhbHRzYWx0c2FsdA==",
        ),
        db,
        user,
    )


def backup_payload(secret: str = "d3JhcHBlZC1jaGF0LXNlY3JldA==", iterations: int = 600_000) -> ChatKeyBackupUpsert:
    return ChatKeyBackupUpsert(
        wrapped_secret=secret,
        salt="c2FsdHNhbHRzYWx0c2FsdA==",
        iv="aXZpdml2aXZpdg==",
        kdf_iterations=iterations,
    )


def test_backup_requires_existing_chat_key():
    db, user = setup_database()
    with pytest.raises(HTTPException) as exc:
        save_key_backup(backup_payload(), db, user)
    assert exc.value.status_code == 400
    db.close()


def test_backup_round_trip():
    db, user = setup_database()
    register_key(db, user)

    saved = save_key_backup(backup_payload("Zmlyc3Qtd3JhcHBlZC1zZWNyZXQ="), db, user)
    restored = read_key_backup(db, user)

    assert saved.wrapped_secret == "Zmlyc3Qtd3JhcHBlZC1zZWNyZXQ="
    assert restored.wrapped_secret == saved.wrapped_secret
    assert restored.salt == saved.salt
    assert restored.iv == saved.iv
    assert restored.kdf_iterations == 600_000
    assert restored.updated_at is not None
    assert db.query(UserChatKeyBackup).filter(UserChatKeyBackup.user_id == user.id).count() == 1
    db.close()


def test_backup_can_be_replaced():
    db, user = setup_database()
    register_key(db, user)

    save_key_backup(backup_payload("Zmlyc3Qtd3JhcHBlZC1zZWNyZXQ="), db, user)
    save_key_backup(backup_payload("c2Vjb25kLXdyYXBwZWQtc2VjcmV0", iterations=310_000), db, user)

    restored = read_key_backup(db, user)
    assert restored.wrapped_secret == "c2Vjb25kLXdyYXBwZWQtc2VjcmV0"
    assert restored.kdf_iterations == 310_000
    assert db.query(UserChatKeyBackup).filter(UserChatKeyBackup.user_id == user.id).count() == 1
    db.close()


def test_backup_can_be_deleted_idempotently():
    db, user = setup_database()
    register_key(db, user)
    save_key_backup(backup_payload(), db, user)

    delete_key_backup(db, user)
    with pytest.raises(HTTPException) as exc:
        read_key_backup(db, user)
    assert exc.value.status_code == 404

    delete_key_backup(db, user)
    assert db.query(UserChatKeyBackup).filter(UserChatKeyBackup.user_id == user.id).count() == 0
    db.close()


def test_backup_is_scoped_to_the_signed_in_user():
    db, first = setup_database()
    second = make_user(db, "second@example.com", "EMP-200")
    register_key(db, first)
    register_key(db, second)

    save_key_backup(backup_payload("Zmlyc3QtdXNlci1zZWNyZXQtdmFsdWU="), db, first)
    save_key_backup(backup_payload("c2Vjb25kLXVzZXItc2VjcmV0LXZhbHVl"), db, second)

    assert read_key_backup(db, first).wrapped_secret == "Zmlyc3QtdXNlci1zZWNyZXQtdmFsdWU="
    assert read_key_backup(db, second).wrapped_secret == "c2Vjb25kLXVzZXItc2VjcmV0LXZhbHVl"
    db.close()


def test_backup_changes_are_audited():
    db, user = setup_database()
    register_key(db, user)
    save_key_backup(backup_payload(), db, user)
    delete_key_backup(db, user)

    actions = [
        row.action
        for row in db.query(AuditLog).filter(AuditLog.entity_type == "user", AuditLog.entity_id == user.id).all()
    ]
    assert "chat.key_backup_saved" in actions
    assert "chat.key_backup_deleted" in actions
    db.close()
