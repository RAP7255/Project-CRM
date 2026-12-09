"""Database-level verification after the QA reset and seeding.

Checks account identity, team structure, referential integrity, schema state,
and data-protection invariants. Writes docs/qa_db_verification.json.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import inspect, text

from app.core.database import SessionLocal, engine
from app.models.activity import Activity
from app.models.chat import Conversation, ConversationMember, Message, UserChatKey
from app.models.company import Company
from app.models.contact import Contact
from app.models.lead import Lead
from app.models.opportunity import Opportunity
from app.models.session import UserSession
from app.models.team import Team, UserTeam
from app.models.user import User, UserRole

DOCS = BACKEND_ROOT.parent / "docs"

EXPECTED = {
    "nexus@clarity.com": ("Nexus", "it_admin", None, None),
    "ritesh.deshpande@clarity.com": ("Ritesh Deshpande", "sales_manager", "Ritesh Sales Team", None),
    "karan.khabale@clarity.com": ("Karan Khabale", "sales_manager", "Karan Sales Team", None),
    "anish.sontakke@clarity.com": ("Anish Sontakke", "sales_representative", "Ritesh Sales Team", "Ritesh Deshpande"),
    "prassana.kekare@clarity.com": ("Prassana Kekare", "sales_representative", "Ritesh Sales Team", "Ritesh Deshpande"),
    "ojas.jadhav@clarity.com": ("Ojas Jadhav", "sales_representative", "Ritesh Sales Team", "Ritesh Deshpande"),
    "saish.patil@clarity.com": ("Saish Patil", "sales_representative", "Ritesh Sales Team", "Ritesh Deshpande"),
    "shivraj.patil@clarity.com": ("Shivraj Patil", "sales_representative", "Ritesh Sales Team", "Ritesh Deshpande"),
    "omkar.jadhav@clarity.com": ("Omkar Jadhav", "sales_representative", "Karan Sales Team", "Karan Khabale"),
    "swaroop.wydende@clarity.com": ("Swaroop Wydende", "sales_representative", "Karan Sales Team", "Karan Khabale"),
    "aditi.kulkarni@clarity.com": ("Aditi Kulkarni", "sales_representative", "Karan Sales Team", "Karan Khabale"),
    "sneha.deshmukh@clarity.com": ("Sneha Deshmukh", "sales_representative", "Karan Sales Team", "Karan Khabale"),
    "priya.shinde@clarity.com": ("Priya Shinde", "sales_representative", "Karan Sales Team", "Karan Khabale"),
}

OLD_SEEDED = {
    "superadmin@clarity.test", "admin@clarity.test", "aarav.sharma@clarity.test",
    "priya.patel@clarity.test", "rohan.mehta@clarity.test", "sneha.iyer@clarity.test",
    "vikram.rao@clarity.test", "ananya.gupta@clarity.test", "kabir.singh@clarity.test",
    "meera.nair@clarity.test", "arjun.reddy@clarity.test", "ishita.bose@clarity.test",
    "superadmin.phasee@clarity.test", "admin.phasee@clarity.test",
}


def main() -> None:
    report: dict = {"checks": [], "counts": {}, "ok": True}

    def check(name: str, condition: bool, detail) -> None:
        report["checks"].append({"name": name, "ok": bool(condition), "detail": detail})
        if not condition:
            report["ok"] = False

    db = SessionLocal()
    try:
        users = {u.email: u for u in db.query(User).all()}
        teams = {t.name: t for t in db.query(Team).all()}

        check("Exactly 13 users exist", len(users) == 13, len(users))
        check("All expected emails present", set(EXPECTED).issubset(users), sorted(set(EXPECTED) - set(users)))
        check("No legacy seeded users remain", not (OLD_SEEDED & set(users)), sorted(OLD_SEEDED & set(users)))

        identity_issues = []
        for email, (name, role, team_name, manager_name) in EXPECTED.items():
            user = users.get(email)
            if not user:
                identity_issues.append(f"{email}: missing")
                continue
            team = db.get(Team, user.team_id) if user.team_id else None
            manager = db.get(User, user.manager_id) if user.manager_id else None
            if user.full_name != name:
                identity_issues.append(f"{email}: name {user.full_name!r} != {name!r}")
            if user.role != role:
                identity_issues.append(f"{email}: role {user.role!r} != {role!r}")
            if (team.name if team else None) != team_name:
                identity_issues.append(f"{email}: team {(team.name if team else None)!r} != {team_name!r}")
            if (manager.full_name if manager else None) != manager_name:
                identity_issues.append(f"{email}: manager {(manager.full_name if manager else None)!r} != {manager_name!r}")
            if not user.is_active:
                identity_issues.append(f"{email}: inactive")
            if not user.employee_id:
                identity_issues.append(f"{email}: missing employee id")
            if user.hashed_password in {"nexus@123", "ritesh@123", "karan@123"} or user.hashed_password == "":
                identity_issues.append(f"{email}: password not hashed")
        check("Account identity, role, team and manager assignments are correct", not identity_issues, identity_issues)

        agents = [u for u in users.values() if u.role == UserRole.SALES_REPRESENTATIVE]
        phones = [a.phone for a in agents]
        phone_issues = [p for p in phones if not p or len(p) != 10 or not p.isdigit() or p[0] not in "6789"]
        check("All 10 agents have valid 10-digit Indian mobile numbers", len(agents) == 10 and not phone_issues, phones)
        check("Agent phone numbers are unique", len(set(phones)) == len(phones), len(set(phones)))

        ritesh_agents = [a.full_name for a in agents if db.get(User, a.manager_id).email == "ritesh.deshpande@clarity.com"]
        karan_agents = [a.full_name for a in agents if db.get(User, a.manager_id).email == "karan.khabale@clarity.com"]
        check("Ritesh has exactly 5 direct reports", sorted(ritesh_agents) == sorted(["Anish Sontakke", "Prassana Kekare", "Ojas Jadhav", "Saish Patil", "Shivraj Patil"]), ritesh_agents)
        check("Karan has exactly 5 direct reports", sorted(karan_agents) == sorted(["Omkar Jadhav", "Swaroop Wydende", "Aditi Kulkarni", "Sneha Deshmukh", "Priya Shinde"]), karan_agents)

        active_teams = [t for t in teams.values() if t.is_active]
        expected_team_names = {"Ritesh Sales Team", "Karan Sales Team"}
        check("Two active sales teams exist", expected_team_names.issubset({t.name for t in active_teams}), [t.name for t in active_teams])
        for name in expected_team_names:
            team = teams.get(name)
            manager = db.get(User, team.manager_id) if team and team.manager_id else None
            members = db.query(UserTeam).filter(UserTeam.team_id == team.id).count() if team else 0
            check(f"Team {name} has the correct manager and 6 members", bool(team) and manager is not None and members == 6, {"manager": manager.full_name if manager else None, "members": members})

        # Referential integrity / orphan checks
        user_ids = {u.id for u in users.values()}
        orphan_issues = []
        for model, label in ((Lead, "lead"), (Contact, "contact"), (Opportunity, "opportunity")):
            rows = db.query(model).all()
            for row in rows:
                if row.owner_id is not None and row.owner_id not in user_ids:
                    orphan_issues.append(f"{label}#{row.id} owner {row.owner_id}")
        for activity in db.query(Activity).all():
            if activity.owner_id not in user_ids:
                orphan_issues.append(f"activity#{activity.id} owner {activity.owner_id}")
        check("No customer records reference a missing owner", not orphan_issues, orphan_issues[:20])

        session_issues = [
            s.id for s in db.query(UserSession).all() if s.user_id not in user_ids
        ]
        check("No sessions reference a missing user", not session_issues, session_issues[:20])

        # Data protection invariants
        raw_passwords = {"nexus@123", "ritesh@123", "karan@123"}
        leaked = [u.email for u in users.values() if u.hashed_password in raw_passwords]
        check("Passwords are hashed, never stored in plain text", not leaked, leaked)

        chat_messages = db.query(Message).all()
        plaintext_leaks = [
            m.id for m in chat_messages
            if any(word in (m.ciphertext or "").lower() for word in ("hello", "meeting", "proposal", "password"))
        ]
        check("Chat stores ciphertext only (no obvious plaintext)", not plaintext_leaks, plaintext_leaks[:10])

        # Schema and migration
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        required = {
            "users", "teams", "user_teams", "leads", "contacts", "companies",
            "opportunities", "activities", "attachments", "notifications",
            "reports", "audit_logs", "user_sessions", "conversations",
            "conversation_members", "messages", "user_chat_keys", "alembic_version",
        }
        check("All required schema tables exist", required.issubset(tables), sorted(required - tables))
        with engine.connect() as connection:
            head = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
        check("Alembic migration head is 0016_it_solution_fields", head == "0016_it_solution_fields", head)

        # Counts
        counts = {
            "users": db.query(User).count(),
            "teams": db.query(Team).count(),
            "active_teams": db.query(Team).filter(Team.is_active.is_(True)).count(),
            "leads": db.query(Lead).count(),
            "contacts": db.query(Contact).count(),
            "companies": db.query(Company).count(),
            "opportunities": db.query(Opportunity).count(),
            "activities": db.query(Activity).count(),
            "conversations": db.query(Conversation).count(),
            "conversation_members": db.query(ConversationMember).count(),
            "messages": db.query(Message).count(),
            "chat_keys": db.query(UserChatKey).count(),
            "sessions": db.query(UserSession).count(),
        }
        report["counts"] = counts
        report["agents"] = [
            {
                "name": a.full_name,
                "email": a.email,
                "phone": a.phone,
                "employee_id": a.employee_id,
                "team": (db.get(Team, a.team_id).name if a.team_id else None),
                "manager": (db.get(User, a.manager_id).full_name if a.manager_id else None),
            }
            for a in sorted(agents, key=lambda u: u.full_name)
        ]
    finally:
        db.close()

    DOCS.mkdir(parents=True, exist_ok=True)
    (DOCS / "qa_db_verification.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(json.dumps(report, indent=2, default=str))
    if not report["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
