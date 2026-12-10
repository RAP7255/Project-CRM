from datetime import datetime, timezone
from typing import Annotated

from pydantic import BaseModel, Field, PlainSerializer

from app.schemas.sanitized import SanitizedModel


def _as_utc_iso(value: datetime) -> str:
    """Emit chat timestamps as an absolute instant so clients render system-local time."""
    aware = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    return aware.isoformat(timespec="milliseconds").replace("+00:00", "Z")


UtcTimestamp = Annotated[datetime, PlainSerializer(_as_utc_iso, return_type=str)]


class ChatKeyRegister(SanitizedModel):
    public_key: str = Field(min_length=20, max_length=20000)
    encrypted_private_key: str = Field(min_length=20, max_length=20000)
    private_iv: str = Field(min_length=8, max_length=64)
    salt: str = Field(min_length=8, max_length=64)


class ChatKeyResponse(BaseModel):
    user_id: int
    key_version: int
    public_key: str
    encrypted_private_key: str | None = None
    private_iv: str | None = None
    salt: str | None = None


class ChatKeyBackupUpsert(SanitizedModel):
    wrapped_secret: str = Field(min_length=20, max_length=20_000)
    salt: str = Field(min_length=8, max_length=64)
    iv: str = Field(min_length=8, max_length=64)
    kdf_iterations: int = Field(default=600_000, ge=100_000, le=2_000_000)


class ChatKeyBackupResponse(BaseModel):
    wrapped_secret: str
    salt: str
    iv: str
    kdf_iterations: int
    updated_at: UtcTimestamp


class ChatContact(BaseModel):
    id: int
    full_name: str
    employee_id: str | None = None
    role: str
    role_label: str | None = None
    has_chat_key: bool = False


class WrappedKey(BaseModel):
    user_id: int
    encrypted_key: str = Field(min_length=8, max_length=20000)


class ConversationCreate(SanitizedModel):
    member_id: int | None = None
    member_ids: list[int] | None = Field(default=None, max_length=10)
    name: str | None = Field(default=None, max_length=120)
    wrapped_keys: list[WrappedKey] = Field(min_length=1, max_length=12)


class ConversationSummary(BaseModel):
    id: int
    type: str
    name: str | None = None
    member_ids: list[int]
    member_names: list[str]
    last_message_at: UtcTimestamp | None = None
    message_count: int = 0
    unread_count: int = 0


class WrappedKeyResponse(BaseModel):
    encrypted_key: str
    key_version: int


class MessageCreate(SanitizedModel):
    ciphertext: str = Field(min_length=1, max_length=20_000_000)
    iv: str = Field(min_length=8, max_length=64)
    kind: str = Field(default="text", pattern="^(text|file)$")


class MessageStatusResponse(BaseModel):
    user_id: int
    status: str
    updated_at: UtcTimestamp


class MessageStatusUpdate(SanitizedModel):
    status: str = Field(pattern="^(delivered|read|failed)$")
    reason: str | None = Field(default=None, max_length=255)


class MessageResponse(BaseModel):
    id: int
    conversation_id: int
    sender_id: int
    sender_name: str | None = None
    kind: str = "text"
    ciphertext: str
    iv: str
    deleted_for_all: bool = False
    deleted_at: UtcTimestamp | None = None
    created_at: UtcTimestamp
    read_by: list[int] = []
    statuses: list[MessageStatusResponse] = []


class MessageList(BaseModel):
    items: list[MessageResponse]
    limit: int
    offset: int
