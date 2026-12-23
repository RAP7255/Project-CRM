"""Create or update the Sales Director account from environment variables.

The Sales Director is a corporate-hierarchy role above Manager. This script
provisions the seeded workspace viewing account directly in the database,
because the normal production password policy rejects shorter legacy-style
viewing passwords. Set:

    DIRECTOR_EMAIL      (default: anish.sontakke@clarity.com)
    DIRECTOR_PASSWORD   (required, e.g. Anish@1234)
    DIRECTOR_NAME       (default: Anish Sontakke)

Run from backend/ with the project's virtualenv Python, pointing DATABASE_URL at
the target database.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.database import SessionLocal, engine
from app.core.security import hash_password
from app.models.user import User, UserRole
from app.services.employee_ids import ensure_employee_id

email = os.getenv("DIRECTOR_EMAIL", "anish.sontakke@clarity.com").strip().lower()
password = os.getenv("DIRECTOR_PASSWORD", "").strip()
name = os.getenv("DIRECTOR_NAME", "Anish Sontakke").strip()

if not email or len(password) < 8:
    raise SystemExit("Set DIRECTOR_PASSWORD (8+ characters) and optionally DIRECTOR_EMAIL / DIRECTOR_NAME.")

db = SessionLocal()
try:
    existing = db.query(User).filter(User.email == email).first()
    created = existing is None
    user = existing
    if user is None:
        user = User(
            email=email,
            full_name=name,
            hashed_password=hash_password(password),
            role=UserRole.SALES_DIRECTOR,
        )
        db.add(user)
        db.flush()
    else:
        user.full_name = name
        user.role = UserRole.SALES_DIRECTOR
        user.is_active = True
        user.failed_login_attempts = 0
        user.locked_until = None
        user.hashed_password = hash_password(password)
    ensure_employee_id(db, user)
    db.commit()
    db.refresh(user)
    action = "created" if created else "updated"
    print(
        f"Sales Director {action}: {user.full_name} <{user.email}> "
        f"role={user.role} employee_id={user.employee_id} active={user.is_active} "
        f"db_host={engine.url.host} db={engine.url.database}"
    )
finally:
    db.close()
