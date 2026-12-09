"""Concurrency and transactional-integrity checks against the live API + DB.

Covers: parallel inserts, parallel updates to one record, read/write mixed
load, explicit rollback behaviour, and connection-pool configuration.
"""

from __future__ import annotations

import concurrent.futures
import json
import os
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text

from app.core.database import SessionLocal, engine
from app.models.lead import Lead, LeadStatus

BASE = "http://127.0.0.1:8000/api/v1"
PREFIX = "QA-CONC"
results: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))


def call(method: str, path: str, payload: dict | None = None, token: str | None = None):
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(BASE + path, data=data, method=method)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read().decode()
            return response.status, (json.loads(body) if body else {})
    except urllib.error.HTTPError as exc:
        body = exc.read().decode()
        try:
            parsed = json.loads(body) if body else {}
        except json.JSONDecodeError:
            parsed = {"raw": body}
        return exc.code, parsed


def wait_for_server() -> None:
    import time

    for _ in range(40):
        try:
            with urllib.request.urlopen(BASE + "/health", timeout=3):
                return
        except (urllib.error.URLError, ConnectionError):
            time.sleep(0.5)
    raise SystemExit("Server did not start")


def cleanup() -> None:
    db = SessionLocal()
    try:
        db.execute(text("DELETE FROM leads WHERE last_name LIKE :pattern"), {"pattern": f"{PREFIX}-%"})
        db.commit()
    finally:
        db.close()


def main() -> None:
    wait_for_server()
    cleanup()

    status, body = call("POST", "/auth/login", {"email": "anish.sontakke@clarity.com", "password": "anish@123"})
    record("agent login for concurrency run", status == 200, f"status={status}")
    token = body.get("access_token", "")

    # --- Parallel inserts -------------------------------------------------
    def create(index: int):
        return call(
            "POST",
            "/leads",
            {
                "first_name": "Concurrent",
                "last_name": f"{PREFIX}-{index}",
                "email": f"{PREFIX.lower()}-{index}@example.com",
                "source": "qa-concurrency",
            },
            token=token,
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        created = list(pool.map(create, range(20)))

    ok_inserts = [item for item in created if item[0] == 201]
    record("20 parallel lead inserts all committed", len(ok_inserts) == 20, f"created={len(ok_inserts)}")

    db = SessionLocal()
    try:
        count = db.query(Lead).filter(Lead.last_name.like(f"{PREFIX}-%")).count()
    finally:
        db.close()
    record("parallel inserts are durable", count == 20, f"rows={count}")

    ids = [item[1]["id"] for item in ok_inserts]

    # --- Parallel updates to the same row ---------------------------------
    target = ids[0]

    def update(index: int):
        return call("PATCH", f"/leads/{target}", {"notes": f"parallel-{index}"}, token=token)

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        updates = list(pool.map(update, range(18)))

    failures = [code for code, _ in updates if code != 200]
    record("18 parallel updates to one lead all succeed", not failures, f"failures={failures[:5]}")

    db = SessionLocal()
    try:
        final_note = db.query(Lead.notes).filter(Lead.id == target).scalar()
    finally:
        db.close()
    record("final value is a valid committed write", bool(final_note and final_note.startswith("parallel-")), f"notes={final_note}")

    # --- Mixed read/write load -------------------------------------------
    def mixed(index: int):
        if index % 3 == 0:
            return call("GET", "/dashboard/workspace", token=token)[0]
        if index % 3 == 1:
            return call("PATCH", f"/leads/{ids[index % len(ids)]}", {"notes": f"mixed-{index}"}, token=token)[0]
        return call("GET", "/leads?limit=50", token=token)[0]

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        mixed_codes = list(pool.map(mixed, range(30)))
    record("mixed read/write load has no server errors", all(code < 500 for code in mixed_codes), f"codes={sorted(set(mixed_codes))}")

    # --- Explicit rollback leaves no partial rows -------------------------
    probe_name = f"{PREFIX}-ROLLBACK"
    db = SessionLocal()
    try:
        db.add(Lead(first_name="Half-written", last_name=probe_name, status=LeadStatus.NEW))
        db.flush()
        # Force a failure inside the same unit of work.
        db.add(Lead(first_name=None, last_name=probe_name, status=LeadStatus.NEW))  # NOT NULL violation
        db.commit()
        record("invalid transaction raises", False, "commit unexpectedly succeeded")
    except Exception as exc:  # noqa: BLE001 - intentional failure injection
        db.rollback()
        record("invalid transaction rolls back", True, type(exc).__name__)
    finally:
        db.close()

    db = SessionLocal()
    try:
        leftover = db.query(Lead).filter(Lead.last_name == probe_name).count()
    finally:
        db.close()
    record("rollback leaves zero partial rows", leftover == 0, f"rows={leftover}")

    # --- Connection pool --------------------------------------------------
    pool = engine.pool
    status_text = pool.status() if hasattr(pool, "status") else "n/a"
    record("connection pool configured", "size" in status_text or "max_overflow" in status_text, status_text)

    with engine.connect() as connection:
        max_conn = connection.execute(text("show max_connections")).scalar()
        active = connection.execute(text("select count(*) from pg_stat_activity where datname = current_database()")).scalar()
    record("database connection headroom", int(max_conn) > int(active), f"active={active} max={max_conn}")

    cleanup()

    passed = sum(1 for _, ok, _ in results if ok)
    for name, ok, detail in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" ({detail})" if detail else ""))
    print(f"\n{passed}/{len(results)} checks passed")
    if passed != len(results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
