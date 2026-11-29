"""Make the backend package importable when pytest is invoked as a console script.

GitHub Actions runs `pytest` (not `python -m pytest`), so the backend root is
not automatically on sys.path. Import this conftest before any test module.
"""

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
