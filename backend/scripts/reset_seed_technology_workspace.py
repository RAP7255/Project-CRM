#!/usr/bin/env python3
"""Reset and seed the Clarity CRM software-solutions workspace.

This script writes directly to PostgreSQL. It clears every workspace table,
restores the existing Nexus Superadmin with its password hash intact, and then
provisions the complete technology-solutions company dataset one logical stage
at a time (one commit per stage).

Examples (admin passwords must be set in the environment, never committed)::

    python backend/scripts/reset_seed_technology_workspace.py --target local
    python backend/scripts/reset_seed_technology_workspace.py --target live
    python backend/scripts/reset_seed_technology_workspace.py --target both

The live target intentionally skips direct attachment metadata/files because
the Render deployment stores uploaded files on its own disk; upload those files
through the authenticated API after the workspace is seeded.
"""

from __future__ import annotations

import argparse
import os
import random
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Load local settings for the direct database connection without overriding
# credentials that were explicitly exported by the operator.
_ENV_PATH = BACKEND_DIR / ".env"
_ENV_VALUES = dotenv_values(_ENV_PATH) if _ENV_PATH.exists() else {}
for _key, _value in _ENV_VALUES.items():
    if _value is not None:
        os.environ.setdefault(_key, _value)

from scripts.workspace_seed.accounts import provision_accounts  # noqa: E402
from scripts.workspace_seed.activities import provision_activities  # noqa: E402
from scripts.workspace_seed.attachments import provision_attachments  # noqa: E402
from scripts.workspace_seed.audit_history import (  # noqa: E402
    provision_audit_history,
    provision_sessions,
)
from scripts.workspace_seed.conversations import provision_conversations  # noqa: E402
from scripts.workspace_seed.leads import provision_leads  # noqa: E402
from scripts.workspace_seed.notifications import provision_notifications  # noqa: E402
from scripts.workspace_seed.opportunities import provision_opportunities  # noqa: E402
from scripts.workspace_seed.organization import provision_organization  # noqa: E402
from scripts.workspace_seed.reports import provision_reports  # noqa: E402
from scripts.workspace_seed.reset import clear_workspace, preserve_nexus  # noqa: E402
from scripts.workspace_seed.users import provision_users  # noqa: E402
from app.models.audit import AuditLog  # noqa: E402
from app.models.chat import (  # noqa: E402
    Conversation,
    Message,
    UserChatKey,
    UserChatKeyBackup,
)
from app.models.company import Company  # noqa: E402
from app.models.contact import Contact  # noqa: E402
from app.models.lead import Lead  # noqa: E402
from app.models.notification import Notification  # noqa: E402
from app.models.opportunity import Opportunity  # noqa: E402
from app.models.report import Report  # noqa: E402
from app.models.session import UserSession  # noqa: E402
from app.models.team import Team, UserTeam  # noqa: E402
from app.models.territory import Territory  # noqa: E402
from app.models.user import User  # noqa: E402
from app.models.activity import Activity, Attachment  # noqa: E402

TARGET_ENV_KEYS = {
    "local": "DATABASE_URL_LOCAL",
    "live": "DATABASE_URL",
}

# Neon's direct (unpooled) endpoint is more reliable for the long transactional
# seed workload than the pooled PgBouncer endpoint.
LIVE_DIRECT_FALLBACK = "DATABASE_URL_UNPOOLED"


def _count(db: Session, model: Any) -> int:
    return db.query(model).count()


def _stages(
    db: Session,
    context: dict[str, Any],
    rng: random.Random,
    *,
    include_attachments: bool,
) -> list[tuple[str, Callable[[], Any], Any]]:
    stages: list[tuple[str, Callable[[], Any], Any]] = [
        ("users", lambda: provision_users(db, context), User),
        ("teams and territories", lambda: provision_organization(db, context), Team),
        ("companies", lambda: provision_accounts(db, context), Company),
        ("leads", lambda: provision_leads(db, context), Lead),
        ("opportunities", lambda: provision_opportunities(db, context), Opportunity),
        ("activities", lambda: provision_activities(db, context), Activity),
    ]
    if include_attachments:
        stages.append(
            ("attachments", lambda: provision_attachments(db, context), Attachment)
        )
    else:
        context["attachments"] = []
    stages.extend(
        [
            ("encrypted chat", lambda: provision_conversations(db, context), Conversation),
            ("reports", lambda: provision_reports(db, context), Report),
            (
                "notifications",
                lambda: provision_notifications(db, context),
                Notification,
            ),
            (
                "sessions",
                lambda: provision_sessions(db, context, rng),
                UserSession,
            ),
            (
                "audit history",
                lambda: provision_audit_history(db, context, rng),
                AuditLog,
            ),
        ]
    )
    return stages


def _summary(db: Session, context: dict[str, Any]) -> dict[str, int]:
    return {
        "users": _count(db, User),
        "teams": _count(db, Team),
        "team_memberships": _count(db, UserTeam),
        "territories": _count(db, Territory),
        "companies": _count(db, Company),
        "contacts": _count(db, Contact),
        "leads": _count(db, Lead),
        "opportunities": _count(db, Opportunity),
        "activities": _count(db, Activity),
        "attachments": _count(db, Attachment),
        "conversations": _count(db, Conversation),
        "messages": _count(db, Message),
        "chat_keys": _count(db, UserChatKey),
        "chat_backups": _count(db, UserChatKeyBackup),
        "reports": _count(db, Report),
        "notifications": _count(db, Notification),
        "sessions": _count(db, UserSession),
        "audit_logs": _count(db, AuditLog),
    }


def seed_target(target: str, rng_seed: int = 20261223) -> dict[str, int]:
    env_key = TARGET_ENV_KEYS[target]
    if target == "live" and os.getenv(LIVE_DIRECT_FALLBACK, "").strip():
        env_key = LIVE_DIRECT_FALLBACK
    db_url = os.getenv(env_key, "").strip()
    if not db_url:
        raise RuntimeError(f"{env_key} is not configured; cannot seed the {target} database")

    engine = create_engine(db_url, pool_pre_ping=True, pool_recycle=300)
    try:
        with Session(engine) as db:
            if engine.dialect.name == "postgresql":
                db.execute(text("SELECT 1"))
            snapshot = preserve_nexus(db)
            if snapshot is None:
                raise RuntimeError(
                    "The Nexus Superadmin (nexus@clarity.com) was not found; "
                    "provision it before running the workspace reset."
                )
            cleared = clear_workspace(db)
            db.commit()
            print(
                f"[{target}] cleared {len(cleared)} tables; Nexus preserved",
                flush=True,
            )

            context: dict[str, Any] = {
                "now": datetime.utcnow().replace(microsecond=0),
                "nexus_snapshot": snapshot,
            }
            rng = random.Random(rng_seed)
            include_attachments = target == "local"
            for label, runner, model in _stages(
                db, context, rng, include_attachments=include_attachments
            ):
                runner()
                db.commit()
                print(f"[{target}] {label}: {_count(db, model)} records", flush=True)

            if not include_attachments:
                print(
                    f"[{target}] attachments skipped for direct database seeding; "
                    "upload through the live API so files land on the deployment disk",
                    flush=True,
                )

            summary = _summary(db, context)
            print(f"[{target}] stage summary: {summary}", flush=True)
            return summary
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--target",
        choices=("local", "live", "both"),
        default="local",
        help="Which configured database to reset and seed (default: local).",
    )
    parser.add_argument(
        "--rng-seed",
        type=int,
        default=20261223,
        help="Random seed used for audit/session variation (default: 20261223).",
    )
    args = parser.parse_args()

    targets = ["local", "live"] if args.target == "both" else [args.target]

    # Required admin passwords are read inside the seed module. Check early so
    # a long local seed does not fail only after clearing the database.
    missing = [
        name
        for name in ("WORKSPACE_RAJVARDHAN_PASSWORD", "WORKSPACE_SWROOP_PASSWORD")
        if not os.getenv(name, "").strip()
    ]
    if missing:
        print(
            "Missing required environment variables: " + ", ".join(missing),
            file=sys.stderr,
        )
        return 2

    for target in targets:
        seed_target(target, rng_seed=args.rng_seed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
