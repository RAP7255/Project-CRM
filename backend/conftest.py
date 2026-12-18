"""Make the backend package importable when pytest is invoked as a console script.

GitHub Actions runs `pytest` (not `python -m pytest`), so the backend root is
not automatically on sys.path. Import this conftest before any test module.
"""

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

# Tests must never reach a real mail provider, even when a developer's
# backend/.env has working credentials. python-dotenv does not override
# existing environment variables, so these values win over .env. Individual
# tests that exercise a provider replace the Settings object explicitly.
import os

os.environ["EMAIL_PROVIDER"] = "none"
os.environ["BREVO_API_KEY"] = ""
os.environ["RESEND_API_KEY"] = ""
os.environ["SMTP_HOST"] = ""
os.environ["SMTP_FROM_EMAIL"] = ""
