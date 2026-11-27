from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Integer, String
from app.core.database import Base


class UserRole:
    ADMIN = "admin"
    SALES_MANAGER = "sales_manager"
    SALES_REPRESENTATIVE = "sales_representative"
    VIEWER = "viewer"

    ALL = (ADMIN, SALES_MANAGER, SALES_REPRESENTATIVE, VIEWER)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)

    email = Column(
        String(255),
        unique=True,
        nullable=False,
        index=True,
    )

    full_name = Column(
        String(255),
        nullable=False,
    )

    hashed_password = Column(
        String(255),
        nullable=False,
    )

    is_active = Column(
        Boolean,
        default=True,
        nullable=False,
    )

    role = Column(String(50), default=UserRole.SALES_REPRESENTATIVE, nullable=False)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )
