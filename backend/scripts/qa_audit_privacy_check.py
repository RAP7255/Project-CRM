import sys
from pathlib import Path

sys.path.insert(0, str(Path(".").resolve()))

from sqlalchemy import text

from app.core.database import SessionLocal

db = SessionLocal()
try:
    terms = [
        "Confidential coaching note",
        "qa-encrypted-message",
        "sneha@123",
        "SnehaQA!2026",
        "ritesh@123",
        "nexus@123",
    ]
    for term in terms:
        rows = db.execute(
            text("select count(*) from audit_logs where details::text ilike :t"), {"t": f"%{term}%"}
        ).scalar()
        print(f"{term!r}: {rows}")
    print("audit rows:", db.execute(text("select count(*) from audit_logs")).scalar())
finally:
    db.close()
