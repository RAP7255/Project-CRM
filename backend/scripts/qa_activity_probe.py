import sys
from pathlib import Path

sys.path.insert(0, str(Path(".").resolve()))

from sqlalchemy import text

from app.core.database import SessionLocal

db = SessionLocal()
rows = db.execute(
    text(
        "select id, type, is_completed, due_at, follow_up_at, subject from activities "
        "where owner_id in (2,4,5,6,7,8) and is_completed=false order by type, id"
    )
).all()
for r in rows:
    print(r)
db.close()
