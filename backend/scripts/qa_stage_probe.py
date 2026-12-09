import sys
from pathlib import Path

sys.path.insert(0, str(Path(".").resolve()))

from sqlalchemy import text

from app.core.database import SessionLocal

db = SessionLocal()
print(db.execute(text("select stage, count(*) from opportunities group by stage order by 1")).all())
print(db.execute(text("select enum_range(null::opportunitystage)")).scalar())
db.close()
