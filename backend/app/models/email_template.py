from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text

from app.core.database import Base


class EmailTemplate(Base):
    """An admin-customised email template.

    Only customised templates are stored. Missing rows fall back to the
    versioned Clarity defaults in ``app.services.email_templates``, and
    deleting a row resets that template to its default.
    """

    __tablename__ = "email_templates"

    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(64), unique=True, nullable=False, index=True)
    subject = Column(String(255), nullable=False)
    html_body = Column(Text, nullable=False)
    updated_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )
