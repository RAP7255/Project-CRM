import os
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
