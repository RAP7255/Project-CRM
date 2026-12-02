from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy.orm import Query, Session

from app.models.user import User, UserRole

# The product has exactly three active roles. Business data is never
# unrestricted: managers see their team and agents see only their own records.
SYSTEM_ADMIN_ROLES = UserRole.SYSTEM_ADMIN_ROLES
MANAGER_ROLES = UserRole.MANAGER_ROLES
AGENT_ROLES = UserRole.AGENT_ROLES
BUSINESS_ROLES = UserRole.BUSINESS_ROLES
LEGACY_ROLES = UserRole.LEGACY_ROLES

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


def can_manage_team_data(user: User) -> bool:
    return user.role in MANAGER_ROLES


def can_read_all(user: User) -> bool:
    """No role has unrestricted access to customer data."""

    return False


def has_business_access(user: User) -> bool:
    return user.role in BUSINESS_ROLES


def team_member_ids(db: Session, user: User) -> list[int]:
    """Ids visible to a manager: their own record and their assigned team only.

    A direct-report relationship alone must not bridge teams. This prevents a
    manager who is accidentally selected as a user's manager from seeing
    customer records owned by another manager's team.
    """

    from sqlalchemy import or_

    conditions = [User.id == user.id]
    if user.team_id is not None:
        conditions.append(User.team_id == user.team_id)
    else:
        # Legacy managers without a team retain direct-report visibility until
        # a Superadmin assigns them to a team.
        conditions.append(User.manager_id == user.id)
    return [row[0] for row in db.query(User.id).filter(or_(*conditions)).all()]


def visible_owner_ids(db: Session, user: User) -> list[int] | None:
    """Owner ids the user may read. Never returns ``None``: nobody reads all."""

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
    return user.role in MANAGER_ROLES or user.role in SYSTEM_ADMIN_ROLES


def resolve_owner(db: Session, user: User, requested_owner_id: int | None) -> int:
    """Resolve the owner for a new record, enforcing role-scoped assignment."""

    if requested_owner_id is None or requested_owner_id == user.id:
        return user.id
    target = db.get(User, requested_owner_id)
    if not target or not target.is_active:
        raise ValueError("Active owner not found")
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
