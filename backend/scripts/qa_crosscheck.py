"""Cross-check dashboard / cockpit / report numbers against direct DB counts."""

import json
import sys
import urllib.request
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


db = SessionLocal()
try:
    print("=== DB ground truth (Ritesh team, team_id=1) ===")
    team1 = [r[0] for r in db.execute(text("select id from users where team_id=1")).all()]
    team2 = [r[0] for r in db.execute(text("select id from users where team_id=2")).all()]
    print("team1 users:", team1)
    print("team2 users:", team2)

    def scalar(sql, params):
        return db.execute(text(sql), params).scalar()

    placeholders = ",".join(str(i) for i in team1)
    leads_t1 = scalar(f"select count(*) from leads where owner_id in ({placeholders})", {})
    opps_t1 = scalar(
        f"select count(*) from opportunities where owner_id in ({placeholders})", {}
    )
    open_pipe_t1 = scalar(
        f"select coalesce(sum(amount),0) from opportunities where owner_id in ({placeholders}) "
        "and stage not in ('WON','LOST')",
        {},
    )
    won_t1 = scalar(
        f"select count(*) from opportunities where owner_id in ({placeholders}) and stage='WON'", {}
    )
    lost_t1 = scalar(
        f"select count(*) from opportunities where owner_id in ({placeholders}) and stage='LOST'", {}
    )
    print(
        f"DB team1: leads={leads_t1} opps={opps_t1} open_pipeline={open_pipe_t1} won={won_t1} lost={lost_t1}"
    )

    placeholders2 = ",".join(str(i) for i in team2)
    print(
        "DB team2: leads=",
        scalar(f"select count(*) from leads where owner_id in ({placeholders2})", {}),
        "opps=",
        scalar(f"select count(*) from opportunities where owner_id in ({placeholders2})", {}),
    )

    print("\n=== Dashboard (Ritesh) ===")
    rt = login("ritesh.deshpande@clarity.com", "ritesh@123")
    dash = get("/dashboard/summary", rt)
    print(json.dumps(dash, indent=2, default=str)[:2500])

    print("\n=== Cockpit (Ritesh) ===")
    cock = get("/cockpit", rt)
    print(json.dumps(cock, indent=2, default=str)[:2500])

    print("\n=== My performance (Ritesh) ===")
    perf = get("/dashboard/my-performance", rt)
    print(json.dumps(perf, indent=2, default=str)[:2000])

    print("\n=== Dashboard (Karan) ===")
    kt = login("karan.khabale@clarity.com", "karan@123")
    kdash = get("/dashboard/summary", kt)
    print(json.dumps(kdash, indent=2, default=str)[:1500])
    kcock = get("/cockpit", kt)
    print(
        "Karan cockpit team members:",
        len(kcock.get("team_members", [])),
        "open pipeline:",
        kcock.get("open_pipeline"),
    )
    print(
        "Karan cockpit pipeline total:",
        sum(float(m.get("pipeline_value", 0) or 0) for m in kcock.get("team_members", [])),
    )
finally:
    db.close()


