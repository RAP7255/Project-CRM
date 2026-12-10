"""Encrypted internal chat. The server stores only ciphertext and metadata."""

from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text

from app.core.database import Base


class UserChatKey(Base):
    __tablename__ = "user_chat_keys"

    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    key_version = Column(Integer, default=1, nullable=False)
    public_key = Column(Text, nullable=False)
    encrypted_private_key = Column(Text, nullable=False)
    private_iv = Column(String(64), nullable=False)
    salt = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class UserChatKeyBackup(Base):
    """A passphrase-wrapped copy of the browser chat secret.

    The passphrase never leaves the browser. PBKDF2 derives an AES-GCM key and
    the server stores only the resulting ciphertext, so it cannot unlock chat
    history without the user's backup passphrase.
    """

    __tablename__ = "user_chat_key_backups"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    wrapped_secret = Column(Text, nullable=False)
    salt = Column(String(64), nullable=False)
    iv = Column(String(64), nullable=False)
    kdf_iterations = Column(Integer, default=600_000, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(Integer, primary_key=True)
    type = Column(String(20), default="direct", nullable=False)
    name = Column(String(120), nullable=True)
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class ConversationMember(Base):
    __tablename__ = "conversation_members"

    conversation_id = Column(Integer, ForeignKey("conversations.id"), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    joined_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class ConversationKey(Base):
    __tablename__ = "conversation_keys"

    conversation_id = Column(Integer, ForeignKey("conversations.id"), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    encrypted_key = Column(Text, nullable=False)
    key_version = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=False, index=True)
    sender_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    kind = Column(String(20), default="text", nullable=False)
    ciphertext = Column(Text, nullable=False)
    iv = Column(String(64), nullable=False)
    deleted_for_all = Column(Boolean, default=False, nullable=False)
    deleted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)


class MessageRead(Base):
    __tablename__ = "message_reads"

    message_id = Column(Integer, ForeignKey("messages.id"), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    read_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class MessageStatus(Base):
    __tablename__ = "message_statuses"

    message_id = Column(Integer, ForeignKey("messages.id"), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    status = Column(String(20), default="sent", nullable=False, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class MessageHidden(Base):
    __tablename__ = "message_hidden"

    message_id = Column(Integer, ForeignKey("messages.id"), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
