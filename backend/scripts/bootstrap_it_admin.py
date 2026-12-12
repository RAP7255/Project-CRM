"""Create or promote an IT Admin from environment variables.

Set BOOTSTRAP_ADMIN_EMAIL, BOOTSTRAP_ADMIN_PASSWORD, and optionally
BOOTSTRAP_ADMIN_NAME, then run this script from backend/.
"""
import os
import sys
from pathlib import Path

# Allow `python scripts/bootstrap_it_admin.py` from backend/ without requiring
# PYTHONPATH or an editable install.
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.database import SessionLocal, engine
from app.core.security import hash_password
from app.models.user import User, UserRole

# Strip surrounding whitespace/newlines that secrets often pick up, so the
# stored password matches what a human types at the login form.
email = os.getenv("BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
password = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "").strip()
name = os.getenv("BOOTSTRAP_ADMIN_NAME", "IT Administrator").strip()

if not email or len(password) < 8:
    raise SystemExit("Set BOOTSTRAP_ADMIN_EMAIL and a password of at least 8 characters.")

db = SessionLocal()
try:
    user = db.query(User).filter(User.email == email).first()
    created = user is None
    if user:
        user.role = UserRole.IT_ADMIN
        user.is_active = True
        # Re-running the bootstrap must also recover a locked-out account,
        # otherwise a few failed sign-ins make the reset look ineffective.
        user.failed_login_attempts = 0
        user.locked_until = None
        if password:
            user.hashed_password = hash_password(password)
    else:
        user = User(email=email, full_name=name, hashed_password=hash_password(password), role=UserRole.IT_ADMIN)
        db.add(user)
    db.commit()
    db.refresh(user)
    action = "created" if created else "updated"
    print(
        f"IT Admin {action}: {user.email} "
        f"role={user.role} active={user.is_active} "
        f"locked={user.locked_until is not None} "
        f"db_host={engine.url.host} db={engine.url.database}"
    )
finally:
    db.close()
