"""Verify every requested QA account can authenticate and has the expected scope."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

BASE = "http://localhost:8000/api/v1"

ACCOUNTS = [
    ("nexus@clarity.com", "nexus@123", "it_admin"),
    ("ritesh.deshpande@clarity.com", "ritesh@123", "sales_manager"),
    ("karan.khabale@clarity.com", "karan@123", "sales_manager"),
    ("anish.sontakke@clarity.com", "anish@123", "sales_representative"),
    ("prassana.kekare@clarity.com", "prassana@123", "sales_representative"),
    ("ojas.jadhav@clarity.com", "ojas@123", "sales_representative"),
    ("saish.patil@clarity.com", "saish@123", "sales_representative"),
    ("shivraj.patil@clarity.com", "shivraj@123", "sales_representative"),
    ("omkar.jadhav@clarity.com", "omkar@123", "sales_representative"),
    ("swaroop.wydende@clarity.com", "swaroop@123", "sales_representative"),
    ("aditi.kulkarni@clarity.com", "aditi@123", "sales_representative"),
    ("sneha.deshmukh@clarity.com", "sneha@123", "sales_representative"),
    ("priya.shinde@clarity.com", "priya@123", "sales_representative"),
]


def post(path: str, payload: dict, token: str | None = None):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(BASE + path, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode() or "{}")


def main() -> None:
    results = []
    for email, password, expected_role in ACCOUNTS:
        status, body = post("/auth/login", {"email": email, "password": password})
        ok = status == 200 and body.get("user", {}).get("role") == expected_role
        results.append({
            "email": email,
            "expected_role": expected_role,
            "status": status,
            "ok": ok,
            "role": body.get("user", {}).get("role"),
            "team_id": body.get("user", {}).get("team_id"),
            "manager_id": body.get("user", {}).get("manager_id"),
            "employee_id": body.get("user", {}).get("employee_id"),
        })
    print(json.dumps(results, indent=2))
    failures = [r for r in results if not r["ok"]]
    print(f"\n{len(results) - len(failures)}/{len(results)} logins OK")
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
