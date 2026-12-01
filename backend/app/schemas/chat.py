from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.sanitized import SanitizedModel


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
    last_message_at: datetime | None = None
    message_count: int = 0
    unread_count: int = 0


class WrappedKeyResponse(BaseModel):
    encrypted_key: str
    key_version: int


class MessageCreate(SanitizedModel):
    ciphertext: str = Field(min_length=1, max_length=20_000_000)
    iv: str = Field(min_length=8, max_length=64)
    kind: str = Field(default="text", pattern="^(text|file)$")


class MessageDeletion(BaseModel):
    scope: str = Field(pattern="^(me|everyone)$")


class MessageStatusResponse(BaseModel):
    user_id: int
    status: str
    updated_at: datetime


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
    deleted_at: datetime | None = None
    created_at: datetime
    read_by: list[int] = []
    statuses: list[MessageStatusResponse] = []


class MessageList(BaseModel):
    items: list[MessageResponse]
    limit: int
    offset: int
