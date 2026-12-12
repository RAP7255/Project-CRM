import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def test_bootstrap_script_is_runnable_from_backend_root(tmp_path):
    """CI invokes `python scripts/bootstrap_it_admin.py`; app must be importable."""
    env = os.environ.copy()
    env.pop("BOOTSTRAP_ADMIN_EMAIL", None)
    env.pop("BOOTSTRAP_ADMIN_PASSWORD", None)
    env["DATABASE_URL"] = f"sqlite:///{(tmp_path / 'bootstrap.db').as_posix()}"

    result = subprocess.run(
        [sys.executable, "scripts/bootstrap_it_admin.py"],
        cwd=BACKEND_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )

    assert "ModuleNotFoundError" not in result.stderr
    assert "Set BOOTSTRAP_ADMIN_EMAIL" in result.stderr
    assert result.returncode == 1


def test_bootstrap_script_resets_password_and_unlocks_account(tmp_path):
    """Re-running the bootstrap must set a fresh password and clear any lockout."""
    db_path = tmp_path / "bootstrap.db"
    db_url = f"sqlite:///{db_path.as_posix()}"

    setup = (
        "import os\n"
        "from datetime import datetime, timedelta\n"
        f"os.environ['DATABASE_URL'] = {db_url!r}\n"
        "import app.models  # noqa: F401\n"
        "from app.core.database import Base, SessionLocal, engine\n"
        "Base.metadata.create_all(bind=engine)\n"
        "from app.models.user import User\n"
        "db = SessionLocal()\n"
        "db.add(User(\n"
        "    email='nexus@clarity.com',\n"
        "    full_name='Old Name',\n"
        "    hashed_password='scrypt$b2xk$b2xk',\n"
        "    role='sales_representative',\n"
        "    is_active=False,\n"
        "    failed_login_attempts=5,\n"
        "    locked_until=datetime.utcnow() + timedelta(minutes=30),\n"
        "))\n"
        "db.commit()\n"
    )
    subprocess.run([sys.executable, "-c", setup], cwd=BACKEND_ROOT, check=True)

    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    env["BOOTSTRAP_ADMIN_EMAIL"] = " Nexus@Clarity.com "
    env["BOOTSTRAP_ADMIN_PASSWORD"] = "  StrongPass123!  "
    env["BOOTSTRAP_ADMIN_NAME"] = "Nexus Admin"

    result = subprocess.run(
        [sys.executable, "scripts/bootstrap_it_admin.py"],
        cwd=BACKEND_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "IT Admin updated: nexus@clarity.com" in result.stdout
    assert "db_host=" in result.stdout

    con = sqlite3.connect(db_path)
    try:
        row = con.execute(
            "select role, is_active, failed_login_attempts, locked_until, hashed_password "
            "from users where email = ?",
            ("nexus@clarity.com",),
        ).fetchone()
    finally:
        con.close()

    role, is_active, failed, locked_until, hashed = row
    assert role == "it_admin"
    assert is_active == 1
    assert failed == 0
    assert locked_until is None

    from app.core.security import verify_password

    # Whitespace around the secret must not end up in the stored password.
    assert verify_password("StrongPass123!", hashed)
