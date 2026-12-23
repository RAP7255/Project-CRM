"""Employee ID generation and validation.

Format: ``{ROLE}-{YEAR}-{NNNNN}`` — SUP (Superadmin), DIR (Sales Director),
MGR (Manager), AGT (Sales Agent). IDs are immutable and unique; the value is
also the first input to the per-user chat key derivation.
"""

from __future__ import annotations

import re
from datetime import datetime

from sqlalchemy.orm import Session

from app.models.employee_id import EmployeeIdSequence
from app.models.user import User, UserRole

EMPLOYEE_ID_PATTERN = re.compile(r"^(SUP|DIR|MGR|AGT)-(\d{4})-(\d{5})$")


def prefix_for_role(role: str) -> str:
    prefix = UserRole.EMPLOYEE_PREFIX.get(role)
    if not prefix:
        raise ValueError("Role does not have an employee ID prefix")
    return prefix


def validate_employee_id(value: str, role: str | None = None) -> str:
    match = EMPLOYEE_ID_PATTERN.fullmatch((value or "").strip().upper())
    if not match:
        raise ValueError("Employee ID must look like SUP-2026-00001")
    if role and match.group(1) != prefix_for_role(role):
        raise ValueError("Employee ID prefix does not match the role")
    return match.group(0)


def generate_employee_id(db: Session, role: str, created_at: datetime | None = None) -> str:
    prefix = prefix_for_role(role)
    year = (created_at or datetime.utcnow()).year
    sequence = db.get(EmployeeIdSequence, (prefix, year))
    if sequence is None:
        sequence = EmployeeIdSequence(prefix=prefix, year=year, next_value=1)
        db.add(sequence)
        db.flush()
    for _ in range(1000):
        value = f"{prefix}-{year}-{sequence.next_value:05d}"
        sequence.next_value += 1
        if not db.query(User.id).filter(User.employee_id == value).first():
            return value
    raise RuntimeError("Could not allocate a unique employee ID")


def ensure_employee_id(db: Session, user: User) -> str:
    if user.employee_id:
        try:
            return validate_employee_id(user.employee_id, user.role)
        except ValueError:
            pass
    user.employee_id = generate_employee_id(db, user.role, user.created_at or datetime.utcnow())
    db.flush()
    return user.employee_id
