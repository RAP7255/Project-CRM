import json
import sys
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(".").resolve()))

from sqlalchemy import text

from app.core.database import SessionLocal

BASE = "http://127.0.0.1:8000/api/v1"


def login(email, password):
    req = urllib.request.Request(
        BASE + "/auth/login",
        data=json.dumps({"email": email, "password": password}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as resp:
        return json.load(resp)["access_token"]


def get(path, token):
    req = urllib.request.Request(BASE + path, headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(req) as resp:
        return json.load(resp)


def post(path, token):
    req = urllib.request.Request(
        BASE + path, data=b"", headers={"Authorization": "Bearer " + token}, method="POST"
    )
    with urllib.request.urlopen(req) as resp:
        return json.load(resp)


rt = login("ritesh.deshpande@clarity.com", "ritesh@123")
report = post("/reports/generate?period=weekly", rt)
print("period:", report["period_start"], "->", report["period_end"])
payload = report["payload"]
print("payload keys:", list(payload.keys()))
print(json.dumps(payload.get("metrics"), indent=2, default=str)[:2500])
print("recommendations:", len(payload.get("recommendations", []) or []))
print("narrative:", str(payload.get("narrative"))[:400])

db = SessionLocal()
try:
    p = "2,4,5,6,7,8"
    start = report["period_start"].replace("Z", "").replace("T", " ")
    end = report["period_end"].replace("Z", "").replace("T", " ")
    print("\nDB in period", start, end)
    rows = db.execute(
        text(
            f"select is_archived, status, count(*) from leads where owner_id in ({p}) "
            "and created_at >= :s and created_at <= :e group by is_archived, status order by 1,2"
        ),
        {"s": start, "e": end},
    ).all()
    print("leads by archived/status:", rows)
    print(
        "activities by type/completed:",
        db.execute(
            text(
                f"select type, is_completed, count(*) from activities where owner_id in ({p}) "
                "and created_at >= :s and created_at <= :e group by type, is_completed order by 1,2"
            ),
            {"s": start, "e": end},
        ).all(),
    )
    print(
        "overdue follow-ups:",
        db.execute(
            text(
                f"select count(*) from activities where owner_id in ({p}) and is_completed=false "
                "and due_at < now()"
            )
        ).scalar(),
    )
finally:
    db.close()
