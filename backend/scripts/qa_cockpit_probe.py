import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(".").resolve()))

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


kt = login("karan.khabale@clarity.com", "karan@123")
cock = get("/cockpit", kt)
print("keys:", list(cock.keys()))
print("metrics:", [(m["key"], m["value"]) for m in cock["metrics"]])
print("team_load:", [(m["name"], m["open_deals"], m["pipeline_value"]) for m in cock["team_load"]])
print("forecast:", [(f["key"], f["value"], f["count"]) for f in cock["forecast"]])

rt = login("ritesh.deshpande@clarity.com", "ritesh@123")
cock2 = get("/cockpit", rt)
print("\nRitesh team_load:", [(m["name"], m["open_deals"], m["pipeline_value"]) for m in cock2["team_load"]])
print("Ritesh alerts:", len(cock2.get("alerts", [])), "coaching:", len(cock2.get("coaching", [])))
