from datetime import datetime
from enum import Enum

from sqlalchemy import Boolean, Column, DateTime, Enum as SqlEnum, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base


class ActivityType(str, Enum):
    CALL = "call"
    EMAIL = "email"
    MEETING = "meeting"
    WHATSAPP = "whatsapp"
    DEMO = "demo"
    TASK = "task"
    FOLLOW_UP = "follow_up"
    NOTE = "note"
    ATTACHMENT = "attachment"


class ActivityVisibility(str, Enum):
    PRIVATE = "private"
    SHARED = "shared"


class Activity(Base):
    __tablename__ = "activities"

    id = Column(Integer, primary_key=True)
    type = Column(SqlEnum(ActivityType, native_enum=False, length=30), nullable=False)
    subject = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    due_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    is_completed = Column(Boolean, default=False, nullable=False)
    lead_id = Column(Integer, ForeignKey("leads.id"), nullable=True)
    contact_id = Column(Integer, ForeignKey("contacts.id"), nullable=True)
    opportunity_id = Column(Integer, ForeignKey("opportunities.id"), nullable=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=True, index=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    visibility = Column(String(20), default=ActivityVisibility.SHARED.value, nullable=False, index=True)
    outcome = Column(String(120), nullable=True)
    pain_points = Column(Text, nullable=True)
    objections = Column(Text, nullable=True)
    budget_signal = Column(String(120), nullable=True)
    decision_maker = Column(String(255), nullable=True)
    next_action = Column(Text, nullable=True)
    follow_up_at = Column(DateTime, nullable=True, index=True)
    interaction_at = Column(DateTime, nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    attachments = relationship("Attachment", back_populates="activity", cascade="all, delete-orphan")

    @property
    def attachment_count(self) -> int:
        return len(self.attachments)


class Attachment(Base):
    __tablename__ = "attachments"

    id = Column(Integer, primary_key=True)
    activity_id = Column(Integer, ForeignKey("activities.id"), nullable=False, index=True)
    uploaded_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    original_name = Column(String(255), nullable=False)
    stored_name = Column(String(255), nullable=False, unique=True)
    content_type = Column(String(120), nullable=True)
    size_bytes = Column(Integer, nullable=False)
    checksum = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    activity = relationship("Activity", back_populates="attachments")
