"""Provision the software-solutions company roster and credentials.

Nexus keeps the existing password hash from the database. The published
viewing accounts (Sales Director, Managers, Sales Agents) follow the requested
``firstname.lastname@clarity.com`` / ``Firstname@1234`` convention. The two new
IT Admin accounts receive their passwords from environment variables so no
Superadmin credential is stored in the repository or documentation.
"""

from __future__ import annotations

import os
import random
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.employee_id import EmployeeIdSequence
from app.models.user import User, UserRole
from .reset import PRESERVED_EMAIL

_AGENT_SLUGS = [
    "prachi_kumbhar",
    "aryan_nikam",
    "purva_patil",
    "tanvi_patil",
    "soham_mane",
    "omkar_bagade",
    "audumbar_sawant",
    "saish_patil",
    "shivraj_patil",
    "omkar_jadhav",
]

_USER_SPECS: list[dict[str, Any]] = [
    {
        "slug": "nexus",
        "email": PRESERVED_EMAIL,
        "full_name": "Nexus",
        "role": UserRole.IT_ADMIN,
        "job_title": "Chief Technology Officer",
        "hire_date": date(2021, 4, 12),
        "created_days_ago": 2050,
        "preserve_password": True,
    },
    {
        "slug": "rajvardhan_pilankar",
        "email": "rajvardhan.pilankar@clarity.com",
        "full_name": "Rajvardhan Pilankar",
        "role": UserRole.IT_ADMIN,
        "job_title": "Head of IT Administration",
        "hire_date": date(2022, 1, 10),
        "created_days_ago": 1760,
        "password_env": "WORKSPACE_RAJVARDHAN_PASSWORD",
    },
    {
        "slug": "swroop_waydende",
        "email": "swroop.waydende@clarity.com",
        "full_name": "Swroop Waydende",
        "role": UserRole.IT_ADMIN,
        "job_title": "IT Administration Manager",
        "hire_date": date(2023, 3, 6),
        "created_days_ago": 1380,
        "password_env": "WORKSPACE_SWROOP_PASSWORD",
    },
    {
        "slug": "anish_sontakke",
        "email": "anish.sontakke@clarity.com",
        "full_name": "Anish Sontakke",
        "role": UserRole.SALES_DIRECTOR,
        "job_title": "Sales Director",
        "hire_date": date(2021, 8, 16),
        "created_days_ago": 1540,
    },
    {
        "slug": "ritesh_deshpande",
        "email": "ritesh.deshpande@clarity.com",
        "full_name": "Ritesh Deshpande",
        "role": UserRole.SALES_MANAGER,
        "job_title": "Enterprise Sales Manager",
        "hire_date": date(2022, 2, 14),
        "created_days_ago": 1530,
    },
    {
        "slug": "karan_khabale",
        "email": "karan.khabale@clarity.com",
        "full_name": "Karan Khabale",
        "role": UserRole.SALES_MANAGER,
        "job_title": "Digital Sales Manager",
        "hire_date": date(2022, 6, 20),
        "created_days_ago": 1450,
    },
    {
        "slug": "prachi_kumbhar",
        "email": "prachi.kumbhar@clarity.com",
        "full_name": "Prachi Kumbhar",
        "role": UserRole.SALES_REPRESENTATIVE,
        "job_title": "Senior Account Executive - BFSI",
        "hire_date": date(2023, 4, 3),
        "created_days_ago": 1320,
    },
    {
        "slug": "aryan_nikam",
        "email": "aryan.nikam@clarity.com",
        "full_name": "Aryan Nikam",
        "role": UserRole.SALES_REPRESENTATIVE,
        "job_title": "Solutions Sales Specialist",
        "hire_date": date(2023, 9, 11),
        "created_days_ago": 1180,
    },
    {
        "slug": "purva_patil",
        "email": "purva.patil@clarity.com",
        "full_name": "Purva Patil",
        "role": UserRole.SALES_REPRESENTATIVE,
        "job_title": "Account Executive - Manufacturing",
        "hire_date": date(2024, 1, 8),
        "created_days_ago": 1020,
    },
    {
        "slug": "tanvi_patil",
        "email": "tanvi.patil@clarity.com",
        "full_name": "Tanvi Patil",
        "role": UserRole.SALES_REPRESENTATIVE,
        "job_title": "Account Executive - Healthcare",
        "hire_date": date(2024, 3, 18),
        "created_days_ago": 950,
    },
    {
        "slug": "soham_mane",
        "email": "soham.mane@clarity.com",
        "full_name": "Soham Mane",
        "role": UserRole.SALES_REPRESENTATIVE,
        "job_title": "Cloud Solutions Executive",
        "hire_date": date(2024, 7, 1),
        "created_days_ago": 820,
    },
    {
        "slug": "omkar_bagade",
        "email": "omkar.bagade@clarity.com",
        "full_name": "Omkar Bagade",
        "role": UserRole.SALES_REPRESENTATIVE,
        "job_title": "Enterprise Account Executive",
        "hire_date": date(2022, 11, 7),
        "created_days_ago": 1480,
    },
    {
        "slug": "audumbar_sawant",
        "email": "audumbar.sawant@clarity.com",
        "full_name": "Audumbar Sawant",
        "role": UserRole.SALES_REPRESENTATIVE,
        "job_title": "Cybersecurity Sales Specialist",
        "hire_date": date(2023, 5, 22),
        "created_days_ago": 1280,
    },
    {
        "slug": "saish_patil",
        "email": "saish.patil@clarity.com",
        "full_name": "Saish Patil",
        "role": UserRole.SALES_REPRESENTATIVE,
        "job_title": "Account Executive - SaaS",
        "hire_date": date(2024, 2, 5),
        "created_days_ago": 990,
    },
    {
        "slug": "shivraj_patil",
        "email": "shivraj.patil@clarity.com",
        "full_name": "Shivraj Patil",
        "role": UserRole.SALES_REPRESENTATIVE,
        "job_title": "Cloud & Data Sales Executive",
        "hire_date": date(2024, 6, 10),
        "created_days_ago": 840,
    },
    {
        "slug": "omkar_jadhav",
        "email": "omkar.jadhav@clarity.com",
        "full_name": "Omkar Jadhav",
        "role": UserRole.SALES_REPRESENTATIVE,
        "job_title": "Account Executive - Managed Services",
        "hire_date": date(2024, 8, 19),
        "created_days_ago": 770,
    },
]


def _random_phones(count: int) -> list[str]:
    """Generate stable, unique 10-digit Indian mobile numbers."""

    rng = random.Random(20261223)
    phones: list[str] = []
    seen: set[str] = set()
    while len(phones) < count:
        first = rng.choice("789")
        rest = "".join(str(rng.randrange(10)) for _ in range(9))
        number = first + rest
        if number not in seen:
            seen.add(number)
            phones.append(number)
    return phones


def _employee_prefix(role: str) -> str:
    return UserRole.EMPLOYEE_PREFIX[role]


def _viewing_password(spec: dict[str, Any]) -> str:
    first_name = spec["full_name"].split()[0]
    return f"{first_name}@1234"


def _password_for(spec: dict[str, Any]) -> str:
    env_name = spec.get("password_env")
    if env_name:
        value = os.getenv(env_name, "").strip()
        if not value:
            raise RuntimeError(
                f"Set {env_name} before seeding the {spec['full_name']} IT Admin account."
            )
        return value
    return _viewing_password(spec)


def provision_users(db: Session, context: dict[str, Any]) -> dict[str, User]:
    """Restore Nexus and create all requested accounts with role-based IDs."""

    now: datetime = context["now"]
    nexus_snapshot: dict[str, Any] | None = context.get("nexus_snapshot")
    if nexus_snapshot is None:
        raise RuntimeError(
            "The Nexus Superadmin account is missing. Create nexus@clarity.com "
            "before running the workspace seed so its password can be preserved."
        )

    year = now.year
    phones = iter(_random_phones(len(_USER_SPECS)))
    counters: dict[str, int] = {}
    users: dict[str, User] = {}

    for index, spec in enumerate(_USER_SPECS):
        role = spec["role"]
        if role in UserRole.AGENT_ROLES:
            assert spec["slug"] in _AGENT_SLUGS
        prefix = _employee_prefix(role)
        counters[prefix] = counters.get(prefix, 0) + 1
        employee_id = f"{prefix}-{year}-{counters[prefix]:05d}"

        if spec.get("preserve_password"):
            snapshot = nexus_snapshot
            restored_id = snapshot.get("employee_id") or ""
            if restored_id.startswith(f"SUP-{year}-"):
                employee_id = restored_id
                counters["SUP"] = max(counters["SUP"], int(restored_id[-5:]))
            user = User(
                email=PRESERVED_EMAIL,
                full_name=spec["full_name"],
                hashed_password=snapshot["hashed_password"],
                role=role,
                is_active=True,
                employee_id=employee_id,
                created_at=snapshot.get("created_at") or now - timedelta(days=spec["created_days_ago"]),
            )
        else:
            created_at = now - timedelta(days=spec["created_days_ago"])
            user = User(
                email=spec["email"],
                full_name=spec["full_name"],
                hashed_password=hash_password(_password_for(spec)),
                role=role,
                is_active=True,
                employee_id=employee_id,
                created_at=created_at,
            )

        user.full_name = spec["full_name"]
        user.job_title = spec["job_title"]
        user.phone = next(phones)
        user.hire_date = spec["hire_date"]
        user.failed_login_attempts = 0
        user.locked_until = None
        user.is_active = True
        user.onboarding_completed_at = user.created_at + timedelta(days=2)
        user.updated_at = now - timedelta(days=max(0, spec["created_days_ago"] - 5))
        db.add(user)
        db.flush()
        if not spec.get("preserve_password"):
            viewing = not spec.get("password_env")
            context.setdefault("credentials", {})[spec["slug"]] = {
                "email": user.email,
                **({"password": _viewing_password(spec)} if viewing else {}),
            }
        users[spec["slug"]] = user

    for prefix, used in counters.items():
        db.add(EmployeeIdSequence(prefix=prefix, year=year, next_value=used + 1))

    context["users"] = users
    context["user_order"] = [spec["slug"] for spec in _USER_SPECS]
    db.flush()
    return users
