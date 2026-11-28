"""Create the three demo accounts for manual testing (idempotent).

Run against a local/non-production database after `alembic upgrade head`:

    .\venv\Scripts\python.exe scripts\create_demo_accounts.py

Re-running resets passwords, roles, activation, team, and reporting lines.
"""

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.team import Team, UserTeam
from app.models.user import User, UserRole
from app.services.employee_ids import ensure_employee_id

TEAM_NAME = "Demo Sales Team"

ACCOUNTS = (
    {
        "email": "superadmin@clarity.test",
        "full_name": "Demo Superadmin",
        "password": "SuperAdmin!2026",
        "role": UserRole.IT_ADMIN,
    },
    {
        "email": "manager@clarity.test",
        "full_name": "Demo Manager",
        "password": "Manager!2026",
        "role": UserRole.ADMIN,
    },
    {
        "email": "agent@clarity.test",
        "full_name": "Demo Agent",
        "password": "Agent!2026",
        "role": UserRole.SALES_REPRESENTATIVE,
    },
)


def upsert(db, spec: dict, team_id: int, manager_id: int | None = None) -> User:
    user = db.query(User).filter(User.email == spec["email"]).first()
    if not user:
        user = User(
            email=spec["email"],
            full_name=spec["full_name"],
            hashed_password=hash_password(spec["password"]),
            role=spec["role"],
        )
        db.add(user)
        db.flush()
    user.full_name = spec["full_name"]
    user.hashed_password = hash_password(spec["password"])
    user.role = spec["role"]
    user.is_active = True
    user.failed_login_attempts = 0
    user.locked_until = None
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
            team = Team(name=TEAM_NAME, department="Sales", description="Demo team for local testing")
            db.add(team)
            db.flush()

        superadmin = upsert(db, ACCOUNTS[0], team.id)
        manager = upsert(db, ACCOUNTS[1], team.id)
        agent = upsert(db, ACCOUNTS[2], team.id, manager.id)
        db.commit()
        for user in (superadmin, manager, agent):
            db.refresh(user)

        print("Demo accounts ready:")
        for spec, user in zip(ACCOUNTS, (superadmin, manager, agent)):
            print(f"  {user.role_label:<12} {spec['email']:<28} {spec['password']:<18} {user.employee_id}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
