"""Lightweight in-process scheduler for reminder escalation and digests.

For multi-worker deployments this should move to a dedicated worker or cron
job; the functions it calls are idempotent because notifications are deduped.
"""
import asyncio
import logging

from app.core.database import SessionLocal
from app.services.audit_retention import prune_audit_logs
from app.services.notifications import maybe_send_scheduled_digests, scan_overdue_and_stalled

logger = logging.getLogger("crm.scheduler")
SCAN_INTERVAL_SECONDS = 900


async def notification_scheduler() -> None:
    while True:
        try:
            db = SessionLocal()
            try:
                result = scan_overdue_and_stalled(db)
                digest = maybe_send_scheduled_digests(db)
                pruned = prune_audit_logs(db)
                db.commit()
                if result["notifications_created"] or digest or pruned:
                    logger.info(
                        "notification scan: %s digest=%s audit_pruned=%s",
                        result,
                        digest,
                        pruned,
                    )
            finally:
                db.close()
        except Exception:  # pragma: no cover - background safety net
            logger.exception("notification scheduler cycle failed")
        await asyncio.sleep(SCAN_INTERVAL_SECONDS)
