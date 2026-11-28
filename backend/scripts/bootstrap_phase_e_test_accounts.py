"""Create deterministic local test accounts for Phase A-E acceptance testing.

Run only against a non-production database after `alembic upgrade head`:

    .\venv\Scripts\python.exe scripts\bootstrap_phase_e_test_accounts.py

The script is idempotent: re-running it resets the three test-account passwords,
roles, activation status, team membership, and agent reporting line.
"""

import sys
from pathlib import Path

# Permit direct execution from backend/scripts on Windows and Unix shells.
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.team import Team, UserTeam
from app.models.user import User, UserRole
from app.services.employee_ids import ensure_employee_id

TEAM_NAME = "Phase E QA Sales"

ACCOUNTS = (
    {
        "email": "superadmin.phasee@clarity.test",
        "full_name": "Phase E Super Admin",
        "password": "SuperAdmin!2026CRM",
        "role": UserRole.IT_ADMIN,
    },
    {
        "email": "admin.phasee@clarity.test",
        "full_name": "Phase E Manager",
        "password": "SalesAdmin!2026CRM",
        "role": UserRole.ADMIN,
    },
    {
        "email": "agent.phasee@clarity.test",
        "full_name": "Phase E Sales Agent",
        "password": "Agent!2026CRM",
        "role": UserRole.SALES_REPRESENTATIVE,
    },
)


def upsert_user(db, specification: dict, team_id: int, manager_id: int | None = None) -> User:
    user = db.query(User).filter(User.email == specification["email"]).first()
    if not user:
        # `hashed_password` is NOT NULL, so include it before the flush used to
        # obtain the new user's primary key for team membership.
        user = User(
            email=specification["email"],
            full_name=specification["full_name"],
            hashed_password=hash_password(specification["password"]),
        )
        db.add(user)
        db.flush()
    user.full_name = specification["full_name"]
    user.hashed_password = hash_password(specification["password"])
    user.role = specification["role"]
    user.is_active = True
    user.team_id = team_id
    user.manager_id = manager_id
    membership = (
        db.query(UserTeam)
        .filter(UserTeam.user_id == user.id, UserTeam.team_id == team_id)
        .first()
    )
    if not membership:
        db.add(UserTeam(user_id=user.id, team_id=team_id, is_primary=True))
    ensure_employee_id(db, user)
    return user


def main() -> None:
    db = SessionLocal()
    try:
        team = db.query(Team).filter(Team.name == TEAM_NAME).first()
        if not team:
            team = Team(name=TEAM_NAME, department="Sales", description="Local Phase A-E acceptance-test team")
            db.add(team)
            db.flush()

        super_admin = upsert_user(db, ACCOUNTS[0], team.id)
        sales_admin = upsert_user(db, ACCOUNTS[1], team.id, super_admin.id)
        upsert_user(db, ACCOUNTS[2], team.id, sales_admin.id)
        db.commit()
        print("Phase A-E test accounts are ready.")
        for account in ACCOUNTS:
            print(f"{account['role']}: {account['email']}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
