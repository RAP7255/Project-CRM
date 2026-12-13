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
    MessageHidden,
    MessageRead,
    MessageStatus,
    UserChatKey,
    UserChatKeyBackup,
)
from app.models.user import User, UserRole
from app.schemas.chat import (
    ChatContact,
    ChatKeyBackupResponse,
    ChatKeyBackupUpsert,
    ChatKeyRegister,
    ChatKeyResponse,
    ConversationCreate,
    ConversationSummary,
    MessageCreate,
    MessageList,
    MessageResponse,
    MessageStatusResponse,
    MessageStatusUpdate,
    WrappedKeyResponse,
)
from app.services.notifications import notify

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
        name=conversation.name,
        member_ids=ids,
        member_names=[names.get(member_id, f"User #{member_id}") for member_id in ids],
        last_message_at=last.created_at if last else None,
        message_count=len(messages),
        unread_count=unread,
    )


def statuses_for(db: Session, message_ids: list[int]) -> dict[int, list[MessageStatusResponse]]:
    if not message_ids:
        return {}
    rows = (
        db.query(MessageStatus)
        .filter(MessageStatus.message_id.in_(message_ids))
        .all()
    )
    result: dict[int, list[MessageStatusResponse]] = defaultdict(list)
    for row in rows:
        result[row.message_id].append(
            MessageStatusResponse(user_id=row.user_id, status=row.status, updated_at=row.updated_at)
        )
    return result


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


def backup_response(backup: UserChatKeyBackup) -> ChatKeyBackupResponse:
    return ChatKeyBackupResponse(
        wrapped_secret=backup.wrapped_secret,
        salt=backup.salt,
        iv=backup.iv,
        kdf_iterations=backup.kdf_iterations,
        updated_at=backup.updated_at,
    )


@router.get("/key-backup", response_model=ChatKeyBackupResponse)
def read_key_backup(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    backup = db.get(UserChatKeyBackup, current_user.id)
    if not backup:
        raise HTTPException(status_code=404, detail="No chat key backup has been saved")
    return backup_response(backup)


@router.put("/key-backup", response_model=ChatKeyBackupResponse)
def save_key_backup(
    payload: ChatKeyBackupUpsert,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    if db.get(UserChatKey, current_user.id) is None:
        raise HTTPException(status_code=400, detail="Set up chat before saving a key backup")
    backup = db.get(UserChatKeyBackup, current_user.id)
    if backup is None:
        backup = UserChatKeyBackup(user_id=current_user.id)
        db.add(backup)
    backup.wrapped_secret = payload.wrapped_secret
    backup.salt = payload.salt
    backup.iv = payload.iv
    backup.kdf_iterations = payload.kdf_iterations
    record_audit(
        db,
        action="chat.key_backup_saved",
        entity_type="user",
        entity_id=current_user.id,
        actor=current_user,
        details={"kdf_iterations": payload.kdf_iterations},
    )
    db.commit()
    db.refresh(backup)
    return backup_response(backup)


@router.delete("/key-backup", status_code=status.HTTP_204_NO_CONTENT)
def delete_key_backup(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    backup = db.get(UserChatKeyBackup, current_user.id)
    if backup is not None:
        db.delete(backup)
        record_audit(
            db,
            action="chat.key_backup_deleted",
            entity_type="user",
            entity_id=current_user.id,
            actor=current_user,
            details={},
        )
        db.commit()
    return None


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
    requested = payload.member_ids or ([payload.member_id] if payload.member_id else [])
    if not requested:
        raise HTTPException(status_code=422, detail="Select at least one participant")
    if any(user_id == current_user.id for user_id in requested):
        raise HTTPException(status_code=422, detail="Cannot chat with yourself")
    members = (
        db.query(User)
        .filter(
            User.id.in_(requested),
            User.is_active.is_(True),
            User.role.in_(UserRole.BUSINESS_ROLES),
        )
        .all()
    )
    if len(members) != len(set(requested)):
        raise HTTPException(status_code=404, detail="Chat contact not found")

    is_group = payload.member_ids is not None
    if is_group and not (payload.name or "").strip():
        raise HTTPException(status_code=422, detail="Group chats need a name")
    ids = {current_user.id, *requested}
    if len({wrapped.user_id for wrapped in payload.wrapped_keys}) != len(ids) or any(
        wrapped.user_id not in ids for wrapped in payload.wrapped_keys
    ):
        raise HTTPException(status_code=422, detail="A wrapped key is required for every participant")

    if not is_group:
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

    conversation = Conversation(
        type="group" if is_group else "direct",
        name=(payload.name or "").strip() or None,
        created_by_id=current_user.id,
    )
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
    if len(versions) != len(ids):
        raise HTTPException(status_code=422, detail="Every participant must set up chat keys")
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
        details={
            "type": conversation.type,
            "participants": sorted(ids),
            "employee_ids": [current_user.employee_id, *[user.employee_id for user in members]],
        },
    )
    if is_group:
        notify(
            db,
            requested,
            event="chat.group_created",
            title=f"You were added to {conversation.name}",
            body=f"Started by {current_user.full_name}.",
            kind="chat",
            entity_type="conversation",
            entity_id=conversation.id,
            link=f"/chat?conversation={conversation.id}",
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
    hidden = {
        row[0]
        for row in db.query(MessageHidden.message_id)
        .filter(MessageHidden.user_id == current_user.id)
        .all()
    }
    query = (
        db.query(Message, User.full_name)
        .join(User, User.id == Message.sender_id)
        .filter(Message.conversation_id == conversation_id)
    )
    if hidden:
        query = query.filter(~Message.id.in_(hidden))
    rows = query.order_by(Message.created_at.desc()).offset(offset).limit(limit).all()
    read_ids = {
        item[0]
        for item in db.query(MessageRead.message_id)
        .filter(MessageRead.user_id == current_user.id)
        .all()
    }
    ordered = list(reversed(rows))
    status_map = statuses_for(db, [message.id for message, _ in ordered])
    items = [
        MessageResponse(
            id=message.id,
            conversation_id=message.conversation_id,
            sender_id=message.sender_id,
            sender_name=sender_name,
            kind=message.kind,
            ciphertext=message.ciphertext,
            iv=message.iv,
            deleted_for_all=message.deleted_for_all,
            deleted_at=message.deleted_at,
            created_at=message.created_at,
            read_by=[current_user.id] if message.id in read_ids else [],
            statuses=status_map.get(message.id, []),
        )
        for message, sender_name in ordered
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
        kind=payload.kind,
        ciphertext=payload.ciphertext,
        iv=payload.iv,
    )
    db.add(message)
    db.flush()
    conversation.updated_at = datetime.utcnow()
    recipients = [user_id for user_id in member_ids(db, conversation.id) if user_id != current_user.id]
    for user_id in [current_user.id, *recipients]:
        db.add(
            MessageStatus(
                message_id=message.id,
                user_id=user_id,
                status="sent",
                updated_at=datetime.utcnow(),
            )
        )
    notify(
        db,
        recipients,
        event="chat.message",
        title=f"New message from {current_user.full_name}",
        body="Open chat to read the message.",
        kind="chat",
        entity_type="conversation",
        entity_id=conversation.id,
        link=f"/chat?conversation={conversation.id}",
    )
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
        kind=message.kind,
        ciphertext=message.ciphertext,
        iv=message.iv,
        created_at=message.created_at,
        read_by=[],
        statuses=[MessageStatusResponse(user_id=current_user.id, status="sent", updated_at=message.created_at)],
    )
    await broadcast(
        conversation_id,
        {"type": "chat.message", "conversation_id": conversation_id, "message_id": message.id, "sender_id": current_user.id},
    )
    return response


@router.delete("/conversations/{conversation_id}/messages/{message_id}", status_code=204)
async def delete_message(
    conversation_id: int,
    message_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    scope: str = Query("me", pattern="^(me|everyone)$"),
):
    get_conversation(db, current_user, conversation_id)
    message = (
        db.query(Message)
        .filter(Message.id == message_id, Message.conversation_id == conversation_id)
        .first()
    )
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")
    if message.deleted_for_all:
        return

    if scope == "me":
        if not db.get(MessageHidden, (message_id, current_user.id)):
            db.add(MessageHidden(message_id=message_id, user_id=current_user.id))
    else:
        if message.sender_id != current_user.id:
            raise HTTPException(status_code=403, detail="Only the sender can delete a message for everyone")
        message.deleted_for_all = True
        message.deleted_at = datetime.utcnow()
        message.ciphertext = ""
        message.iv = ""

    record_audit(
        db,
        action="chat.message_deleted",
        entity_type="message",
        entity_id=message_id,
        actor=current_user,
        details={"scope": scope, "conversation_id": conversation_id},
    )
    db.commit()
    if scope == "everyone":
        await broadcast(
            conversation_id,
            {"type": "chat.message_deleted", "conversation_id": conversation_id, "message_id": message_id},
        )


@router.post("/conversations/{conversation_id}/messages/{message_id}/status", response_model=MessageStatusResponse)
async def update_message_status(
    conversation_id: int,
    message_id: int,
    payload: MessageStatusUpdate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    get_conversation(db, current_user, conversation_id)
    message = (
        db.query(Message)
        .filter(Message.id == message_id, Message.conversation_id == conversation_id)
        .first()
    )
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")
    if message.sender_id == current_user.id and payload.status == "delivered":
        raise HTTPException(status_code=422, detail="Senders cannot mark their own message delivered")

    entry = (
        db.query(MessageStatus)
        .filter(MessageStatus.message_id == message_id, MessageStatus.user_id == current_user.id)
        .first()
    )
    if entry is None:
        entry = MessageStatus(message_id=message_id, user_id=current_user.id)
        db.add(entry)
    entry.status = payload.status
    entry.updated_at = datetime.utcnow()
    record_audit(
        db,
        action="chat.message_status",
        entity_type="message",
        entity_id=message_id,
        actor=current_user,
        details={"status": payload.status, "conversation_id": conversation_id, "reason": payload.reason},
    )
    db.commit()
    db.refresh(entry)
    await broadcast(
        conversation_id,
        {
            "type": "chat.status",
            "conversation_id": conversation_id,
            "message_id": message_id,
            "actor_id": current_user.id,
        },
    )
    return MessageStatusResponse(user_id=entry.user_id, status=entry.status, updated_at=entry.updated_at)


@router.post("/conversations/{conversation_id}/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_conversation_read(
    conversation_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    get_conversation(db, current_user, conversation_id)
    hidden = {
        row[0]
        for row in db.query(MessageHidden.message_id)
        .filter(MessageHidden.user_id == current_user.id)
        .all()
    }
    unread_query = db.query(Message.id).filter(
        Message.conversation_id == conversation_id,
        Message.sender_id != current_user.id,
        Message.deleted_for_all.is_(False),
    )
    if hidden:
        unread_query = unread_query.filter(~Message.id.in_(hidden))
    unread = unread_query.all()
    existing = {
        row[0]
        for row in db.query(MessageRead.message_id)
        .filter(MessageRead.user_id == current_user.id)
        .all()
    }
    status_rows = {
        row[0]: row[1]
        for row in db.query(MessageStatus.message_id, MessageStatus.status)
        .filter(MessageStatus.user_id == current_user.id)
        .all()
    }
    newly_read = 0
    for (message_id,) in unread:
        if message_id not in existing:
            db.add(MessageRead(message_id=message_id, user_id=current_user.id))
            newly_read += 1
        entry = (
            db.query(MessageStatus)
            .filter(MessageStatus.message_id == message_id, MessageStatus.user_id == current_user.id)
            .first()
        )
        if entry is None:
            entry = MessageStatus(message_id=message_id, user_id=current_user.id)
            db.add(entry)
        if entry.status != "read":
            entry.status = "read"
            entry.updated_at = datetime.utcnow()
    db.commit()
    if newly_read:
        await broadcast(
            conversation_id,
            {
                "type": "chat.read",
                "conversation_id": conversation_id,
                "actor_id": current_user.id,
            },
        )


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


def _socket_credentials(websocket: WebSocket) -> tuple[str | None, str | None]:
    """Read the bearer token from a WebSocket subprotocol, then the query string.

    Browsers cannot set an Authorization header on a WebSocket, and a token in
    the URL is written to proxy and server access logs. The client therefore
    offers ``bearer.<token>`` as a subprotocol, which travels in the handshake
    header instead; ``?token=`` remains as a fallback for older clients.
    """
    offered = [
        part.strip()
        for part in (websocket.headers.get("sec-websocket-protocol") or "").split(",")
        if part.strip()
    ]
    for value in offered:
        if value.startswith("bearer.") and len(value) > len("bearer."):
            return value[len("bearer."):], value
    fallback = offered[0] if offered else None
    return websocket.query_params.get("token"), fallback


@ws_router.websocket("/ws/chat")
async def chat_socket(websocket: WebSocket):
    token, subprotocol = _socket_credentials(websocket)
    if not token:
        await websocket.close(code=4403)
        return
    with SessionLocal() as db:
        user = authenticate_token(token, db)
        if not user or user.role not in UserRole.BUSINESS_ROLES:
            await websocket.close(code=4403)
            return
        user_id = user.id
    await websocket.accept(subprotocol=subprotocol)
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
