from datetime import date, datetime

from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, String

from app.core.database import Base


class UserRole:
    """The active roles in the product.

    ``sales_director`` is the corporate leadership role above Manager: it has
    read/write access to every team's customer records for analysis and
    coaching, plus audit, reporting, and security oversight. ``sales_manager``
    and ``admin`` are the same Manager capability and both values are accepted
    for backward compatibility. ``hr_admin`` and ``viewer`` are legacy values;
    they are never active and exist only so old database rows can be migrated
    safely.
    """

    IT_ADMIN = "it_admin"
    SALES_DIRECTOR = "sales_director"
    ADMIN = "admin"
    SALES_MANAGER = "sales_manager"
    SALES_REPRESENTATIVE = "sales_representative"

    # Accepted aliases for the Manager role (existing data).
    SALES_ADMIN = "sales_admin"

    # Legacy, inactive roles.
    HR_ADMIN = "hr_admin"
    VIEWER = "viewer"

    ALL = (IT_ADMIN, SALES_DIRECTOR, ADMIN, SALES_MANAGER, SALES_REPRESENTATIVE)
    DIRECTOR_ROLES = (SALES_DIRECTOR,)
    MANAGER_ROLES = (ADMIN, SALES_MANAGER, SALES_ADMIN)
    SYSTEM_ADMIN_ROLES = (IT_ADMIN,)
    AGENT_ROLES = (SALES_REPRESENTATIVE,)
    BUSINESS_ROLES = DIRECTOR_ROLES + MANAGER_ROLES + AGENT_ROLES
    LEGACY_ROLES = (HR_ADMIN, VIEWER)

    USER_ADMIN_ROLES = (IT_ADMIN,)
    OVERSIGHT_ROLES = (IT_ADMIN, SALES_DIRECTOR)
    SALES_OVERSIGHT_ROLES = DIRECTOR_ROLES + MANAGER_ROLES

    EMPLOYEE_PREFIX = {
        IT_ADMIN: "SUP",
        SALES_DIRECTOR: "DIR",
        ADMIN: "MGR",
        SALES_MANAGER: "MGR",
        SALES_ADMIN: "MGR",
        SALES_REPRESENTATIVE: "AGT",
    }

    LABELS = {
        IT_ADMIN: "Superadmin",
        SALES_DIRECTOR: "Sales Director",
        ADMIN: "Manager",
        SALES_MANAGER: "Manager",
        SALES_ADMIN: "Manager",
        SALES_REPRESENTATIVE: "Sales Agent",
        HR_ADMIN: "Legacy HR (inactive)",
        VIEWER: "Legacy Viewer (inactive)",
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
    onboarding_completed_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    @property
    def role_label(self) -> str:
        return UserRole.LABELS.get(self.role, self.role)
