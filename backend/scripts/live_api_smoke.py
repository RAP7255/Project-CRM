"""Run a mutating end-to-end smoke test against a locally running API.

Set LIVE_CRM_EMAIL and LIVE_CRM_PASSWORD before running this script. The script
creates clearly labelled QA records owned by that account.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

BASE_URL = os.getenv("LIVE_CRM_API_URL", "http://localhost:8000/api/v1")
EMAIL = os.getenv("LIVE_CRM_EMAIL")
PASSWORD = os.getenv("LIVE_CRM_PASSWORD")


def call(method: str, path: str, body=None, token: str | None = None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(
        BASE_URL + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers=headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, json.loads(response.read().decode())
    except urllib.error.HTTPError as error:
        raw = error.read().decode()
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"raw": raw}
        return error.code, payload


def assert_status(status: int, expected: int, label: str) -> None:
    if status != expected:
        raise RuntimeError(f"{label}: expected {expected}, received {status}")


def main() -> int:
    if not EMAIL or not PASSWORD:
        raise RuntimeError("Set LIVE_CRM_EMAIL and LIVE_CRM_PASSWORD before running this smoke test.")

    results = {}
    status, login = call("POST", "/auth/login", {"email": EMAIL, "password": PASSWORD})
    assert_status(status, 200, "login")
    token = login["access_token"]
    results["login_and_jwt"] = "PASS"

    status, me = call("GET", "/auth/me", token=token)
    assert_status(status, 200, "profile")
    if me["email"] != EMAIL:
        raise RuntimeError("profile: authenticated user did not match supplied account")
    results["authenticated_profile"] = "PASS"

    suffix = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    status, company = call("POST", "/companies", {"name": f"QA Company {suffix}", "industry": "Software"}, token)
    assert_status(status, 201, "company creation")
    status, contact = call("POST", "/contacts", {"first_name": "QA", "last_name": f"Contact{suffix}", "email": f"qa.{suffix}@example.test", "company_id": company["id"]}, token)
    assert_status(status, 201, "contact creation")
    status, lead = call("POST", "/leads", {"first_name": "QA", "last_name": f"Lead{suffix}", "email": f"lead.{suffix}@example.test", "phone": "9999999999", "source": "QA test"}, token)
    assert_status(status, 201, "lead creation")
    status, updated_lead = call("PATCH", f"/leads/{lead['id']}", {"status": "qualified"}, token)
    assert_status(status, 200, "lead update")
    if updated_lead["status"] != "qualified":
        raise RuntimeError("lead update: status was not persisted")
    results["company_contact_lead_crud"] = "PASS"

    status, opportunity = call("POST", "/opportunities", {"name": f"QA Deal {suffix}", "amount": 25000, "stage": "proposal", "probability": 50, "company_id": company["id"], "contact_id": contact["id"]}, token)
    assert_status(status, 201, "opportunity creation")
    status, moved = call("PATCH", f"/opportunities/{opportunity['id']}", {"stage": "negotiation"}, token)
    assert_status(status, 200, "opportunity stage update")
    if moved["stage"] != "negotiation":
        raise RuntimeError("opportunity stage update: change was not persisted")
    results["opportunity_pipeline"] = "PASS"

    status, activity = call("POST", "/activities", {"type": "follow_up", "subject": f"QA follow-up {suffix}", "lead_id": lead["id"]}, token)
    assert_status(status, 201, "activity creation")
    status, completed = call("PATCH", f"/activities/{activity['id']}", {"is_completed": True}, token)
    assert_status(status, 200, "activity completion")
    if not completed["is_completed"]:
        raise RuntimeError("activity completion: change was not persisted")
    status, dashboard = call("GET", "/dashboard/summary", token=token)
    assert_status(status, 200, "dashboard summary")
    if dashboard["total_leads"] < 1:
        raise RuntimeError("dashboard summary: expected at least one lead")
    results["activities_and_dashboard"] = "PASS"

    status, score = call("GET", f"/ai/leads/{lead['id']}/score", token=token)
    assert_status(status, 200, "lead scoring")
    if score["classification"] not in {"hot", "warm", "cold"}:
        raise RuntimeError("lead scoring: unknown classification")
    assert_status(call("POST", "/ai/email-draft", {"recipient_name": "QA", "purpose": "the proposal", "sender_name": "QA Tester"}, token)[0], 200, "email drafting")
    assert_status(call("POST", "/ai/conversation-summary", {"transcript": "The prospect requested a proposal. Send the proposal today. Schedule a call next week."}, token)[0], 200, "conversation summary")
    results["ai_assistance"] = "PASS"

    assert_status(call("GET", "/leads")[0], 401, "missing token enforcement")
    assert_status(call("GET", "/leads", token="invalid.token.value")[0], 401, "invalid token enforcement")
    results["authentication_enforcement"] = "PASS"

    assert_status(call("POST", "/auth/login", {"email": "' OR 1=1 --@example.test", "password": "not-a-real-password"})[0], 401, "SQL injection login")
    results["sql_injection_login"] = "PASS"

    status, xss_lead = call("POST", "/leads", {"first_name": "<script>alert(1)</script>", "last_name": f"Xss{suffix}", "source": "QA test"}, token)
    assert_status(status, 201, "XSS payload submission")
    if xss_lead["first_name"] != "<script>alert(1)</script>":
        raise RuntimeError("XSS payload test: server unexpectedly transformed submitted data")
    results["xss_api_storage"] = "PASS (frontend must render API text as escaped React content)"

    preflight = urllib.request.Request(BASE_URL + "/auth/register", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"}, method="OPTIONS")
    try:
        with urllib.request.urlopen(preflight, timeout=20) as response:
            allow_origin = response.headers.get("Access-Control-Allow-Origin")
    except urllib.error.HTTPError as error:
        allow_origin = error.headers.get("Access-Control-Allow-Origin")
    if allow_origin == "https://evil.example":
        raise RuntimeError("CORS: untrusted origin was allowed")
    results["cors_untrusted_origin"] = "PASS"

    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
