import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text

from app.core.database import engine

with engine.connect() as connection:
    rows = connection.execute(
        text(
            "select indexname from pg_indexes "
            "where tablename in ('leads', 'activities', 'opportunities') "
            "and indexname like 'ix_%' order by indexname"
        )
    ).fetchall()
print(len(rows))
for row in rows:
    print(row[0])
