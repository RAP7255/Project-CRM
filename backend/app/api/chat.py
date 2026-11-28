"""Encrypted chat APIs. The server never stores or returns plaintext messages."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.database import SessionLocal, get_db
from app.core.dependencies import authenticate_token, get_current_user
from app.models.chat import (
    Conversation,
    ConversationKey,
    ConversationMember,
    Message,
    MessageRead,
    UserChatKey,
)
from app.models.user import User, UserRole
from app.schemas.chat import (
    ChatContact,
    ChatKeyRegister,
    ChatKeyResponse,
    ConversationCreate,
    ConversationSummary,
    MessageCreate,
    MessageList,
    MessageResponse,
    WrappedKeyResponse,
)

router = APIRouter(prefix="/chat")
ws_router = APIRouter()

_connections: dict[int, set[WebSocket]] = defaultdict(set)
_ws_lock = asyncio.Lock()


def get_conversation(db: Session, user: User, conversation_id: int) -> Conversation:
    conversation = (
        db.query(Conversation)
        .join(ConversationMember, ConversationMember.conversation_id == Conversation.id)
        .filter(Conversation.id == conversation_id, ConversationMember.user_id == user.id)
        .first()
    )
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


def member_ids(db: Session, conversation_id: int) -> list[int]:
    return [
        row[0]
        for row in db.query(ConversationMember.user_id)
        .filter(ConversationMember.conversation_id == conversation_id)
        .all()
    ]


def summary(db: Session, conversation: Conversation, user: User) -> ConversationSummary:
    ids = member_ids(db, conversation.id)
    names = {
        row[0]: row[1]
        for row in db.query(User.id, User.full_name).filter(User.id.in_(ids)).all()
    } if ids else {}
    last = (
        db.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.desc())
        .first()
    )
    read_ids = {
        row[0]
        for row in db.query(MessageRead.message_id).filter(MessageRead.user_id == user.id).all()
    }
    messages = db.query(Message.id, Message.sender_id).filter(Message.conversation_id == conversation.id).all()
    unread = sum(1 for message_id, sender_id in messages if sender_id != user.id and message_id not in read_ids)
    return ConversationSummary(
        id=conversation.id,
        type=conversation.type,
        member_ids=ids,
        member_names=[names.get(member_id, f"User #{member_id}") for member_id in ids],
        last_message_at=last.created_at if last else None,
        message_count=len(messages),
        unread_count=unread,
    )


def key_response(key: UserChatKey, include_private: bool) -> ChatKeyResponse:
    return ChatKeyResponse(
        user_id=key.user_id,
        key_version=key.key_version,
        public_key=key.public_key,
        encrypted_private_key=key.encrypted_private_key if include_private else None,
        private_iv=key.private_iv if include_private else None,
        salt=key.salt if include_private else None,
    )


@router.post("/keys", response_model=ChatKeyResponse, status_code=status.HTTP_201_CREATED)
def register_keys(
    payload: ChatKeyRegister,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    key = db.get(UserChatKey, current_user.id)
    if key is None:
        key = UserChatKey(
            user_id=current_user.id,
            key_version=1,
            public_key=payload.public_key,
            encrypted_private_key=payload.encrypted_private_key,
            private_iv=payload.private_iv,
            salt=payload.salt,
        )
        db.add(key)
    else:
        key.public_key = payload.public_key
        key.encrypted_private_key = payload.encrypted_private_key
        key.private_iv = payload.private_iv
        key.salt = payload.salt
        key.key_version += 1
    record_audit(
        db,
        action="chat.key_registered",
        entity_type="user",
        entity_id=current_user.id,
        actor=current_user,
        details={"employee_id": current_user.employee_id, "key_version": key.key_version},
    )
    db.commit()
    db.refresh(key)
    return key_response(key, include_private=True)


@router.get("/keys/me", response_model=ChatKeyResponse)
def read_my_chat_keys(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    key = db.get(UserChatKey, current_user.id)
    if not key:
        raise HTTPException(status_code=404, detail="Chat key has not been set up")
    return key_response(key, include_private=True)


@router.get("/keys/{user_id}", response_model=ChatKeyResponse)
def read_public_chat_key(
    user_id: int,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
):
    key = db.get(UserChatKey, user_id)
    if not key:
        raise HTTPException(status_code=404, detail="Chat key has not been set up")
    return key_response(key, include_private=False)


@router.get("/contacts", response_model=list[ChatContact])
def chat_contacts(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    users = (
        db.query(User)
        .filter(
            User.is_active.is_(True),
            User.role.in_(UserRole.BUSINESS_ROLES),
            User.id != current_user.id,
        )
        .order_by(User.full_name)
        .all()
    )
    keyed = {row[0] for row in db.query(UserChatKey.user_id).all()}
    return [
        ChatContact(
            id=user.id,
            full_name=user.full_name,
            employee_id=user.employee_id,
            role=user.role,
            role_label=user.role_label,
            has_chat_key=user.id in keyed,
        )
        for user in users
    ]


@router.get("/conversations", response_model=list[ConversationSummary])
def list_conversations(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    conversations = (
        db.query(Conversation)
        .join(ConversationMember, ConversationMember.conversation_id == Conversation.id)
        .filter(ConversationMember.user_id == current_user.id)
        .order_by(Conversation.updated_at.desc())
        .all()
    )
    return [summary(db, conversation, current_user) for conversation in conversations]


@router.post("/conversations", response_model=ConversationSummary, status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: ConversationCreate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    member = db.get(User, payload.member_id)
    if not member or not member.is_active or member.role not in UserRole.BUSINESS_ROLES:
        raise HTTPException(status_code=404, detail="Chat contact not found")
    if member.id == current_user.id:
        raise HTTPException(status_code=422, detail="Cannot chat with yourself")
    ids = {current_user.id, member.id}
    for wrapped in payload.wrapped_keys:
        if wrapped.user_id not in ids:
            raise HTTPException(status_code=422, detail="Wrapped key belongs to a non-member")

    existing = (
        db.query(Conversation)
        .join(ConversationMember, ConversationMember.conversation_id == Conversation.id)
        .filter(ConversationMember.user_id.in_(ids))
        .group_by(Conversation.id)
        .having(func.count(ConversationMember.user_id) == 2)
        .first()
    )
    if existing:
        return summary(db, existing, current_user)

    conversation = Conversation(type="direct", created_by_id=current_user.id)
    db.add(conversation)
    db.flush()
    for user_id in ids:
        db.add(ConversationMember(conversation_id=conversation.id, user_id=user_id))
    versions = {
        row[0]: row[1]
        for row in db.query(UserChatKey.user_id, UserChatKey.key_version)
        .filter(UserChatKey.user_id.in_(ids))
        .all()
    }
    if len(versions) != 2:
        raise HTTPException(status_code=422, detail="Both participants must set up chat keys")
    for wrapped in payload.wrapped_keys:
        db.add(
            ConversationKey(
                conversation_id=conversation.id,
                user_id=wrapped.user_id,
                encrypted_key=wrapped.encrypted_key,
                key_version=versions[wrapped.user_id],
            )
        )
    record_audit(
        db,
        action="chat.conversation_created",
        entity_type="conversation",
        entity_id=conversation.id,
        actor=current_user,
        details={"participants": sorted(ids), "employee_ids": [current_user.employee_id, member.employee_id]},
    )
    db.commit()
    db.refresh(conversation)
    return summary(db, conversation, current_user)


@router.get("/conversations/{conversation_id}/keys/me", response_model=WrappedKeyResponse)
def read_my_conversation_key(
    conversation_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    get_conversation(db, current_user, conversation_id)
    key = (
        db.query(ConversationKey)
        .filter(
            ConversationKey.conversation_id == conversation_id,
            ConversationKey.user_id == current_user.id,
        )
        .first()
    )
    if not key:
        raise HTTPException(status_code=404, detail="Conversation key not found")
    return WrappedKeyResponse(encrypted_key=key.encrypted_key, key_version=key.key_version)


@router.get("/conversations/{conversation_id}/messages", response_model=MessageList)
def list_messages(
    conversation_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    get_conversation(db, current_user, conversation_id)
    rows = (
        db.query(Message, User.full_name)
        .join(User, User.id == Message.sender_id)
        .filter(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    read_ids = {
        item[0]
        for item in db.query(MessageRead.message_id)
        .filter(MessageRead.user_id == current_user.id)
        .all()
    }
    items = [
        MessageResponse(
            id=message.id,
            conversation_id=message.conversation_id,
            sender_id=message.sender_id,
            sender_name=sender_name,
            ciphertext=message.ciphertext,
            iv=message.iv,
            created_at=message.created_at,
            read_by=[current_user.id] if message.id in read_ids else [],
        )
        for message, sender_name in reversed(rows)
    ]
    return MessageList(items=items, limit=limit, offset=offset)


@router.post("/conversations/{conversation_id}/messages", response_model=MessageResponse, status_code=status.HTTP_201_CREATED)
async def send_message(
    conversation_id: int,
    payload: MessageCreate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    conversation = get_conversation(db, current_user, conversation_id)
    message = Message(
        conversation_id=conversation.id,
        sender_id=current_user.id,
        ciphertext=payload.ciphertext,
        iv=payload.iv,
    )
    db.add(message)
    db.flush()
    conversation.updated_at = datetime.utcnow()
    record_audit(
        db,
        action="chat.message_sent",
        entity_type="conversation",
        entity_id=conversation.id,
        actor=current_user,
        details={
            "message_id": message.id,
            "employee_id": current_user.employee_id,
            "ciphertext_bytes": len(payload.ciphertext),
        },
        ip_address=None,
    )
    db.commit()
    db.refresh(message)
    response = MessageResponse(
        id=message.id,
        conversation_id=message.conversation_id,
        sender_id=message.sender_id,
        sender_name=current_user.full_name,
        ciphertext=message.ciphertext,
        iv=message.iv,
        created_at=message.created_at,
        read_by=[],
    )
    await broadcast(
        conversation_id,
        {"type": "chat.message", "conversation_id": conversation_id, "message_id": message.id, "sender_id": current_user.id},
    )
    return response


@router.post("/conversations/{conversation_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_conversation_read(
    conversation_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    get_conversation(db, current_user, conversation_id)
    unread = (
        db.query(Message.id)
        .filter(Message.conversation_id == conversation_id, Message.sender_id != current_user.id)
        .all()
    )
    existing = {
        row[0]
        for row in db.query(MessageRead.message_id)
        .filter(MessageRead.user_id == current_user.id)
        .all()
    }
    for (message_id,) in unread:
        if message_id not in existing:
            db.add(MessageRead(message_id=message_id, user_id=current_user.id))
    db.commit()


@router.get("/unread-count")
def chat_unread_count(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    conversation_ids = [
        row[0]
        for row in db.query(ConversationMember.conversation_id)
        .filter(ConversationMember.user_id == current_user.id)
        .all()
    ]
    if not conversation_ids:
        return {"unread": 0}
    read_ids = {
        row[0]
        for row in db.query(MessageRead.message_id)
        .filter(MessageRead.user_id == current_user.id)
        .all()
    }
    count = (
        db.query(Message.id)
        .filter(
            Message.conversation_id.in_(conversation_ids),
            Message.sender_id != current_user.id,
            ~Message.id.in_(read_ids) if read_ids else True,
        )
        .count()
    )
    return {"unread": count}


async def broadcast(conversation_id: int, payload: dict) -> None:
    async with _ws_lock:
        targets = list(_connections[0])
    dead: list[WebSocket] = []
    for socket in targets:
        try:
            await socket.send_json(payload)
        except Exception:
            dead.append(socket)
    if dead:
        async with _ws_lock:
            _connections[0] -= set(dead)


@ws_router.websocket("/ws/chat")
async def chat_socket(websocket: WebSocket, token: str = Query(...)):
    with SessionLocal() as db:
        user = authenticate_token(token, db)
        if not user or user.role not in UserRole.BUSINESS_ROLES:
            await websocket.close(code=4403)
            return
        user_id = user.id
    await websocket.accept()
    async with _ws_lock:
        _connections[0].add(websocket)  #0 is the global channel; clients filter conversation_id
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        async with _ws_lock:
            _connections[0].discard(websocket)
