from datetime import date, datetime

from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, String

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

    LABELS = {
        IT_ADMIN: "IT Admin",
        HR_ADMIN: "HR Admin",
        SALES_ADMIN: "Sales Admin",
        ADMIN: "Administrator",
        SALES_MANAGER: "Sales Manager",
        SALES_REPRESENTATIVE: "Sales Agent",
        VIEWER: "Viewer",
    }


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
    territory_id = Column(Integer, ForeignKey("territories.id"), nullable=True, index=True)
    job_title = Column(String(120), nullable=True)
    phone = Column(String(50), nullable=True)
    employee_id = Column(String(50), nullable=True, index=True)
    hire_date = Column(Date, nullable=True)
    last_login_at = Column(DateTime, nullable=True)
    failed_login_attempts = Column(Integer, default=0, nullable=False)
    locked_until = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    @property
    def role_label(self) -> str:
        return UserRole.LABELS.get(self.role, self.role)
