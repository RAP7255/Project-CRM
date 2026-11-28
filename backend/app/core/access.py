from __future__ import annotations

from sqlalchemy.orm import Query, Session

from app.models.user import User, UserRole

# Roles that may read every customer record. IT/HR are read-only observers.
READ_ALL_ROLES = (
    UserRole.IT_ADMIN,
    UserRole.HR_ADMIN,
    UserRole.SALES_ADMIN,
    UserRole.ADMIN,
)
TEAM_SCOPE_ROLES = (UserRole.SALES_MANAGER,)
# Roles allowed to create or edit customer records.
WRITE_ROLES = (
    UserRole.ADMIN,
    UserRole.SALES_ADMIN,
    UserRole.SALES_MANAGER,
    UserRole.SALES_REPRESENTATIVE,
)
# Roles allowed to read private notes (author only is enforced separately).
NOTE_OVERSIGHT_ROLES = ()


def is_read_only(user: User) -> bool:
    return user.role in (UserRole.HR_ADMIN, UserRole.IT_ADMIN, UserRole.VIEWER)


def can_write_customers(user: User) -> bool:
    return user.role in WRITE_ROLES


def can_read_all(user: User) -> bool:
    return user.role in READ_ALL_ROLES


def team_member_ids(db: Session, user: User) -> list[int]:
    """Ids visible to a manager: self, direct reports, and same-team members."""

    query = db.query(User.id).filter(User.id == user.id)
    conditions = []
    if user.team_id is not None:
        conditions.append(User.team_id == user.team_id)
    conditions.append(User.manager_id == user.id)
    from sqlalchemy import or_

    query = db.query(User.id).filter(or_(*conditions))
    return [row[0] for row in query.all()]


def visible_owner_ids(db: Session, user: User) -> list[int] | None:
    """Return owner ids the user may read, or ``None`` for unrestricted access."""

    if can_read_all(user):
        return None
    if user.role in TEAM_SCOPE_ROLES:
        return team_member_ids(db, user)
    return [user.id]


def can_access_owner(db: Session, user: User, owner_id: int | None) -> bool:
    owners = visible_owner_ids(db, user)
    return owners is None or owner_id in owners


def apply_owner_scope(query: Query, owner_column, db: Session, user: User) -> Query:
    owners = visible_owner_ids(db, user)
    if owners is not None:
        query = query.filter(owner_column.in_(owners))
    return query


def can_view_private_note(user: User, author_id: int | None) -> bool:
    """Private notes are author-only unless a documented break-glass policy applies."""

    return author_id is not None and author_id == user.id


def apply_activity_visibility(query, model, user: User):
    """Hide private notes from everyone except their author."""

    from sqlalchemy import or_

    return query.filter(or_(model.visibility != "private", model.owner_id == user.id))


def can_manage_team(user: User) -> bool:
    return user.role in (UserRole.ADMIN, UserRole.SALES_ADMIN, UserRole.IT_ADMIN, UserRole.SALES_MANAGER)


def resolve_owner(db: Session, user: User, requested_owner_id: int | None) -> int:
    """Resolve the owner for a new record, enforcing reassignment permissions."""

    if requested_owner_id is None or requested_owner_id == user.id:
        return user.id
    target = db.get(User, requested_owner_id)
    if not target or not target.is_active:
        raise ValueError("Active owner not found")
    if user.role in (UserRole.ADMIN, UserRole.SALES_ADMIN):
        return target.id
    if user.role in TEAM_SCOPE_ROLES and requested_owner_id in team_member_ids(db, user):
        return target.id
    raise PermissionError("You cannot assign records to this user")

