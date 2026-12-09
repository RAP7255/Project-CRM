"""Revoke sessions created by the verification scripts (Python urllib clients)."""

import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import or_

from app.core.database import SessionLocal
from app.models.session import UserSession


def main() -> None:
    db = SessionLocal()
    try:
        sessions = (
            db.query(UserSession)
            .filter(
                UserSession.revoked_at.is_(None),
                or_(
                    UserSession.user_agent.ilike("%python%"),
                    UserSession.user_agent.ilike("%httpx%"),
                    UserSession.user_agent.is_(None),
                ),
            )
            .all()
        )
        now = datetime.utcnow()
        for session in sessions:
            session.revoked_at = now
        db.commit()
        print(f"revoked {len(sessions)} script sessions")
    finally:
        db.close()


if __name__ == "__main__":
    main()
