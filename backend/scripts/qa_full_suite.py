"""Comprehensive QA harness for the Clarity AI CRM.

Runs feature, security, business-scenario, and performance checks against a
running backend on http://localhost:8000. Results are written to
docs/qa_results.json and docs/qa_results_summary.json.

Run from backend/:
    .\\venv\\Scripts\\python.exe scripts\\qa_full_suite.py
"""

from __future__ import annotations

import base64
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone

BASE = os.getenv("CRM_API", "http://127.0.0.1:8000/api/v1")
DOCS = os.path.join(os.path.dirname(__file__), "..", "..", "docs")

RESULTS: list[dict] = []
STATE: dict = {}
SUFFIX = datetime.utcnow().strftime("%H%M%S")


# --------------------------------------------------------------------------- #
# HTTP client
# --------------------------------------------------------------------------- #
def _request(method: str, path: str, body=None, token=None, headers=None, raw=False):
    url = BASE + path
    data = None
    hdrs = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            payload = resp.read()
            status = resp.status
            content_type = resp.headers.get("content-type", "")
    except urllib.error.HTTPError as exc:
        payload = exc.read()
        status = exc.code
        content_type = exc.headers.get("content-type", "") if exc.headers else ""
    except Exception as exc:  # network/timeout
        return {"status": 0, "data": str(exc), "ms": round((time.perf_counter() - start) * 1000, 1), "content_type": ""}
    elapsed = round((time.perf_counter() - start) * 1000, 1)
    if raw:
        parsed = payload.decode("utf-8", "replace")
    else:
        try:
            parsed = json.loads(payload.decode("utf-8")) if payload else None
        except Exception:
            parsed = payload.decode("utf-8", "replace")
    return {"status": status, "data": parsed, "ms": elapsed, "content_type": content_type}


def api(method: str, path: str, body=None, token=None, headers=None, raw=False):
    return _request(method, path, body=body, token=token, headers=headers, raw=raw)


def upload(path: str, token: str, filename: str, content: bytes, content_type: str = "text/plain"):
    boundary = "----QAForm" + uuid.uuid4().hex
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode("utf-8") + content + f"\r\n--{boundary}--\r\n".encode("utf-8")
    return _raw_upload(path, token, body, boundary)


def _raw_upload(path: str, token: str, body: bytes, boundary: str):
    url = BASE + path
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
    req.add_header("Authorization", f"Bearer {token}")
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            payload = resp.read()
            status = resp.status
    except urllib.error.HTTPError as exc:
        payload = exc.read()
        status = exc.code
    try:
        parsed = json.loads(payload.decode("utf-8")) if payload else None
    except Exception:
        parsed = payload.decode("utf-8", "replace")
    return {"status": status, "data": parsed, "ms": round((time.perf_counter() - start) * 1000, 1)}


# --------------------------------------------------------------------------- #
# Result recording
# --------------------------------------------------------------------------- #
def record(module, feature, category, status, detail, ms=None, evidence=None):
    RESULTS.append(
        {
            "id": f"QA-{len(RESULTS) + 1:03d}",
            "module": module,
            "feature": feature,
            "category": category,
            "status": status,
            "detail": detail,
            "duration_ms": ms,
            "evidence": evidence,
            "recorded_at": datetime.utcnow().isoformat() + "Z",
        }
    )
    marker = {"PASS": "PASS", "FAIL": "FAIL", "BLOCKED": "BLOCK", "NOT TESTED": "N/T "}[status]
    print(f"[{marker}] {module} :: {feature} - {detail}")


def check(module, feature, condition, detail, category="Feature", ms=None, evidence=None):
    record(module, feature, category, "PASS" if condition else "FAIL", detail, ms=ms, evidence=evidence)
    return bool(condition)


def login(email, password):
    return api("POST", "/auth/login", {"email": email, "password": password})


# --------------------------------------------------------------------------- #
# Accounts
# --------------------------------------------------------------------------- #
ACCOUNTS = {
    "nexus": ("nexus@clarity.com", "nexus@123"),
    "ritesh": ("ritesh.deshpande@clarity.com", "ritesh@123"),
    "karan": ("karan.khabale@clarity.com", "karan@123"),
    "anish": ("anish.sontakke@clarity.com", "anish@123"),
    "prassana": ("prassana.kekare@clarity.com", "prassana@123"),
    "ojas": ("ojas.jadhav@clarity.com", "ojas@123"),
    "saish": ("saish.patil@clarity.com", "saish@123"),
    "shivraj": ("shivraj.patil@clarity.com", "shivraj@123"),
    "omkar": ("omkar.jadhav@clarity.com", "omkar@123"),
    "swaroop": ("swaroop.wydende@clarity.com", "swaroop@123"),
    "aditi": ("aditi.kulkarni@clarity.com", "aditi@123"),
    "sneha": ("sneha.deshmukh@clarity.com", "sneha@123"),
    "priya": ("priya.shinde@clarity.com", "priya@123"),
}


def bootstrap_sessions():
    for key, (email, password) in ACCOUNTS.items():
        resp = login(email, password)
        if resp["status"] == 200:
            STATE[key] = {"token": resp["data"]["access_token"], "user": resp["data"]["user"]}
        else:
            STATE[key] = {"token": None, "user": None, "error": resp}
    # Identity checks
    expected = {
        "nexus": "it_admin",
        "ritesh": "sales_manager",
        "karan": "sales_manager",
    }
    ok = True
    for key in ACCOUNTS:
        user = STATE[key]["user"]
        role_ok = user is not None and (expected.get(key, "sales_representative") == user["role"])
        ok = ok and role_ok
    check("Authentication", "All 13 seeded accounts authenticate with expected roles", ok, "13/13 logins verified" if ok else "One or more logins failed", category="Security")


def token(key):
    return STATE[key]["token"]


def uid(key):
    return STATE[key]["user"]["id"]


# --------------------------------------------------------------------------- #
# Feature tests
# --------------------------------------------------------------------------- #
def test_dashboard():
    r = api("GET", "/dashboard/summary", token=token("ritesh"))
    check("Dashboard", "Manager dashboard summary loads with all metrics", r["status"] == 200 and all(k in (r["data"] or {}) for k in ("total_leads", "open_opportunities", "pipeline_value", "won_revenue")), f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", "/dashboard/workspace", token=token("ritesh"))
    cards = (r["data"] or {}).get("cards", []) if r["status"] == 200 else []
    check("Dashboard", "Manager workspace returns cards, charts and tables", r["status"] == 200 and len(cards) >= 5 and bool((r["data"] or {}).get("charts")), f"HTTP {r['status']}, {len(cards)} cards", ms=r["ms"])

    r = api("GET", "/dashboard/workspace", token=token("anish"))
    cards = (r["data"] or {}).get("cards", []) if r["status"] == 200 else []
    check("Dashboard", "Agent workspace renders personal cards", r["status"] == 200 and any(c.get("key") == "my_leads" for c in cards), f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", "/dashboard/my-performance", token=token("anish"))
    data = r["data"] or {}
    check("My Performance", "Agent personal performance loads metrics and trend", r["status"] == 200 and bool(data.get("metrics")) and bool(data.get("revenue_trend")), f"HTTP {r['status']}, {len(data.get('metrics', []))} metrics", ms=r["ms"])

    r = api("GET", "/dashboard/my-performance", token=token("ritesh"))
    check("My Performance", "Manager personal performance loads", r["status"] == 200 and bool((r["data"] or {}).get("metrics")), f"HTTP {r['status']}", ms=r["ms"])


def test_cockpit():
    r = api("GET", "/cockpit", token=token("ritesh"))
    rows = (r["data"] or {}).get("team_load", []) if r["status"] == 200 else []
    names = {row.get("name") for row in rows}
    expected = {"Ritesh Deshpande", "Anish Sontakke", "Prassana Kekare", "Ojas Jadhav", "Saish Patil", "Shivraj Patil"}
    check("Team Cockpit", "Ritesh cockpit shows his team only", r["status"] == 200 and expected.issubset(names) and "Omkar Jadhav" not in names, f"HTTP {r['status']}, team={sorted(names)}", ms=r["ms"])

    r = api("GET", "/cockpit", token=token("karan"))
    rows = (r["data"] or {}).get("team_load", []) if r["status"] == 200 else []
    names = {row.get("name") for row in rows}
    expected = {"Karan Khabale", "Omkar Jadhav", "Swaroop Wydende", "Aditi Kulkarni", "Sneha Deshmukh", "Priya Shinde"}
    check("Team Cockpit", "Karan cockpit shows his team only", r["status"] == 200 and expected.issubset(names) and "Anish Sontakke" not in names, f"HTTP {r['status']}, team={sorted(names)}", ms=r["ms"])

    r = api("GET", "/cockpit", token=token("anish"))
    check("Team Cockpit", "Sales agent is denied the manager cockpit", r["status"] == 403, f"HTTP {r['status']}", category="Security")


def test_today():
    r = api("GET", "/ai/today", token=token("anish"))
    data = r["data"] or {}
    check("Today", "Today view returns prioritised work items", r["status"] == 200 and "counts" in data and "items" in data, f"HTTP {r['status']}, {len(data.get('items', []))} items", ms=r["ms"])


def test_chat():
    anish_id, omkar_id, priya_id = uid("anish"), uid("omkar"), uid("priya")
    key_payload = {
        "public_key": base64.b64encode(b"qa-public-key-" + uuid.uuid4().bytes).decode(),
        "encrypted_private_key": base64.b64encode(b"qa-private-key-" + uuid.uuid4().bytes).decode(),
        "private_iv": uuid.uuid4().hex[:16],
        "salt": uuid.uuid4().hex[:16],
    }
    r = api("POST", "/chat/keys", key_payload, token=token("anish"))
    check("Internal Chat", "Agent registers chat encryption keys", r["status"] == 201 and (r["data"] or {}).get("key_version", 0) >= 1, f"HTTP {r['status']}", ms=r["ms"])
    r = api("POST", "/chat/keys", {**key_payload, "public_key": base64.b64encode(b"qa-public-key-omkar-" + uuid.uuid4().bytes).decode()}, token=token("omkar"))
    check("Internal Chat", "Second agent registers chat encryption keys", r["status"] == 201, f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", "/chat/contacts", token=token("anish"))
    names = {c.get("full_name") for c in (r["data"] or [])} if r["status"] == 200 else set()
    check("Internal Chat", "Chat contact directory lists colleagues", r["status"] == 200 and "Omkar Jadhav" in names and "Nexus" not in names, f"HTTP {r['status']}, {len(names)} contacts", ms=r["ms"])

    conv = api("POST", "/chat/conversations", {
        "member_id": omkar_id,
        "wrapped_keys": [
            {"user_id": anish_id, "encrypted_key": "wrapped-key-for-anish-0001"},
            {"user_id": omkar_id, "encrypted_key": "wrapped-key-for-omkar-0001"},
        ],
    }, token=token("anish"))
    conversation_id = (conv["data"] or {}).get("id") if conv["status"] == 201 else None
    check("Internal Chat", "Direct conversation is created with wrapped keys", conv["status"] == 201 and conversation_id is not None, f"HTTP {conv['status']}", ms=conv["ms"])
    STATE["conversation_id"] = conversation_id

    ciphertext = base64.b64encode(b"qa-encrypted-message-" + uuid.uuid4().bytes).decode()
    msg = api("POST", f"/chat/conversations/{conversation_id}/messages", {"ciphertext": ciphertext, "iv": uuid.uuid4().hex[:16]}, token=token("anish"))
    message_id = (msg["data"] or {}).get("id") if msg["status"] == 201 else None
    check("Internal Chat", "Message is accepted and stored as ciphertext", msg["status"] == 201 and (msg["data"] or {}).get("ciphertext") == ciphertext, f"HTTP {msg['status']}", ms=msg["ms"])
    STATE["message_id"] = message_id

    r = api("GET", f"/chat/conversations/{conversation_id}/messages", token=token("omkar"))
    items = (r["data"] or {}).get("items", []) if r["status"] == 200 else []
    check("Internal Chat", "Recipient can read the encrypted conversation", r["status"] == 200 and any(i.get("id") == message_id for i in items), f"HTTP {r['status']}, {len(items)} messages", ms=r["ms"])

    r = api("GET", "/chat/unread-count", token=token("omkar"))
    check("Internal Chat", "Unread counter increments for the recipient", r["status"] == 200 and (r["data"] or {}).get("unread", 0) >= 1, f"HTTP {r['status']}, unread={(r['data'] or {}).get('unread')}", ms=r["ms"])

    r = api("POST", f"/chat/conversations/{conversation_id}/read", token=token("omkar"))
    check("Internal Chat", "Conversation can be marked read", r["status"] == 204, f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", "/chat/unread-count", token=token("omkar"))
    check("Internal Chat", "Unread counter clears after reading", r["status"] == 200 and (r["data"] or {}).get("unread", 1) == 0, f"HTTP {r['status']}, unread={(r['data'] or {}).get('unread')}", ms=r["ms"])

    r = api("GET", f"/chat/conversations/{conversation_id}/keys/me", token=token("anish"))
    check("Internal Chat", "Participant can fetch their wrapped conversation key", r["status"] == 200 and bool((r["data"] or {}).get("encrypted_key")), f"HTTP {r['status']}", ms=r["ms"])

    r = api("POST", f"/chat/conversations/{conversation_id}/messages/{message_id}/status", {"status": "delivered"}, token=token("omkar"))
    check("Internal Chat", "Delivery status can be recorded", r["status"] == 200 and (r["data"] or {}).get("status") == "delivered", f"HTTP {r['status']}", ms=r["ms"])

    # non-member isolation
    r = api("GET", f"/chat/conversations/{conversation_id}/messages", token=token("priya"))
    check("Internal Chat", "Non-member cannot read the conversation", r["status"] == 404, f"HTTP {r['status']}", category="Security")


def test_leads():
    lead_payload = {
        "first_name": "QA",
        "last_name": f"Lead{SUFFIX}",
        "email": f"qa.lead.{SUFFIX}@example.com",
        "phone": "9876501234",
        "source": "Website",
        "notes": "QA validation lead",
    }
    r = api("POST", "/leads", lead_payload, token=token("anish"))
    lead_id = (r["data"] or {}).get("id") if r["status"] == 201 else None
    STATE["lead_id"] = lead_id
    check("Leads", "Agent creates a lead", r["status"] == 201 and lead_id is not None and (r["data"] or {}).get("status") == "new", f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", "/leads", token=token("anish"))
    ids = {item.get("id") for item in (r["data"] or [])} if r["status"] == 200 else set()
    check("Leads", "Lead list returns the new record", r["status"] == 200 and lead_id in ids, f"HTTP {r['status']}, {len(ids)} leads", ms=r["ms"])

    r = api("GET", f"/leads/{lead_id}", token=token("anish"))
    check("Leads", "Lead detail loads", r["status"] == 200 and (r["data"] or {}).get("id") == lead_id, f"HTTP {r['status']}", ms=r["ms"])

    r = api("PATCH", f"/leads/{lead_id}", {"status": "contacted", "notes": "First call completed"}, token=token("anish"))
    check("Leads", "Lead status advances to contacted", r["status"] == 200 and (r["data"] or {}).get("status") == "contacted", f"HTTP {r['status']}", ms=r["ms"])

    r = api("PATCH", f"/leads/{lead_id}", {"status": "qualified"}, token=token("anish"))
    check("Leads", "Lead status advances to qualified", r["status"] == 200 and (r["data"] or {}).get("status") == "qualified", f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", f"/leads?search=Lead{SUFFIX}", token=token("anish"))
    check("Leads", "Lead search finds the record", r["status"] == 200 and any(i.get("id") == lead_id for i in (r["data"] or [])), f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", "/leads?status=qualified", token=token("anish"))
    check("Leads", "Lead status filter returns qualified leads", r["status"] == 200 and any(i.get("id") == lead_id for i in (r["data"] or [])), f"HTTP {r['status']}", ms=r["ms"])

    # duplicate + merge
    dup_email = f"qa.dup.{SUFFIX}@example.com"
    a = api("POST", "/leads", {"first_name": "QA", "last_name": f"DupA{SUFFIX}", "email": dup_email, "source": "Referral"}, token=token("anish"))
    b = api("POST", "/leads", {"first_name": "QA", "last_name": f"DupB{SUFFIX}", "email": dup_email, "source": "Referral"}, token=token("anish"))
    a_id = (a["data"] or {}).get("id") if a["status"] == 201 else None
    b_id = (b["data"] or {}).get("id") if b["status"] == 201 else None
    r = api("GET", f"/leads/{a_id}/duplicates", token=token("anish"))
    dup_ids = {item.get("id") for item in (r["data"] or {}).get("items", [])} if r["status"] == 200 else set()
    check("Leads", "Duplicate detection finds the matching lead", r["status"] == 200 and b_id in dup_ids, f"HTTP {r['status']}, duplicates={sorted(dup_ids)}", ms=r["ms"])

    r = api("POST", f"/leads/{a_id}/merge", {"duplicate_ids": [b_id]}, token=token("anish"))
    check("Leads", "Duplicate leads can be merged", r["status"] == 200 and b_id in ((r["data"] or {}).get("merged_ids") or []), f"HTTP {r['status']}", ms=r["ms"])
    r = api("GET", f"/leads/{b_id}", token=token("anish"))
    check("Leads", "Merged duplicate is archived", r["status"] == 404, f"HTTP {r['status']}", ms=r["ms"])

    # conversion
    conv = api("POST", f"/leads/{lead_id}/convert", {
        "name": f"QA Opportunity {SUFFIX}",
        "amount": 250000,
        "stage": "qualification",
        "probability": 40,
        "solution_type": "hardware",
        "oem_vendor": "Dell",
        "sku_reference": "DELL-R750-QA",
        "license_seats": 25,
        "contract_term_months": 12,
        "renewal_date": (datetime.utcnow() + timedelta(days=60)).isoformat(),
        "tender_due_date": (datetime.utcnow() + timedelta(days=20)).isoformat(),
        "quote_reference": f"QT-{SUFFIX}",
        "gross_margin_percent": 18,
        "expected_close_date": (datetime.utcnow() + timedelta(days=45)).isoformat(),
    }, token=token("anish"))
    opportunity_id = ((conv["data"] or {}).get("opportunity") or {}).get("id") if conv["status"] == 201 else None
    STATE["converted_opportunity_id"] = opportunity_id
    check("Leads", "Qualified lead converts into an IT opportunity", conv["status"] == 201 and opportunity_id is not None and ((conv["data"] or {}).get("lead") or {}).get("status") == "converted", f"HTTP {conv['status']}", ms=conv["ms"])


def test_contacts_companies():
    company = api("POST", "/companies", {
        "name": f"QA Infotech {SUFFIX}",
        "website": "https://qa-infotech.example.com",
        "industry": "IT Services",
        "phone": "02012345678",
        "address": "Pune, Maharashtra",
    }, token=token("anish"))
    company_id = (company["data"] or {}).get("id") if company["status"] == 201 else None
    STATE["company_id"] = company_id
    check("Contacts", "Company can be created", company["status"] == 201 and company_id is not None, f"HTTP {company['status']}", ms=company["ms"])

    r = api("GET", "/companies?search=" + urllib.parse.quote(f"QA Infotech {SUFFIX}"), token=token("anish"))
    check("Contacts", "Company search returns the record", r["status"] == 200 and any(i.get("id") == company_id for i in (r["data"] or [])), f"HTTP {r['status']}", ms=r["ms"])

    r = api("PATCH", f"/companies/{company_id}", {"industry": "IT Distribution", "phone": "02087654321"}, token=token("anish"))
    check("Contacts", "Company details can be edited", r["status"] == 200 and (r["data"] or {}).get("industry") == "IT Distribution", f"HTTP {r['status']}", ms=r["ms"])

    contact = api("POST", "/contacts", {
        "first_name": "QA",
        "last_name": f"Contact{SUFFIX}",
        "email": f"qa.contact.{SUFFIX}@example.com",
        "phone": "9822011223",
        "title": "IT Procurement Head",
        "company_id": company_id,
    }, token=token("anish"))
    contact_id = (contact["data"] or {}).get("id") if contact["status"] == 201 else None
    STATE["contact_id"] = contact_id
    check("Contacts", "Contact is created and linked to a company", contact["status"] == 201 and contact_id is not None and (contact["data"] or {}).get("company_id") == company_id, f"HTTP {contact['status']}", ms=contact["ms"])

    r = api("GET", f"/contacts?search=Contact{SUFFIX}", token=token("anish"))
    check("Contacts", "Contact search returns the record", r["status"] == 200 and any(i.get("id") == contact_id for i in (r["data"] or [])), f"HTTP {r['status']}", ms=r["ms"])

    r = api("PATCH", f"/contacts/{contact_id}", {"title": "IT Head", "phone": "9822011999"}, token=token("anish"))
    check("Contacts", "Contact details can be edited", r["status"] == 200 and (r["data"] or {}).get("title") == "IT Head", f"HTTP {r['status']}", ms=r["ms"])


def test_pipeline():
    opp = api("POST", "/opportunities", {
        "name": f"QA Cloud Deal {SUFFIX}",
        "amount": 480000,
        "stage": "qualification",
        "probability": 35,
        "source": "Tender",
        "solution_type": "cloud",
        "oem_vendor": "Microsoft",
        "sku_reference": "MS-AZURE-QA",
        "license_seats": 120,
        "contract_term_months": 24,
        "renewal_date": (datetime.utcnow() + timedelta(days=30)).isoformat(),
        "tender_due_date": (datetime.utcnow() + timedelta(days=10)).isoformat(),
        "quote_reference": f"QC-{SUFFIX}",
        "gross_margin_percent": 12,
        "expected_close_date": (datetime.utcnow() + timedelta(days=30)).isoformat(),
        "company_id": STATE.get("company_id"),
        "contact_id": STATE.get("contact_id"),
    }, token=token("anish"))
    opp_id = (opp["data"] or {}).get("id") if opp["status"] == 201 else None
    STATE["opportunity_id"] = opp_id
    check("Pipelines", "Agent creates an IT solution opportunity", opp["status"] == 201 and opp_id is not None, f"HTTP {opp['status']}", ms=opp["ms"])

    r = api("GET", "/opportunities", token=token("anish"))
    check("Pipelines", "Pipeline list returns the opportunity", r["status"] == 200 and any(i.get("id") == opp_id for i in (r["data"] or [])), f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", "/opportunities?solution_type=cloud", token=token("anish"))
    check("Pipelines", "Solution-type filter works", r["status"] == 200 and any(i.get("id") == opp_id for i in (r["data"] or [])), f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", "/opportunities?oem_vendor=Microsoft", token=token("anish"))
    check("Pipelines", "OEM/vendor filter works", r["status"] == 200 and any(i.get("id") == opp_id for i in (r["data"] or [])), f"HTTP {r['status']}", ms=r["ms"])

    for stage in ("proposal", "negotiation"):
        r = api("PATCH", f"/opportunities/{opp_id}", {"stage": stage, "probability": 55 if stage == "proposal" else 75}, token=token("anish"))
        check("Pipelines", f"Deal moves to {stage}", r["status"] == 200 and (r["data"] or {}).get("stage") == stage, f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", "/opportunities/renewals?days=180", token=token("anish"))
    items = r["data"] or [] if r["status"] == 200 else []
    kinds = {(i.get("kind"), i.get("opportunity_id")) for i in items}
    check("Pipelines", "Renewal and tender calendar returns upcoming items", r["status"] == 200 and ("renewal", opp_id) in kinds and ("tender", opp_id) in kinds, f"HTTP {r['status']}, {len(items)} items", ms=r["ms"])

    r = api("PATCH", f"/opportunities/{opp_id}", {"stage": "won"}, token=token("anish"))
    check("Pipelines", "Deal can be marked won", r["status"] == 200 and (r["data"] or {}).get("stage") == "won", f"HTTP {r['status']}", ms=r["ms"])

    # lost deal for report coverage
    lost = api("POST", "/opportunities", {
        "name": f"QA Lost Deal {SUFFIX}",
        "amount": 90000,
        "stage": "qualification",
        "source": "Website",
        "solution_type": "cybersecurity",
        "gross_margin_percent": 8,
        "expected_close_date": (datetime.utcnow() + timedelta(days=15)).isoformat(),
    }, token=token("anish"))
    lost_id = (lost["data"] or {}).get("id") if lost["status"] == 201 else None
    r = api("PATCH", f"/opportunities/{lost_id}", {"stage": "lost", "lost_reason": "Price too high"}, token=token("anish"))
    check("Pipelines", "Deal can be marked lost with a reason", r["status"] == 200 and (r["data"] or {}).get("lost_reason") == "Price too high", f"HTTP {r['status']}", ms=r["ms"])


def test_activities():
    lead_id = STATE.get("lead_id")
    contact_id = STATE.get("contact_id")
    opp_id = STATE.get("opportunity_id")
    now = datetime.utcnow()

    call = api("POST", "/activities", {
        "type": "call",
        "subject": f"QA discovery call {SUFFIX}",
        "description": "Discussed server refresh and licensing.",
        "lead_id": lead_id,
        "contact_id": contact_id,
        "opportunity_id": opp_id,
        "interaction_at": (now - timedelta(days=1)).isoformat(),
        "outcome": "Connected",
        "pain_points": "End-of-support hardware",
        "budget_signal": "Approved",
        "decision_maker": "CIO",
        "next_action": "Send proposal",
        "follow_up_at": (now + timedelta(days=3)).isoformat(),
    }, token=token("anish"))
    call_id = (call["data"] or {}).get("id") if call["status"] == 201 else None
    check("Activities", "Call note with qualification fields is created", call["status"] == 201 and call_id is not None, f"HTTP {call['status']}", ms=call["ms"])

    meeting = api("POST", "/activities", {
        "type": "meeting",
        "subject": f"QA solution demo {SUFFIX}",
        "description": "Demonstrated cloud migration plan.",
        "opportunity_id": opp_id,
        "due_at": (now - timedelta(hours=2)).isoformat(),
    }, token=token("anish"))
    meeting_id = (meeting["data"] or {}).get("id") if meeting["status"] == 201 else None
    check("Activities", "Meeting is scheduled", meeting["status"] == 201 and meeting_id is not None, f"HTTP {meeting['status']}", ms=meeting["ms"])

    follow = api("POST", "/activities", {
        "type": "follow_up",
        "subject": f"QA overdue follow-up {SUFFIX}",
        "due_at": (now - timedelta(days=2)).isoformat(),
        "lead_id": lead_id,
        "next_action": "Confirm PO date",
    }, token=token("anish"))
    follow_id = (follow["data"] or {}).get("id") if follow["status"] == 201 else None
    check("Activities", "Follow-up task is created", follow["status"] == 201 and follow_id is not None, f"HTTP {follow['status']}", ms=follow["ms"])

    r = api("PATCH", f"/activities/{meeting_id}", {"is_completed": True, "outcome": "Completed"}, token=token("anish"))
    check("Activities", "Meeting can be marked complete", r["status"] == 200 and (r["data"] or {}).get("is_completed") is True and (r["data"] or {}).get("completed_at"), f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", "/activities", token=token("anish"))
    ids = {i.get("id") for i in (r["data"] or [])} if r["status"] == 200 else set()
    check("Activities", "Activity list returns calls, meetings and follow-ups", r["status"] == 200 and {call_id, meeting_id, follow_id}.issubset(ids), f"HTTP {r['status']}, {len(ids)} activities", ms=r["ms"])

    # attachment round trip
    content = b"QA attachment content for CRM validation."
    up = upload(f"/activities/{call_id}/attachments", token("anish"), "qa-note.txt", content)
    attachment_id = (up["data"] or {}).get("id") if up["status"] == 201 else None
    check("Activities", "File attachment uploads to an activity", up["status"] == 201 and attachment_id is not None and (up["data"] or {}).get("size_bytes") == len(content), f"HTTP {up['status']}", ms=up.get("ms"))

    down = api("GET", f"/activities/attachments/{attachment_id}/download", token=token("anish"), raw=True)
    check("Activities", "Attachment downloads with matching content", down["status"] == 200 and down["data"] == content.decode(), f"HTTP {down['status']}", ms=down["ms"])

    r = api("DELETE", f"/activities/attachments/{attachment_id}", token=token("anish"))
    check("Activities", "Attachment can be deleted", r["status"] == 204, f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", f"/timeline/lead/{lead_id}", token=token("anish"))
    events = (r["data"] or {}).get("events", []) if r["status"] == 200 else []
    check("Activities", "Entity timeline returns activity events", r["status"] == 200 and len(events) >= 1, f"HTTP {r['status']}, {len(events)} events", ms=r["ms"])


def test_reports():
    r = api("POST", "/reports/generate?period=weekly", token=token("anish"))
    report_id = (r["data"] or {}).get("id") if r["status"] == 201 else None
    payload = (r["data"] or {}).get("payload", {}) if r["status"] == 201 else {}
    metrics = payload.get("metrics", {})
    check("Reports", "Weekly report generates with metrics and recommendations", r["status"] == 201 and bool(metrics) and bool(payload.get("recommendations")), f"HTTP {r['status']}", ms=r["ms"])
    STATE["report_id"] = report_id
    check("Reports", "Report reflects won deal revenue", metrics.get("won_deals", 0) >= 1 and metrics.get("won_revenue", 0) > 0, f"won_deals={metrics.get('won_deals')}, won_revenue={metrics.get('won_revenue')}", category="Business")

    r = api("GET", "/reports", token=token("anish"))
    check("Reports", "Report history lists the generated report", r["status"] == 200 and any(i.get("id") == report_id for i in (r["data"] or [])), f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", f"/reports/{report_id}", token=token("anish"))
    check("Reports", "Saved report detail loads", r["status"] == 200 and (r["data"] or {}).get("id") == report_id, f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", f"/reports/{report_id}/csv", token=token("anish"), raw=True)
    check("Reports", "Report exports to CSV", r["status"] == 200 and "Section" in (r["data"] or "") and "text/csv" in r.get("content_type", ""), f"HTTP {r['status']}, {r.get('content_type')}", ms=r["ms"])

    m = api("POST", "/reports/generate?period=monthly", token=token("ritesh"))
    check("Reports", "Manager generates a monthly team report", m["status"] == 201 and bool(((m["data"] or {}).get("payload") or {}).get("agents")), f"HTTP {m['status']}", ms=m["ms"])
    STATE["manager_report_id"] = (m["data"] or {}).get("id")

    r = api("DELETE", f"/reports/{report_id}", token=token("anish"))
    check("Reports", "Report can be deleted by its creator", r["status"] == 204, f"HTTP {r['status']}", ms=r["ms"])


def test_ai():
    opp_id = STATE.get("opportunity_id")
    # A dedicated qualified lead so scoring and next-action reflect an active lead.
    scoring = api("POST", "/leads", {
        "first_name": "QA",
        "last_name": f"Scoring{SUFFIX}",
        "email": f"qa.scoring.{SUFFIX}@example.com",
        "phone": "9812345670",
        "source": "Referral",
    }, token=token("anish"))
    scoring_id = (scoring["data"] or {}).get("id") if scoring["status"] == 201 else None
    if scoring_id:
        api("PATCH", f"/leads/{scoring_id}", {"status": "contacted"}, token=token("anish"))
        api("PATCH", f"/leads/{scoring_id}", {"status": "qualified"}, token=token("anish"))
    r = api("GET", f"/ai/leads/{scoring_id}/score", token=token("anish"))
    data = r["data"] or {}
    check("AI Assistants", "Lead scoring returns score and classification", r["status"] == 200 and data.get("score", 0) >= 70 and data.get("classification") == "hot", f"HTTP {r['status']}, score={data.get('score')}, {data.get('classification')}", ms=r["ms"])

    r = api("GET", f"/ai/leads/{scoring_id}/next-action", token=token("anish"))
    check("AI Assistants", "Next-best-action recommends a concrete step", r["status"] == 200 and bool((r["data"] or {}).get("action")) and (r["data"] or {}).get("action") != "No action needed", f"HTTP {r['status']}, action={(r['data'] or {}).get('action')}", ms=r["ms"])

    r = api("GET", "/ai/deal-risks", token=token("anish"))
    check("AI Assistants", "Deal risk list returns scoped risks", r["status"] == 200 and "items" in (r["data"] or {}), f"HTTP {r['status']}, {len((r['data'] or {}).get('items', []))} risks", ms=r["ms"])

    r = api("GET", f"/ai/opportunities/{opp_id}/risk", token=token("anish"))
    check("AI Assistants", "Per-deal risk explains score and action", r["status"] == 200 and (r["data"] or {}).get("risk_level") in {"low", "medium", "high"} and bool((r["data"] or {}).get("reasons")), f"HTTP {r['status']}, risk={(r['data'] or {}).get('risk_level')}", ms=r["ms"])

    r = api("POST", "/ai/email-draft", {"recipient_name": "QA Buyer", "purpose": "Follow up on the server refresh proposal", "sender_name": "Anish Sontakke"}, token=token("anish"))
    check("AI Assistants", "Email draft generates subject and body", r["status"] == 200 and bool((r["data"] or {}).get("subject")) and bool((r["data"] or {}).get("body")), f"HTTP {r['status']}", ms=r["ms"])

    transcript = "The customer wants to refresh 40 servers this quarter. They asked for a revised quote and a follow up call next week. Budget is approved."
    r = api("POST", "/ai/conversation-summary", {"transcript": transcript}, token=token("anish"))
    check("AI Assistants", "Conversation summary returns summary and next actions", r["status"] == 200 and bool((r["data"] or {}).get("summary")) and bool((r["data"] or {}).get("next_actions")), f"HTTP {r['status']}", ms=r["ms"])

    r = api("POST", "/ai/meetings/summarize", {
        "transcript": "We reviewed the firewall renewal. The customer raised a pricing objection and asked us to send a revised quote. Follow up on Friday.",
        "lead_id": scoring_id,
        "opportunity_id": opp_id,
        "create_tasks": True,
        "task_due_at": (datetime.utcnow() + timedelta(days=3)).isoformat(),
    }, token=token("anish"))
    check("Call Notes", "Call transcript summarises and creates follow-up tasks", r["status"] == 200 and bool((r["data"] or {}).get("summary")) and bool((r["data"] or {}).get("tasks")), f"HTTP {r['status']}, {len((r['data'] or {}).get('tasks', []))} tasks", ms=r["ms"])


def test_notifications():
    r = api("GET", "/notifications", token=token("anish"))
    check("Notifications", "Notification feed loads", r["status"] == 200 and isinstance(r["data"], list), f"HTTP {r['status']}, {len(r['data'] or [])} notifications", ms=r["ms"])

    r = api("GET", "/notifications/unread-count", token=token("anish"))
    check("Notifications", "Unread notification count loads", r["status"] == 200 and "unread" in (r["data"] or {}), f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", "/notifications/preferences", token=token("anish"))
    prefs = r["data"] or []
    check("Notifications", "Notification preference matrix loads", r["status"] == 200 and len(prefs) >= 10, f"HTTP {r['status']}, {len(prefs)} rows", ms=r["ms"])

    r = api("PUT", "/notifications/preferences", [{"event": "lead.assigned", "channel": "in_app", "enabled": False}], token=token("anish"))
    check("Notifications", "Notification preferences can be updated", r["status"] == 200 and any(p.get("event") == "lead.assigned" and p.get("channel") == "in_app" and p.get("enabled") is False for p in (r["data"] or [])), f"HTTP {r['status']}", ms=r["ms"])
    api("PUT", "/notifications/preferences", [{"event": "lead.assigned", "channel": "in_app", "enabled": True}], token=token("anish"))

    r = api("POST", "/notifications/reminders", {"subject": f"QA reminder {SUFFIX}", "message": "Call the customer", "due_at": (datetime.utcnow() + timedelta(hours=4)).isoformat(), "lead_id": STATE.get("lead_id")}, token=token("anish"))
    check("Notifications", "Shared reminder can be created", r["status"] == 201 and (r["data"] or {}).get("activity_id"), f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", "/notifications/reminders/due", token=token("anish"))
    check("Notifications", "Due reminders endpoint loads", r["status"] == 200 and isinstance(r["data"], list), f"HTTP {r['status']}", ms=r["ms"])

    r = api("POST", "/notifications/scan", token=token("ritesh"))
    check("Notifications", "Manager can run the overdue/stalled scan", r["status"] == 200 and "notifications_created" in (r["data"] or {}), f"HTTP {r['status']}", ms=r["ms"])

    r = api("POST", "/notifications/read-all", token=token("anish"))
    check("Notifications", "Mark-all-read works", r["status"] == 200 and "updated" in (r["data"] or {}), f"HTTP {r['status']}", ms=r["ms"])


def test_profile():
    r = api("GET", "/auth/me", token=token("anish"))
    check("My Profile", "Profile loads for the signed-in user", r["status"] == 200 and (r["data"] or {}).get("email") == ACCOUNTS["anish"][0], f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", "/auth/onboarding", token=token("anish"))
    check("My Profile", "Onboarding status loads", r["status"] == 200 and "completed" in (r["data"] or {}), f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", "/auth/sessions", token=token("anish"))
    check("My Profile", "Active sessions list loads", r["status"] == 200 and len(r["data"] or []) >= 1, f"HTTP {r['status']}, {len(r['data'] or [])} sessions", ms=r["ms"])

    r = api("PATCH", "/auth/me", {"job_title": "Sales Agent"}, token=token("anish"))
    check("My Profile", "Agent profile editing is restricted by policy", r["status"] == 403, f"HTTP {r['status']}", category="Security")

    r = api("PATCH", "/auth/me", {"job_title": "Superadmin"}, token=token("nexus"))
    check("My Profile", "Superadmin can update their own profile", r["status"] == 200 and (r["data"] or {}).get("job_title") == "Superadmin", f"HTTP {r['status']}", ms=r["ms"])


def test_admin():
    r = api("GET", "/admin/users", token=token("nexus"))
    users = r["data"] or []
    check("Superadmin Monitoring", "User directory lists all 13 accounts", r["status"] == 200 and len(users) == 13, f"HTTP {r['status']}, {len(users)} users", ms=r["ms"])

    r = api("GET", "/admin/users?role=sales_representative", token=token("nexus"))
    check("Superadmin Monitoring", "User directory filters by role", r["status"] == 200 and len(r["data"] or []) == 10, f"HTTP {r['status']}, {len(r['data'] or [])} agents", ms=r["ms"])

    r = api("GET", "/admin/organization/summary", token=token("nexus"))
    data = r["data"] or {}
    check("Superadmin Monitoring", "Organization summary shows 13 users, 2 teams", r["status"] == 200 and data.get("users") == 13 and data.get("teams") >= 2, f"HTTP {r['status']}, users={data.get('users')}, teams={data.get('teams')}", ms=r["ms"])

    r = api("GET", "/admin/system/health", token=token("nexus"))
    data = r["data"] or {}
    check("Superadmin Monitoring", "System health reports database connectivity", r["status"] == 200 and data.get("database_connected") is True and data.get("status") == "ok", f"HTTP {r['status']}, db={data.get('database_connected')}, latency={data.get('database_latency_ms')}ms", ms=r["ms"])

    r = api("GET", "/admin/security/summary", token=token("nexus"))
    check("Superadmin Monitoring", "Security summary returns login and session counters", r["status"] == 200 and "active_sessions" in (r["data"] or {}), f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", "/admin/audit-logs", token=token("nexus"))
    check("Superadmin Monitoring", "Audit log is populated", r["status"] == 200 and len(r["data"] or []) > 0, f"HTTP {r['status']}, {len(r['data'] or [])} entries", ms=r["ms"])

    r = api("GET", "/admin/teams", token=token("nexus"))
    check("Superadmin Monitoring", "Team directory loads", r["status"] == 200 and len(r["data"] or []) >= 2, f"HTTP {r['status']}, {len(r['data'] or [])} teams", ms=r["ms"])

    r = api("GET", "/admin/territories", token=token("nexus"))
    check("Superadmin Monitoring", "Territory directory loads", r["status"] == 200 and isinstance(r["data"], list), f"HTTP {r['status']}", ms=r["ms"])

    r = api("GET", "/admin/sessions", token=token("nexus"))
    check("Superadmin Monitoring", "Active session monitor loads", r["status"] == 200 and len(r["data"] or []) >= 1, f"HTTP {r['status']}, {len(r['data'] or [])} sessions", ms=r["ms"])

    r = api("GET", "/admin/invites", token=token("nexus"))
    check("Superadmin Monitoring", "Invitation directory loads", r["status"] == 200 and isinstance(r["data"], list), f"HTTP {r['status']}", ms=r["ms"])

    invite = api("POST", "/admin/invites", {"email": f"qa.invite.{SUFFIX}@clarity.com", "full_name": "QA Invite", "role": "sales_representative", "team_id": STATE["ritesh"]["user"]["team_id"], "manager_id": uid("ritesh")}, token=token("nexus"))
    invite_id = (invite["data"] or {}).get("id") if invite["status"] == 201 else None
    check("Superadmin Monitoring", "Superadmin can create an invitation", invite["status"] == 201 and bool((invite["data"] or {}).get("invite_url")), f"HTTP {invite['status']}", ms=invite["ms"])
    if invite_id:
        r = api("DELETE", f"/admin/invites/{invite_id}", token=token("nexus"))
        check("Superadmin Monitoring", "Invitation can be revoked", r["status"] == 204, f"HTTP {r['status']}", ms=r["ms"])

    team = api("POST", "/admin/teams", {"name": f"QA Validation Team {SUFFIX}", "department": "QA", "description": "Temporary QA team"}, token=token("nexus"))
    team_id = (team["data"] or {}).get("id") if team["status"] == 201 else None
    check("Superadmin Monitoring", "Superadmin can create a team", team["status"] == 201 and team_id is not None, f"HTTP {team['status']}", ms=team["ms"])
    if team_id:
        r = api("PATCH", f"/admin/teams/{team_id}", {"description": "QA team updated", "is_active": False}, token=token("nexus"))
        check("Superadmin Monitoring", "Team can be updated and deactivated", r["status"] == 200 and (r["data"] or {}).get("is_active") is False, f"HTTP {r['status']}", ms=r["ms"])

    terr = api("POST", "/admin/territories", {"name": f"QA Validation Territory {SUFFIX}", "region": "West", "description": "Temporary QA territory"}, token=token("nexus"))
    terr_id = (terr["data"] or {}).get("id") if terr["status"] == 201 else None
    check("Superadmin Monitoring", "Superadmin can create a territory", terr["status"] == 201 and terr_id is not None, f"HTTP {terr['status']}", ms=terr["ms"])
    if terr_id:
        r = api("PATCH", f"/admin/territories/{terr_id}", {"description": "QA territory updated", "is_active": False}, token=token("nexus"))
        check("Superadmin Monitoring", "Territory can be updated and deactivated", r["status"] == 200 and (r["data"] or {}).get("is_active") is False, f"HTTP {r['status']}", ms=r["ms"])


# --------------------------------------------------------------------------- #
# Security tests
# --------------------------------------------------------------------------- #
def test_security():
    r = login("nobody@clarity.com", "WrongPass!2026")
    check("Security", "Unknown email login is rejected", r["status"] == 401, f"HTTP {r['status']}", category="Security")

    r = api("GET", "/dashboard/summary")
    check("Security", "Missing token is rejected", r["status"] == 401, f"HTTP {r['status']}", category="Security")

    r = api("GET", "/dashboard/summary", token="invalid.jwt.token")
    check("Security", "Invalid token is rejected", r["status"] == 401, f"HTTP {r['status']}", category="Security")

    r = api("POST", "/auth/register", {"email": "public@clarity.com", "full_name": "Public User", "password": "Public!2026"})
    check("Security", "Public registration is disabled", r["status"] == 403, f"HTTP {r['status']}", category="Security")

    # Superadmin cannot touch customer data
    for path in ("/leads", "/contacts", "/companies", "/opportunities", "/activities", "/reports", "/chat/contacts", "/ai/today", "/notifications"):
        r = api("GET", path, token=token("nexus"))
        check("Security", f"Superadmin denied customer endpoint {path}", r["status"] == 403, f"HTTP {r['status']}", category="Security")

    r = api("GET", "/dashboard/summary", token=token("nexus"))
    check("Security", "Superadmin denied business dashboard summary", r["status"] == 403, f"HTTP {r['status']}", category="Security")

    r = api("GET", "/dashboard/workspace", token=token("nexus"))
    data = r["data"] or {}
    check("Security", "Superadmin workspace exposes only security data", r["status"] == 200 and data.get("role") == "it_admin" and all(c.get("key") in {"active_users", "deactivated_users", "pending_invites", "active_sessions", "failed_logins"} for c in data.get("cards", [])), f"HTTP {r['status']}, cards={[c.get('key') for c in data.get('cards', [])]}", category="Security")

    # Admin endpoints blocked for manager/agent
    for key in ("ritesh", "karan", "anish"):
        r = api("GET", "/admin/users", token=token(key))
        check("Security", f"{key.title()} denied admin user directory", r["status"] == 403, f"HTTP {r['status']}", category="Security")
        r = api("GET", "/admin/audit-logs", token=token(key))
        check("Security", f"{key.title()} denied audit log", r["status"] == 403, f"HTTP {r['status']}", category="Security")

    # Cross-team isolation
    omkar_lead = api("POST", "/leads", {"first_name": "QA", "last_name": f"KaranTeam{SUFFIX}", "email": f"qa.karan.{SUFFIX}@example.com", "source": "Event"}, token=token("omkar"))
    omkar_lead_id = (omkar_lead["data"] or {}).get("id") if omkar_lead["status"] == 201 else None
    STATE["omkar_lead_id"] = omkar_lead_id

    r = api("GET", "/leads?limit=100", token=token("ritesh"))
    ids = {i.get("id") for i in (r["data"] or [])} if r["status"] == 200 else set()
    check("Security", "Ritesh team lead list excludes Karan's team lead", omkar_lead_id not in ids, f"Ritesh sees {len(ids)} leads", category="Security")

    r = api("GET", f"/leads/{omkar_lead_id}", token=token("ritesh"))
    check("Security", "Ritesh cannot open Karan's team lead by id", r["status"] == 404, f"HTTP {r['status']}", category="Security")

    r = api("GET", f"/leads/{STATE.get('lead_id')}", token=token("karan"))
    check("Security", "Karan cannot open Ritesh's team lead by id", r["status"] == 404, f"HTTP {r['status']}", category="Security")

    r = api("GET", f"/leads/{omkar_lead_id}", token=token("anish"))
    check("Security", "Agent cannot open another agent's lead", r["status"] == 404, f"HTTP {r['status']}", category="Security")

    r = api("GET", "/leads?limit=100", token=token("anish"))
    owners = {i.get("owner_id") for i in (r["data"] or [])} if r["status"] == 200 else set()
    check("Security", "Agent lead list is limited to their own records", r["status"] == 200 and owners.issubset({uid("anish")}), f"owners={sorted(owners)}", category="Security")

    r = api("POST", "/leads", {"first_name": "QA", "last_name": "CrossTeam", "owner_id": uid("omkar")}, token=token("anish"))
    check("Security", "Agent cannot assign a lead to another agent", r["status"] == 403, f"HTTP {r['status']}", category="Security")

    r = api("POST", "/leads", {"first_name": "QA", "last_name": "CrossTeamManager", "owner_id": uid("omkar")}, token=token("ritesh"))
    check("Security", "Manager cannot assign a lead across teams", r["status"] == 403, f"HTTP {r['status']}", category="Security")

    # Assignment within team
    r = api("POST", "/admin/assignments", {"entity_type": "lead", "entity_id": STATE.get("lead_id"), "owner_id": uid("saish")}, token=token("ritesh"))
    check("Business Scenarios", "Manager reassigns a lead within the team", r["status"] == 200 and (r["data"] or {}).get("owner_id") == uid("saish"), f"HTTP {r['status']}", category="Business")
    r = api("GET", f"/leads/{STATE.get('lead_id')}", token=token("saish"))
    check("Business Scenarios", "New owner can access the reassigned lead", r["status"] == 200 and (r["data"] or {}).get("owner_id") == uid("saish"), f"HTTP {r['status']}", category="Business")
    r = api("GET", f"/leads/{STATE.get('lead_id')}", token=token("anish"))
    check("Business Scenarios", "Previous owner loses access after reassignment", r["status"] == 404, f"HTTP {r['status']}", category="Business")
    # restore to Anish for later checks
    api("POST", "/admin/assignments", {"entity_type": "lead", "entity_id": STATE.get("lead_id"), "owner_id": uid("anish")}, token=token("ritesh"))

    r = api("POST", "/admin/assignments", {"entity_type": "lead", "entity_id": STATE.get("lead_id"), "owner_id": uid("omkar")}, token=token("ritesh"))
    check("Security", "Manager cannot reassign across teams", r["status"] == 404, f"HTTP {r['status']}", category="Security")

    # Private notes
    private = api("POST", "/activities", {"type": "note", "subject": f"QA private note {SUFFIX}", "description": "Confidential coaching note", "visibility": "private", "lead_id": STATE.get("lead_id")}, token=token("anish"))
    private_id = (private["data"] or {}).get("id") if private["status"] == 201 else None
    check("Activities", "Private note is created for the author", private["status"] == 201 and private_id is not None, f"HTTP {private['status']}", ms=private["ms"])
    r = api("GET", f"/activities/{private_id}", token=token("ritesh"))
    check("Security", "Manager cannot read an agent's private note", r["status"] == 404, f"HTTP {r['status']}", category="Security")
    r = api("GET", "/activities?limit=200", token=token("ritesh"))
    ids = {i.get("id") for i in (r["data"] or [])} if r["status"] == 200 else set()
    check("Security", "Private note is hidden from team activity lists", private_id not in ids, f"Ritesh sees {len(ids)} activities", category="Security")

    shared = api("POST", "/activities", {"type": "note", "subject": f"QA shared note {SUFFIX}", "description": "Team update", "visibility": "shared", "lead_id": STATE.get("lead_id")}, token=token("anish"))
    shared_id = (shared["data"] or {}).get("id") if shared["status"] == 201 else None
    r = api("GET", f"/activities/{shared_id}", token=token("ritesh"))
    check("Activities", "Manager can read a shared team note", r["status"] == 200, f"HTTP {r['status']}", ms=r["ms"])

    # Report isolation
    r = api("GET", f"/reports/{STATE.get('manager_report_id')}", token=token("karan"))
    check("Security", "Karan cannot read Ritesh's team report", r["status"] == 404, f"HTTP {r['status']}", category="Security")

    # Logout revokes token
    s = login(*ACCOUNTS["ojas"])
    ojas_token = s["data"]["access_token"] if s["status"] == 200 else None
    r = api("POST", "/auth/logout", token=ojas_token)
    r2 = api("GET", "/auth/me", token=ojas_token)
    check("Security", "Logout revokes the access token", r["status"] == 204 and r2["status"] == 401, f"logout HTTP {r['status']}, reuse HTTP {r2['status']}", category="Security")

    # Password change revokes sessions and restores
    sneha_token = login(*ACCOUNTS["sneha"])["data"]["access_token"]
    new_password = "SnehaQA!2026"
    try:
        r = api("POST", "/auth/change-password", {"current_password": "sneha@123", "new_password": new_password}, token=sneha_token)
        old_token_status = api("GET", "/auth/me", token=sneha_token)["status"]
        old_login = login(*ACCOUNTS["sneha"])["status"]
        new_login = login(ACCOUNTS["sneha"][0], new_password)
        new_token = new_login["data"]["access_token"] if new_login["status"] == 200 else None
        restore = api("POST", "/auth/change-password", {"current_password": new_password, "new_password": "sneha@123"}, token=new_token) if new_token else {"status": 0}
        final_login = login(*ACCOUNTS["sneha"])["status"]
        check("Security", "Password change revokes sessions and enforces the new password", r["status"] == 204 and old_token_status == 401 and old_login == 401 and new_login["status"] == 200 and restore["status"] == 204 and final_login == 200, f"change={r['status']}, old_token={old_token_status}, old_pw={old_login}, new_pw={new_login['status']}, restored={final_login}", category="Security")
    finally:
        # Best-effort restore if the flow failed midway
        cur = login(ACCOUNTS["sneha"][0], new_password)
        if cur["status"] == 200:
            api("POST", "/auth/change-password", {"current_password": new_password, "new_password": "sneha@123"}, token=cur["data"]["access_token"])

    # Lockout + unlock
    for _ in range(5):
        login(ACCOUNTS["shivraj"][0], "WrongPass!2026")
    locked = login(*ACCOUNTS["shivraj"])
    r = api("GET", "/admin/users?search=shivraj.patil", token=token("nexus"))
    shivraj_id = (r["data"] or [{}])[0].get("id") if r["status"] == 200 and r["data"] else None
    unlock = api("POST", f"/admin/users/{shivraj_id}/unlock", token=token("nexus")) if shivraj_id else {"status": 0}
    restored = login(*ACCOUNTS["shivraj"])
    check("Security", "Repeated failed logins lock the account and Superadmin can unlock it", locked["status"] == 423 and unlock["status"] == 200 and restored["status"] == 200, f"locked={locked['status']}, unlock={unlock['status']}, restored={restored['status']}", category="Security")

    # Audit evidence
    r = api("GET", "/admin/audit-logs?action=auth.login&success=true&limit=200", token=token("nexus"))
    actions = {i.get("action") for i in (r["data"] or [])} if r["status"] == 200 else set()
    check("Security", "Successful logins are written to the audit log", r["status"] == 200 and "auth.login" in actions, f"HTTP {r['status']}, {len(r['data'] or [])} login entries", category="Security")

    r = api("GET", "/admin/audit-logs?action=http.post&limit=200", token=token("nexus"))
    check("Security", "Mutating API calls are audited with request metadata", r["status"] == 200 and len(r["data"] or []) > 0, f"HTTP {r['status']}, {len(r['data'] or [])} request entries", category="Security")

    r = api("GET", "/admin/audit-logs?action=lead.status_reversed&limit=10", token=token("nexus"))
    check("Security", "Status reversals are audited separately", r["status"] == 200, f"HTTP {r['status']}", category="Security")


# --------------------------------------------------------------------------- #
# Business accuracy
# --------------------------------------------------------------------------- #
def test_business_accuracy():
    # Dashboard reflects the won deal
    r = api("GET", "/dashboard/summary", token=token("anish"))
    data = r["data"] or {}
    check("Business Scenarios", "Agent dashboard counts the won opportunity and revenue", r["status"] == 200 and data.get("won_deals", 0) >= 1 and float(data.get("won_revenue") or 0) >= 480000, f"won_deals={data.get('won_deals')}, won_revenue={data.get('won_revenue')}", category="Business", ms=r["ms"])

    # Performance reflects activity and pipeline
    r = api("GET", "/dashboard/my-performance", token=token("anish"))
    data = r["data"] or {}
    cards = {c.get("key"): c.get("value") for c in data.get("metrics", [])}
    check("Business Scenarios", "Personal performance reflects pipeline and activity", r["status"] == 200 and cards.get("won_mtd", 0) >= 480000 and cards.get("activities", 0) >= 3, f"won_mtd={cards.get('won_mtd')}, activities={cards.get('activities')}", category="Business")

    # Today view surfaces overdue follow-up
    r = api("GET", "/ai/today", token=token("anish"))
    data = r["data"] or {}
    titles = " ".join(i.get("title", "") for i in data.get("items", []))
    check("Business Scenarios", "Today view surfaces the overdue follow-up", r["status"] == 200 and ("Overdue" in titles or data.get("counts", {}).get("overdue", 0) >= 1), f"overdue={data.get('counts', {}).get('overdue')}", category="Business")

    # Manager cockpit reflects team activity
    r = api("GET", "/cockpit", token=token("ritesh"))
    data = r["data"] or {}
    pipeline = next((m.get("value") for m in data.get("metrics", []) if m.get("key") == "pipeline"), None)
    check("Business Scenarios", "Cockpit pipeline includes team deals", r["status"] == 200 and float(pipeline or 0) > 0, f"pipeline={pipeline}", category="Business")

    # Report accuracy vs dashboard for the same scope (weekly)
    r = api("POST", "/reports/generate?period=weekly", token=token("ritesh"))
    payload = (r["data"] or {}).get("payload", {}) if r["status"] == 201 else {}
    metrics = payload.get("metrics", {})
    dash = api("GET", "/dashboard/summary", token=token("ritesh"))["data"] or {}
    check("Business Scenarios", "Team report won revenue matches the team dashboard", r["status"] == 201 and float(metrics.get("won_revenue", 0)) == float(dash.get("won_revenue", -1)), f"report={metrics.get('won_revenue')}, dashboard={dash.get('won_revenue')}", category="Business")

    # Notification generated on reassignment
    r = api("GET", "/notifications?unread_only=false&limit=200", token=token("saish"))
    events = {n.get("event") for n in (r["data"] or [])} if r["status"] == 200 else set()
    check("Business Scenarios", "Lead reassignment notifies the new owner", r["status"] == 200 and "lead.assigned" in events, f"events={sorted(events)}", category="Business")

    # Cross-team lead count in Karan cockpit
    r = api("GET", "/cockpit", token=token("karan"))
    data = r["data"] or {}
    names = {row.get("name") for row in data.get("team_load", [])}
    check("Business Scenarios", "Karan cockpit excludes Ritesh's agents", "Anish Sontakke" not in names and "Omkar Jadhav" in names, f"team={sorted(names)}", category="Business")


# --------------------------------------------------------------------------- #
# Performance
# --------------------------------------------------------------------------- #
def test_performance():
    probes = [
        ("Authentication", "Login response time", "POST", "/auth/login", {"email": ACCOUNTS["anish"][0], "password": ACCOUNTS["anish"][1]}, token("anish")),
        ("Dashboard", "Dashboard summary response time", "GET", "/dashboard/summary", None, token("ritesh")),
        ("Team Cockpit", "Cockpit response time", "GET", "/cockpit", None, token("ritesh")),
        ("Leads", "Lead list response time", "GET", "/leads?limit=100", None, token("ritesh")),
        ("Pipelines", "Pipeline list response time", "GET", "/opportunities?limit=100", None, token("ritesh")),
        ("Reports", "Report generation response time", "POST", "/reports/generate?period=weekly", None, token("ritesh")),
        ("AI Assistants", "Deal risk list response time", "GET", "/ai/deal-risks", None, token("ritesh")),
        ("Internal Chat", "Conversation list response time", "GET", "/chat/conversations", None, token("anish")),
        ("Superadmin Monitoring", "Admin user list response time", "GET", "/admin/users", None, token("nexus")),
    ]
    for module, feature, method, path, body, tok in probes:
        r = api(method, path, body, token=tok)
        ok = r["status"] in (200, 201) and r["ms"] < 2000
        check(module, feature, ok, f"{r['ms']} ms (HTTP {r['status']})", category="Performance", ms=r["ms"])

    # search performance and correctness
    r = api("GET", f"/dashboard/search?q=Lead{SUFFIX}", token=token("ritesh"))
    check("Dashboard", "Global search responds and finds matching records", r["status"] == 200 and len((r["data"] or {}).get("hits", [])) >= 1 and r["ms"] < 2000, f"HTTP {r['status']}, {len((r['data'] or {}).get('hits', []))} hits, {r['ms']} ms", category="Performance", ms=r["ms"])


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def write_reports():
    summary = {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "api_base": BASE,
        "total": len(RESULTS),
        "by_status": {},
        "by_category": {},
        "by_module": {},
    }
    for item in RESULTS:
        summary["by_status"][item["status"]] = summary["by_status"].get(item["status"], 0) + 1
        summary["by_category"].setdefault(item["category"], {}).setdefault(item["status"], 0)
        summary["by_category"][item["category"]][item["status"]] += 1
        summary["by_module"].setdefault(item["module"], {}).setdefault(item["status"], 0)
        summary["by_module"][item["module"]][item["status"]] += 1
    os.makedirs(DOCS, exist_ok=True)
    with open(os.path.join(DOCS, "qa_results.json"), "w", encoding="utf-8") as fh:
        json.dump(RESULTS, fh, indent=2)
    with open(os.path.join(DOCS, "qa_results_summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)
    print("\n=== SUMMARY ===")
    print(json.dumps(summary, indent=2))


def main():
    bootstrap_sessions()
    if not all(STATE[k].get("token") for k in ACCOUNTS):
        print("FATAL: not all accounts could authenticate")
        write_reports()
        sys.exit(1)
    test_dashboard()
    test_cockpit()
    test_today()
    test_chat()
    test_leads()
    test_contacts_companies()
    test_pipeline()
    test_activities()
    test_reports()
    test_ai()
    test_notifications()
    test_profile()
    test_admin()
    test_security()
    test_business_accuracy()
    test_performance()
    write_reports()
    failures = [r for r in RESULTS if r["status"] == "FAIL"]
    print(f"\n{len(RESULTS) - len(failures)}/{len(RESULTS)} checks passed")
    if failures:
        print("FAILURES:")
        for item in failures:
            print(f" - {item['module']} :: {item['feature']} - {item['detail']}")
        sys.exit(1)


if __name__ == "__main__":
    main()
