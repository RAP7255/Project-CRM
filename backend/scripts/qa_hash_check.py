import sys
from pathlib import Path

sys.path.insert(0, str(Path(".").resolve()))

from app.core.database import SessionLocal
from app.models.user import User

db = SessionLocal()
try:
    for email in ["nexus@clarity.com", "ritesh.deshpande@clarity.com", "anish.sontakke@clarity.com"]:
        user = db.query(User).filter(User.email == email).one()
        print(email, user.hashed_password[:7], "len", len(user.hashed_password))
finally:
    db.close()
