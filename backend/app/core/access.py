from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy.orm import Query, Session

from app.models.user import User, UserRole

# Business data is never unrestricted for Superadmin, managers, or agents.
# Managers see their team; agents see only their own records. The Sales
# Director is the corporate leadership role above Manager: it can analyse and
# coach across every business team while private notes stay author-only.
SYSTEM_ADMIN_ROLES = UserRole.SYSTEM_ADMIN_ROLES
DIRECTOR_ROLES = UserRole.DIRECTOR_ROLES
MANAGER_ROLES = UserRole.MANAGER_ROLES
AGENT_ROLES = UserRole.AGENT_ROLES
BUSINESS_ROLES = UserRole.BUSINESS_ROLES
LEGACY_ROLES = UserRole.LEGACY_ROLES
OVERSIGHT_ROLES = UserRole.OVERSIGHT_ROLES
SALES_OVERSIGHT_ROLES = UserRole.SALES_OVERSIGHT_ROLES

# Roles allowed to create or edit customer records.
WRITE_ROLES = BUSINESS_ROLES
# Private notes remain author-only; no oversight role can read them.
NOTE_OVERSIGHT_ROLES = ()


def is_read_only(user: User) -> bool:
    return user.role in SYSTEM_ADMIN_ROLES or user.role in LEGACY_ROLES


def can_write_customers(user: User) -> bool:
    return user.role in WRITE_ROLES


def can_manage_system(user: User) -> bool:
    return user.role in SYSTEM_ADMIN_ROLES


def is_director(user: User) -> bool:
    return user.role in DIRECTOR_ROLES


def can_manage_team_data(user: User) -> bool:
    return user.role in MANAGER_ROLES or user.role in DIRECTOR_ROLES


def can_read_all(user: User) -> bool:
    """The Sales Director reads every business team; nobody else reads all."""

    return user.role in DIRECTOR_ROLES


def has_business_access(user: User) -> bool:
    return user.role in BUSINESS_ROLES


def team_member_ids(db: Session, user: User) -> list[int]:
    """Owner ids inside the user's management scope.

    A manager sees their own record and their assigned team only. A direct
    report relationship alone must not bridge teams, which prevents a manager
    accidentally selected as a user's manager from seeing records owned by
    another manager's team. A Sales Director sees every business-role user,
    including records left behind by deactivated agents and managers, while
    system-admin and legacy accounts never become customer-data owners.
    """

    from sqlalchemy import or_

    if user.role in DIRECTOR_ROLES:
        return [
            row[0]
            for row in db.query(User.id)
            .filter(User.role.in_(BUSINESS_ROLES))
            .order_by(User.id)
            .all()
        ]

    conditions = [User.id == user.id]
    if user.team_id is not None:
        conditions.append(User.team_id == user.team_id)
    else:
        # Legacy managers without a team retain direct-report visibility until
        # a Superadmin assigns them to a team.
        conditions.append(User.manager_id == user.id)
    return [row[0] for row in db.query(User.id).filter(or_(*conditions)).all()]


def visible_owner_ids(db: Session, user: User) -> list[int] | None:
    """Owner ids the user may read. Never returns ``None``.

    A director-scoped analytics view may carry an explicit ``_scope_owner_ids``
    override (a subset of the director's own scope) so reports and dashboards
    can be filtered by team, manager, or individual without weakening roles.
    """

    if user.role in DIRECTOR_ROLES:
        override = getattr(user, "_scope_owner_ids", None)
        if override is not None:
            return [int(owner_id) for owner_id in override]
        return team_member_ids(db, user)
    if user.role in SYSTEM_ADMIN_ROLES or user.role in LEGACY_ROLES:
        return []
    if user.role in MANAGER_ROLES:
        return team_member_ids(db, user)
    if user.role in AGENT_ROLES:
        return [user.id]
    return []


def can_access_owner(db: Session, user: User, owner_id: int | None) -> bool:
    return owner_id in visible_owner_ids(db, user)


def apply_owner_scope(query: Query, owner_column, db: Session, user: User) -> Query:
    return query.filter(owner_column.in_(visible_owner_ids(db, user)))


def can_view_private_note(user: User, author_id: int | None) -> bool:
    """Private notes are author-only unless a documented break-glass policy applies."""

    return author_id is not None and author_id == user.id


def apply_activity_visibility(query, model, user: User):
    """Hide private notes from everyone except their author."""

    from sqlalchemy import or_

    return query.filter(or_(model.visibility != "private", model.owner_id == user.id))


def can_manage_team(user: User) -> bool:
    return (
        user.role in MANAGER_ROLES
        or user.role in DIRECTOR_ROLES
        or user.role in SYSTEM_ADMIN_ROLES
    )


def resolve_owner(db: Session, user: User, requested_owner_id: int | None) -> int:
    """Resolve the owner for a new record, enforcing role-scoped assignment.

    Managers may assign within their team. The Sales Director may assign any
    active business-role owner across the company. Agents always own their own
    records.
    """

    if requested_owner_id is None or requested_owner_id == user.id:
        return user.id
    target = db.get(User, requested_owner_id)
    if not target or not target.is_active or target.role not in BUSINESS_ROLES:
        raise ValueError("Active owner not found")
    if user.role in DIRECTOR_ROLES:
        return target.id
    if user.role in MANAGER_ROLES and requested_owner_id in team_member_ids(db, user):
        return target.id
    raise PermissionError("You cannot assign records to this user")


def require_business_access(user: User) -> User:
    """Dependency guard: Superadmin and legacy roles never see business data."""

    if not has_business_access(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account cannot access customer data",
        )
    return user


class ScopeUser:
    """Read-only view of a director with an explicit owner-id subset.

    Analytics and report services resolve owner scope through the shared access
    helpers, so a filter can only narrow the director's own scope. The wrapper
    keeps the director's role and identity for audit metadata and headers.
    """

    def __init__(self, base: User, owner_ids: list[int], label: str | None = None):
        self.id = base.id
        self.email = base.email
        self.full_name = base.full_name
        self.role = base.role
        self.role_label = base.role_label
        self.team_id = getattr(base, "team_id", None)
        self.manager_id = getattr(base, "manager_id", None)
        self.is_active = getattr(base, "is_active", True)
        self._scope_owner_ids = [int(owner_id) for owner_id in owner_ids]
        self._scope_label = label
