from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String
from app.core.database import Base


class UserRole:
    IT_ADMIN = "it_admin"
    HR_ADMIN = "hr_admin"
    SALES_ADMIN = "sales_admin"
    ADMIN = "admin"
    SALES_MANAGER = "sales_manager"
    SALES_REPRESENTATIVE = "sales_representative"
    VIEWER = "viewer"

    ALL = (IT_ADMIN, HR_ADMIN, SALES_ADMIN, ADMIN, SALES_MANAGER, SALES_REPRESENTATIVE, VIEWER)
    USER_ADMIN_ROLES = (IT_ADMIN, ADMIN)
    SALES_OVERSIGHT_ROLES = (IT_ADMIN, SALES_ADMIN, ADMIN, SALES_MANAGER)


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
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=True, index=True)
    manager_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )
