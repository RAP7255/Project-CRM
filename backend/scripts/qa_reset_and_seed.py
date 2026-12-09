"""Development-only database reset and QA user seeding.

This script:
1. Refuses to run unless the database is local and the environment is development.
2. Records pre-reset row counts.
3. Truncates every application data table (keeping the schema and Alembic state).
4. Creates the requested Superadmin, two Managers, two teams, and ten agents.

Run from backend/:
    .\\venv\\Scripts\\python.exe scripts\\qa_reset_and_seed.py
"""

from __future__ import annotations

import json
import os
import random
import sys
from datetime import datetime
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import inspect, text

from app.core.config import get_settings
from app.core.database import SessionLocal, engine
from app.core.security import hash_password
from app.models.team import Team, UserTeam
from app.models.user import User, UserRole
from app.services.employee_ids import ensure_employee_id

DOCS = BACKEND_ROOT.parent / "docs"
PRESERVED_TABLES = {"alembic_version"}

SUPERADMIN = {
    "name": "Nexus",
    "email": "nexus@clarity.com",
    "password": "nexus@123",
}

MANAGERS = [
    {
        "name": "Ritesh Deshpande",
        "email": "ritesh.deshpande@clarity.com",
        "password": "ritesh@123",
        "team": "Ritesh Sales Team",
    },
    {
        "name": "Karan Khabale",
        "email": "karan.khabale@clarity.com",
        "password": "karan@123",
        "team": "Karan Sales Team",
    },
]

AGENTS = [
    ("Anish", "Sontakke", "ritesh.deshpande@clarity.com"),
    ("Prassana", "Kekare", "ritesh.deshpande@clarity.com"),
    ("Ojas", "Jadhav", "ritesh.deshpande@clarity.com"),
    ("Saish", "Patil", "ritesh.deshpande@clarity.com"),
    ("Shivraj", "Patil", "ritesh.deshpande@clarity.com"),
    ("Omkar", "Jadhav", "karan.khabale@clarity.com"),
    ("Swaroop", "Wydende", "karan.khabale@clarity.com"),
    ("Aditi", "Kulkarni", "karan.khabale@clarity.com"),
    ("Sneha", "Deshmukh", "karan.khabale@clarity.com"),
    ("Priya", "Shinde", "karan.khabale@clarity.com"),
]


def assert_development_database() -> None:
    settings = get_settings()
    url = str(engine.url)
    if settings.environment.lower() not in {"development", "dev", "local", "testing"}:
        raise SystemExit(f"Refusing to reset non-development environment: {settings.environment}")
    if not any(host in url for host in ("localhost", "127.0.0.1")):
        raise SystemExit(f"Refusing to reset a non-local database: {url}")
    if url.endswith("/ai-crm") is False:
        raise SystemExit(f"Refusing to reset an unexpected database: {url}")


def row_counts() -> dict[str, int]:
    inspector = inspect(engine)
    counts: dict[str, int] = {}
    with engine.connect() as connection:
        for table in inspector.get_table_names():
            if table in PRESERVED_TABLES:
                continue
            counts[table] = int(connection.execute(text(f'SELECT COUNT(*) FROM "{table}"')).scalar() or 0)
    return counts


def truncate_all_data() -> list[str]:
    inspector = inspect(engine)
    tables = [table for table in inspector.get_table_names() if table not in PRESERVED_TABLES]
    quoted = ", ".join(f'"{table}"' for table in tables)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE"))
    return tables


def unique_phone(existing: set[str]) -> str:
    while True:
        phone = str(random.SystemRandom().randint(6_000_000_000, 9_999_999_999))
        if phone not in existing:
            existing.add(phone)
            return phone


def add_user(
    db,
    *,
    name: str,
    email: str,
    password: str,
    role: str,
    team_id: int | None = None,
    manager_id: int | None = None,
    phone: str | None = None,
) -> User:
    user = User(
        full_name=name,
        email=email,
        hashed_password=hash_password(password),
        role=role,
        is_active=True,
        team_id=team_id,
        manager_id=manager_id,
        phone=phone,
        job_title="Sales Agent" if role == UserRole.SALES_REPRESENTATIVE else "Sales Manager" if role == UserRole.SALES_MANAGER else "Superadmin",
    )
    db.add(user)
    db.flush()
    ensure_employee_id(db, user)
    if team_id is not None:
        db.add(UserTeam(user_id=user.id, team_id=team_id, is_primary=True))
    return user


def main() -> None:
    assert_development_database()
    DOCS.mkdir(parents=True, exist_ok=True)

    before = row_counts()
    (DOCS / "qa_pre_reset_counts.json").write_text(json.dumps(before, indent=2), encoding="utf-8")

    tables = truncate_all_data()
    after = row_counts()

    db = SessionLocal()
    try:
        nexus = add_user(
            db,
            name=SUPERADMIN["name"],
            email=SUPERADMIN["email"],
            password=SUPERADMIN["password"],
            role=UserRole.IT_ADMIN,
        )

        managers: dict[str, User] = {}
        teams: dict[str, Team] = {}
        for specification in MANAGERS:
            team = Team(name=specification["team"], department="Sales", description=f"{specification['name']} sales team")
            db.add(team)
            db.flush()
            manager = add_user(
                db,
                name=specification["name"],
                email=specification["email"],
                password=specification["password"],
                role=UserRole.SALES_MANAGER,
                team_id=team.id,
            )
            team.manager_id = manager.id
            managers[specification["email"]] = manager
            teams[specification["email"]] = team
            db.flush()

        phones: set[str] = set()
        agents: list[User] = []
        for first_name, last_name, manager_email in AGENTS:
            manager = managers[manager_email]
            team = teams[manager_email]
            agent = add_user(
                db,
                name=f"{first_name} {last_name}",
                email=f"{first_name.lower()}.{last_name.lower()}@clarity.com",
                password=f"{first_name.lower()}@123",
                role=UserRole.SALES_REPRESENTATIVE,
                team_id=team.id,
                manager_id=manager.id,
                phone=unique_phone(phones),
            )
            agents.append(agent)

        db.commit()

        summary = {
            "reset_at": datetime.utcnow().isoformat(),
            "environment": get_settings().environment,
            "database": engine.url.render_as_string(hide_password=True),
            "tables_truncated": tables,
            "before": before,
            "after": after,
            "superadmin": {"name": nexus.full_name, "email": nexus.email, "employee_id": nexus.employee_id},
            "managers": [
                {"name": user.full_name, "email": user.email, "employee_id": user.employee_id, "team": teams[user.email].name}
                for user in managers.values()
            ],
            "agents": [
                {
                    "name": user.full_name,
                    "email": user.email,
                    "employee_id": user.employee_id,
                    "phone": user.phone,
                    "manager": db.get(User, user.manager_id).full_name if user.manager_id else None,
                    "team": db.get(Team, user.team_id).name if user.team_id else None,
                }
                for user in agents
            ],
        }
        (DOCS / "qa_seed_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(json.dumps(summary, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()
