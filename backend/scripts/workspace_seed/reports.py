"""Generate role-scoped weekly, monthly, and quarterly reports from live data."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.access import ScopeUser
from app.models.report import Report
from app.models.user import User
from app.services.oversight import resolve_analytics_scope
from app.services.reports import build_report_payload, report_title

AGENT_SLUGS = [
    "prachi_kumbhar",
    "aryan_nikam",
    "purva_patil",
    "tanvi_patil",
    "soham_mane",
    "omkar_bagade",
    "audumbar_sawant",
    "saish_patil",
    "shivraj_patil",
    "omkar_jadhav",
]


def _filtered_report(
    db: Session,
    director: User,
    *,
    period: str,
    generated_at: datetime,
    team_id: int | None = None,
    manager_id: int | None = None,
    agent_id: int | None = None,
) -> tuple[str, dict[str, Any]]:
    owner_ids, meta = resolve_analytics_scope(
        db,
        director,
        team_id=team_id,
        manager_id=manager_id,
        agent_id=agent_id,
    )
    report_user = ScopeUser(director, owner_ids, label=meta.get("scope_label"))
    payload = build_report_payload(db, report_user, period, now=generated_at)
    payload["scope"]["filters"] = {
        key: meta.get(key)
        for key in ("team_id", "team_name", "manager_id", "manager_name", "agent_id", "individual_name")
        if meta.get(key) is not None
    }
    payload["scope"]["filtered_owner_count"] = len(owner_ids)
    start = datetime.fromisoformat(payload["period_start"])
    end = datetime.fromisoformat(payload["period_end"])
    title = report_title(period, start, end)
    scope_label = getattr(report_user, "_scope_label", None)
    if scope_label:
        title = f"{title} \u2013 {scope_label}"
    return title, payload


def _store_report(
    db: Session,
    *,
    creator: User,
    period: str,
    title: str,
    payload: dict[str, Any],
    created_at: datetime,
) -> Report:
    report = Report(
        period=period,
        period_start=datetime.fromisoformat(payload["period_start"]),
        period_end=datetime.fromisoformat(payload["period_end"]),
        title=title,
        payload=json.dumps(payload, default=str),
        created_by_id=creator.id,
        created_at=created_at,
    )
    db.add(report)
    db.flush()
    return report


def provision_reports(db: Session, context: dict[str, Any]) -> list[Report]:
    now: datetime = context["now"]
    users: dict[str, User] = context["users"]
    teams = context["teams"]
    director = users["anish_sontakke"]
    reports: list[Report] = []

    # Company-wide leadership reports.
    for period, hours_ago in (("weekly", 2), ("monthly", 4), ("quarterly", 6)):
        generated_at = now - timedelta(hours=hours_ago)
        payload = build_report_payload(db, director, period, now=generated_at)
        start = datetime.fromisoformat(payload["period_start"])
        end = datetime.fromisoformat(payload["period_end"])
        reports.append(
            _store_report(
                db,
                creator=director,
                period=period,
                title=report_title(period, start, end),
                payload=payload,
                created_at=generated_at,
            )
        )

    # Sales Director filtered reports stored with scope metadata.
    filtered_specs: list[dict[str, Any]] = [
        {"period": "monthly", "hours_ago": 3, "team_id": teams["enterprise"].id},
        {"period": "monthly", "hours_ago": 5, "team_id": teams["digital"].id},
        {"period": "monthly", "hours_ago": 7, "manager_id": users["ritesh_deshpande"].id},
        {"period": "monthly", "hours_ago": 8, "manager_id": users["karan_khabale"].id},
        {"period": "weekly", "hours_ago": 9, "agent_id": users["prachi_kumbhar"].id},
        {"period": "weekly", "hours_ago": 10, "agent_id": users["audumbar_sawant"].id},
    ]
    for spec in filtered_specs:
        generated_at = now - timedelta(hours=spec["hours_ago"])
        title, payload = _filtered_report(
            db,
            director,
            period=spec["period"],
            generated_at=generated_at,
            team_id=spec.get("team_id"),
            manager_id=spec.get("manager_id"),
            agent_id=spec.get("agent_id"),
        )
        reports.append(
            _store_report(
                db,
                creator=director,
                period=spec["period"],
                title=title,
                payload=payload,
                created_at=generated_at,
            )
        )

    # Manager team reports.
    for manager_slug, offset in (("ritesh_deshpande", 12), ("karan_khabale", 14)):
        manager = users[manager_slug]
        for period_offset, period in enumerate(("weekly", "monthly", "quarterly")):
            generated_at = now - timedelta(hours=offset + period_offset * 2)
            payload = build_report_payload(db, manager, period, now=generated_at)
            start = datetime.fromisoformat(payload["period_start"])
            end = datetime.fromisoformat(payload["period_end"])
            reports.append(
                _store_report(
                    db,
                    creator=manager,
                    period=period,
                    title=report_title(period, start, end),
                    payload=payload,
                    created_at=generated_at,
                )
            )

    # Agent personal reports.
    for index, slug in enumerate(AGENT_SLUGS):
        agent = users[slug]
        for period_offset, period in enumerate(("weekly", "monthly")):
            generated_at = now - timedelta(hours=16 + index + period_offset * 4)
            payload = build_report_payload(db, agent, period, now=generated_at)
            start = datetime.fromisoformat(payload["period_start"])
            end = datetime.fromisoformat(payload["period_end"])
            reports.append(
                _store_report(
                    db,
                    creator=agent,
                    period=period,
                    title=report_title(period, start, end),
                    payload=payload,
                    created_at=generated_at,
                )
            )

    db.flush()
    context["reports"] = reports
    return reports
