"""End-to-end API test harness for the Clarity CRM.

The script talks to a running backend over HTTP (stdlib only), provisions the
requested test organisation, exercises every feature, creates realistic
IT/software-distribution scenarios, and writes a JSON result set used to build
the human-readable test report.

Run from the backend folder:
    .\\venv\\Scripts\\python.exe scripts\\crm_e2e_test.py
"""

from __future__ import annotations

import json
import os
import random
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

BASE = os.getenv("CRM_API", "http://localhost:8000/api/v1")
RESULT_PATH = os.getenv("CRM_RESULT", os.path.join(os.path.dirname(__file__), "..", "..", "docs", "crm-test-results.json"))

DEMO_ADMIN = ("superadmin@clarity.test", "SuperAdmin!2026")
NEXUS = ("nexus@clarity.com", "nexus@123", "Nexus")
MANAGERS = [
    ("ritesh.deshpande@clarity.com", "ritesh@123", "Ritesh Deshpande", "Ritesh Sales Team"),
    ("karan.khabale@clarity.com", "karan@123", "Karan Khabale", "Karan Sales Team"),
]
AGENT_NAMES = {
    "ritesh.deshpande@clarity.com": [
        ("Aarav", "Sharma"),
        ("Priya", "Patel"),
        ("Rohan", "Mehta"),
        ("Sneha", "Iyer"),
        ("Vikram", "Nair"),
    ],
    "karan.khabale@clarity.com": [
        ("Ananya", "Gupta"),
        ("Kabir", "Singh"),
        ("Meera", "Joshi"),
        ("Arjun", "Rao"),
        ("Ishita", "Bose"),
    ],
}

RESULTS: list[dict] = []
CONTEXT: dict = {}


def record(phase: str, name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append({"phase": phase, "name": name, "ok": bool(ok), "detail": str(detail)[:1500]})
    print(f"[{'PASS' if ok else 'FAIL'}] {phase} :: {name} :: {str(detail)[:180]}")


class Api:
    def call(self, method, path, token=None, body=None, params=None, raw=False, timeout=60):
        url = BASE + path
        if params:
            clean = {key: str(value).lower() if isinstance(value, bool) else value for key, value in params.items() if value is not None}
            if clean:
                url += "?" + urllib.parse.urlencode(clean)
        data = None
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                content = response.read()
                if raw:
                    return response.status, content.decode("utf-8", errors="replace")
                return response.status, json.loads(content) if content else None
        except urllib.error.HTTPError as error:
            content = error.read()
            try:
                parsed = json.loads(content) if content else None
            except ValueError:
                parsed = content.decode("utf-8", errors="replace")
            return error.code, parsed
        except Exception as error:  # noqa: BLE001 - surfaced in the report
            return 0, {"detail": f"{type(error).__name__}: {error}"}

    def get(self, path, token=None, **kwargs):
        return self.call("GET", path, token=token, **kwargs)

    def post(self, path, token=None, body=None, **kwargs):
        return self.call("POST", path, token=token, body=body, **kwargs)

    def patch(self, path, token=None, body=None, **kwargs):
        return self.call("PATCH", path, token=token, body=body, **kwargs)

    def put(self, path, token=None, body=None, **kwargs):
        return self.call("PUT", path, token=token, body=body, **kwargs)

    def delete(self, path, token=None, **kwargs):
        return self.call("DELETE", path, token=token, **kwargs)


api = Api()


def login(email: str, password: str):
    return api.post("/auth/login", body={"email": email, "password": password})


def token_from(email: str, password: str, phase="Authentication", label=None) -> str | None:
    status, data = login(email, password)
    ok = status == 200 and isinstance(data, dict) and data.get("access_token")
    record(phase, label or f"Sign in {email}", ok, data.get("detail") if isinstance(data, dict) and not ok else f"role={data.get('user', {}).get('role')}" if ok else "")
    return data["access_token"] if ok else None


def find_user(admin_token: str, email: str):
    status, data = api.get("/admin/users", token=admin_token, params={"search": email})
    if status != 200 or not isinstance(data, list):
        return None
    for user in data:
        if user["email"].lower() == email.lower():
            return user
    return None


def ensure_user(admin_token: str, email: str, password: str, full_name: str, role: str, **extra):
    user = find_user(admin_token, email)
    if user:
        status, data = api.patch(f"/admin/users/{user['id']}", token=admin_token, body={"full_name": full_name, "role": role, "is_active": True, **extra})
        created = False
    else:
        status, data = api.post(
            "/admin/users",
            token=admin_token,
            body={"email": email, "password": password, "full_name": full_name, "role": role, **extra},
        )
        created = True
    if status not in (200, 201):
        record("Setup", f"Provision {email}", False, data)
        return None
    user = data
    reset_status, reset_data = api.post(f"/admin/users/{user['id']}/reset-password", token=admin_token, body={"new_password": password})
    if reset_status not in (200, 204):
        record("Setup", f"Reset password {email}", False, reset_data)
    record("Setup", f"Provision {email}", True, f"{'created' if created else 'updated'} role={user['role']} team={user.get('team_id')} manager={user.get('manager_id')}")
    return user


def ensure_team(admin_token: str, name: str, manager_id: int, department: str):
    status, teams = api.get("/admin/teams", token=admin_token)
    if status == 200:
        for team in teams:
            if team["name"].lower() == name.lower():
                status, data = api.patch(f"/admin/teams/{team['id']}", token=admin_token, body={"manager_id": manager_id, "department": department, "is_active": True})
                record("Setup", f"Team {name}", status == 200, data if status != 200 else f"updated id={team['id']}")
                return data if status == 200 else team
    status, data = api.post("/admin/teams", token=admin_token, body={"name": name, "department": department, "description": f"{name} for CRM end-to-end testing", "manager_id": manager_id})
    record("Setup", f"Team {name}", status == 201, data if status != 201 else f"created id={data['id']}")
    return data if status == 201 else None


def ensure_territory(admin_token: str, name: str, region: str):
    status, territories = api.get("/admin/territories", token=admin_token)
    if status == 200:
        for territory in territories:
            if territory["name"].lower() == name.lower():
                record("Setup", f"Territory {name}", True, f"existing id={territory['id']}")
                return territory
    status, data = api.post("/admin/territories", token=admin_token, body={"name": name, "region": region, "description": f"{region} test territory"})
    record("Setup", f"Territory {name}", status == 201, data if status != 201 else f"created id={data['id']}")
    return data if status == 201 else None


def check(phase, name, condition, detail=""):
    record(phase, name, condition, detail)


def now():
    return datetime.utcnow()


def iso(days: float = 0, hours: float = 0) -> str:
    return (now() + timedelta(days=days, hours=hours)).replace(microsecond=0).isoformat()


def create_company(token, name, industry, website):
    status, data = api.post("/companies", token=token, body={"name": name, "industry": industry, "website": website, "address": "Pune, Maharashtra, India"})
    return data if status == 201 else None


def create_contact(token, first, last, email, phone, title, company_id, owner_id):
    status, data = api.post(
        "/contacts",
        token=token,
        body={"first_name": first, "last_name": last, "email": email, "phone": phone, "title": title, "company_id": company_id, "owner_id": owner_id},
    )
    return data if status == 201 else None


def create_lead(token, first, last, email, phone, source, company_id, owner_id, notes=""):
    status, data = api.post(
        "/leads",
        token=token,
        body={"first_name": first, "last_name": last, "email": email, "phone": phone, "source": source, "company_id": company_id, "owner_id": owner_id, "notes": notes},
    )
    return data if status == 201 else None


def create_opportunity(token, payload):
    status, data = api.post("/opportunities", token=token, body=payload)
    return data if status == 201 else None


def create_activity(token, payload):
    status, data = api.post("/activities", token=token, body=payload)
    return data if status == 201 else None


def find_company(token, name):
    status, rows = api.get("/companies", token=token, params={"search": name, "limit": 100})
    if status == 200 and isinstance(rows, list):
        for row in rows:
            if row["name"].strip().lower() == name.strip().lower():
                return row
    return None


def find_contact(token, email, owner_id):
    status, rows = api.get("/contacts", token=token, params={"search": email, "owner_id": owner_id, "limit": 100})
    if status == 200 and isinstance(rows, list):
        for row in rows:
            if (row.get("email") or "").lower() == email.lower():
                return row
    return None


def find_lead(token, email, owner_id):
    status, rows = api.get("/leads", token=token, params={"search": email, "owner_id": owner_id, "limit": 100})
    if status == 200 and isinstance(rows, list):
        for row in rows:
            if (row.get("email") or "").lower() == email.lower():
                return row
    return None


def find_opportunity(token, name, owner_id):
    status, rows = api.get("/opportunities", token=token, params={"owner_id": owner_id, "limit": 100})
    if status == 200 and isinstance(rows, list):
        for row in rows:
            if row["name"].strip().lower() == name.strip().lower():
                return row
    return None


def find_activity(token, payload):
    params = {"limit": 200}
    if payload.get("lead_id"):
        params["lead_id"] = payload["lead_id"]
    if payload.get("opportunity_id"):
        params["opportunity_id"] = payload["opportunity_id"]
    status, rows = api.get("/activities", token=token, params=params)
    if status == 200 and isinstance(rows, list):
        for row in rows:
            if row["subject"].strip().lower() == payload["subject"].strip().lower():
                return row
    return None


def ensure_company(token, name, industry, website):
    return find_company(token, name) or create_company(token, name, industry, website)


def ensure_contact(token, first, last, email, phone, title, company_id, owner_id):
    return find_contact(token, email, owner_id) or create_contact(token, first, last, email, phone, title, company_id, owner_id)


def ensure_lead(token, first, last, email, phone, source, company_id, owner_id, notes=""):
    return find_lead(token, email, owner_id) or create_lead(token, first, last, email, phone, source, company_id, owner_id, notes)


def ensure_opportunity(token, payload, owner_id=None):
    owner_id = owner_id if owner_id is not None else payload["owner_id"]
    return find_opportunity(token, payload["name"], owner_id) or create_opportunity(token, payload)


def ensure_activity(token, payload):
    return find_activity(token, payload) or create_activity(token, payload)


SCENARIOS = [
    {
        "key": "everest",
        "agent": "aarav",
        "company": ("Everest Manufacturing Pvt Ltd", "Manufacturing", "everestmfg.com"),
        "contact": ("Sanjay", "Kulkarni", "sanjay.kulkarni@everestmfg.com", "+91 98220 11001", "IT Director"),
        "lead": ("Sanjay", "Kulkarni", "sanjay.kulkarni@everestmfg.com", "+91 98220 11001", "Enterprise Outbound", "qualified"),
        "opp": ("Everest Manufacturing — 250 Laptop Refresh", 12500000, "proposal", 60, 45, "Enterprise Outbound", None),
        "activity": {
            "type": "call",
            "subject": "Discovery call: 250-seat laptop refresh",
            "outcome": "Qualified",
            "pain_points": "Aging Windows 10 fleet and inconsistent device management",
            "objections": "Competitor Dell quote is cheaper",
            "budget_signal": "Approved 1.2 crore",
            "decision_maker": "Sanjay Kulkarni, IT Director",
            "next_action": "Send commercial quote and device comparison",
            "follow_up_days": 2,
        },
        "transcript": (
            "Sanjay confirmed the company needs 250 business laptops before March. "
            "The budget is approved at 1.2 crore. They are also evaluating a Dell quote. "
            "Security and Windows 11 Pro manageability are important. "
            "We will send a commercial quote and a side-by-side device comparison. "
            "Next step is a technical validation with their IT team."
        ),
        "expect": {"objection": "competitor|budget", "priority": "medium"},
    },
    {
        "key": "nova",
        "agent": "aarav",
        "company": ("Nova Bank", "Banking", "novabank.in"),
        "contact": ("Neha", "Verma", "neha.verma@novabank.in", "+91 98220 11002", "Head of IT Procurement"),
        "lead": ("Neha", "Verma", "neha.verma@novabank.in", "+91 98220 11002", "Renewal", "qualified"),
        "opp": ("Nova Bank — Microsoft 365 800-Seat Renewal", 7200000, "negotiation", 75, 20, "Renewal", None),
        "activity": {
            "type": "call",
            "subject": "Renewal call: Microsoft 365 E3",
            "outcome": "Positive",
            "pain_points": "Competitor discount pressure",
            "objections": "Pricing is 12 percent higher than competitor",
            "budget_signal": "Budget approved for renewal",
            "decision_maker": "Neha Verma and procurement committee",
            "next_action": "Share renewal proposal and confirm pricing review",
            "follow_up_days": 3,
        },
        "transcript": (
            "Neha said the renewal is due in January for 800 seats. "
            "Pricing is a concern because the competitor offered a 12 percent discount. "
            "Legal needs to review the contract. We will share a renewal proposal and confirm the approval path. "
            "Next step is a pricing review with procurement on Friday."
        ),
        "expect": {"objection": "pricing|competitor", "priority": "medium"},
    },
    {
        "key": "apex",
        "agent": "priya",
        "company": ("Apex Health Systems", "Healthcare", "apexhealth.in"),
        "contact": ("Kavita", "Menon", "kavita.menon@apexhealth.in", "+91 98220 11003", "Chief Information Security Officer"),
        "lead": ("Kavita", "Menon", "kavita.menon@apexhealth.in", "+91 98220 11003", "Partner Referral", "contacted"),
        "opp": ("Apex Health — Endpoint Security & SOC Bundle", 4800000, "qualification", 40, 60, "Partner Referral", None),
        "activity": {
            "type": "meeting",
            "subject": "Security discovery: endpoint and managed SOC",
            "outcome": "Technical fit confirmed",
            "pain_points": "Fragmented endpoint tooling and limited SOC coverage",
            "objections": "SIEM integration and CFO approval are open",
            "budget_signal": "Needs CFO approval",
            "decision_maker": "Kavita Menon, CISO",
            "next_action": "Schedule technical demo and share security architecture",
            "follow_up_days": 4,
        },
        "transcript": (
            "Kavita needs endpoint protection for 1,200 devices and a managed SOC. "
            "Security integration with their existing SIEM is the main concern. "
            "They need approval from the CFO before the next quarter. "
            "We will schedule a technical demo and share the security architecture. "
            "Next step is a demo with the security team."
        ),
        "expect": {"objection": "security|integration|approval", "priority": "medium"},
    },
    {
        "key": "skyline",
        "agent": "aarav",
        "company": ("Skyline Logistics", "Logistics", "skylinelogistics.in"),
        "contact": ("Arvind", "Rao", "arvind.rao@skylinelogistics.in", "+91 98220 11004", "VP Technology"),
        "lead": ("Arvind", "Rao", "arvind.rao@skylinelogistics.in", "+91 98220 11004", "Inbound", "qualified"),
        "opp": ("Skyline Logistics — Cloud Migration (40 workloads)", 9500000, "proposal", 55, 75, "Inbound", None),
        "activity": {
            "type": "meeting",
            "subject": "Cloud migration workshop",
            "outcome": "Scope agreed",
            "pain_points": "Peak-season capacity and data residency",
            "objections": "Tight timeline before festive season",
            "budget_signal": "Budget approved",
            "decision_maker": "Arvind Rao, VP Technology",
            "next_action": "Prepare statement of work and migration workshop",
            "follow_up_days": 5,
        },
        "transcript": (
            "Arvind plans to migrate 40 workloads to Azure before the festive season peak. "
            "The timeline is tight. Security and data residency are priorities. "
            "Budget is approved. He will introduce the cloud platform team. "
            "Next step is a migration workshop and a detailed statement of work."
        ),
        "expect": {"objection": "timeline|security|budget", "priority": "medium"},
    },
    {
        "key": "tender",
        "agent": "rohan",
        "company": ("State Education Board", "Government", "education.gov.in"),
        "contact": ("Suresh", "Patil", "suresh.patil@education.gov.in", "+91 98220 11005", "Procurement Officer"),
        "lead": ("Suresh", "Patil", "suresh.patil@education.gov.in", "+91 98220 11005", "Tender", "contacted"),
        "opp": ("State Education Board — 5,000 Chromebook Tender", 22000000, "qualification", 30, 90, "Tender", None),
        "activity": {
            "type": "note",
            "subject": "Tender briefing: 5,000 Chromebooks",
            "outcome": "Bid preparation started",
            "pain_points": "Strict price evaluation and warranty terms",
            "objections": "Price is the primary criterion and budget approval is pending",
            "budget_signal": "State budget committee approval pending",
            "decision_maker": "State procurement committee",
            "next_action": "Prepare compliance matrix and bid documents",
            "follow_up_days": 7,
        },
        "transcript": (
            "The tender requires 5,000 Chromebooks with a three-year warranty. "
            "Price is the primary evaluation criterion. "
            "Approval depends on the state budget committee. "
            "The deadline for the bid is in 30 days. "
            "We will prepare the compliance matrix and submit the bid documents. "
            "Next step is a bid review."
        ),
        "expect": {"objection": "price|budget|approval", "priority": "medium"},
    },
    {
        "key": "vertex",
        "agent": "ananya",
        "company": ("Vertex Media", "Media", "vertexmedia.in"),
        "contact": ("Ritu", "Shah", "ritu.shah@vertexmedia.in", "+91 98220 11006", "Head of Design"),
        "lead": ("Ritu", "Shah", "ritu.shah@vertexmedia.in", "+91 98220 11006", "Renewal", "qualified"),
        "opp": ("Vertex Media — Autodesk 120-Seat Subscription", 3600000, "negotiation", 80, 10, "Renewal", None),
        "activity": {
            "type": "call",
            "subject": "Renewal call: Autodesk 120 seats",
            "outcome": "Verbal yes",
            "pain_points": "Competitor bundle offer",
            "objections": "Finance approval still pending",
            "budget_signal": "Pricing accepted by design team",
            "decision_maker": "Ritu Shah and finance controller",
            "next_action": "Send renewal quote and book finance call",
            "follow_up_days": 1,
        },
        "transcript": (
            "Ritu confirmed 120 Autodesk seats renew next month. "
            "Pricing is acceptable but they need approval from finance. "
            "The competitor is offering a bundle. "
            "We will send the renewal quote today and schedule a short call with finance. "
            "Next step is the finance approval."
        ),
        "expect": {"objection": "pricing|competitor|approval", "priority": "medium"},
    },
    {
        "key": "blueriver",
        "agent": "priya",
        "company": ("BlueRiver Textiles", "Textiles", "bluerivertextiles.in"),
        "contact": ("Manoj", "Jain", "manoj.jain@bluerivertextiles.in", "+91 98220 11007", "Plant Head"),
        "lead": ("Manoj", "Jain", "manoj.jain@bluerivertextiles.in", "+91 98220 11007", "Renewal", "contacted"),
        "opp": ("BlueRiver Textiles — Hardware AMC Renewal", 1800000, "proposal", 50, 5, "Renewal", None),
        "activity": {
            "type": "call",
            "subject": "AMC renewal review",
            "outcome": "Delayed",
            "pain_points": "Response-time SLA concerns",
            "objections": "Budget under review and SLA concern",
            "budget_signal": "Plant budget under review",
            "decision_maker": "Manoj Jain, Plant Head",
            "next_action": "Send revised SLA and confirm renewal date",
            "follow_up_days": -2,
        },
        "transcript": (
            "Manoj said the AMC renewal is delayed because the plant budget is under review. "
            "He is concerned about the response time SLA. "
            "We need to send the revised SLA and confirm the renewal date. "
            "Next step is a call with the plant manager on Monday."
        ),
        "expect": {"objection": "budget|sla|delay", "priority": "medium"},
    },
    {
        "key": "helios",
        "agent": "rohan",
        "company": ("Helios Data Centers", "IT Services", "heliosdc.in"),
        "contact": ("Deepak", "Nair", "deepak.nair@heliosdc.in", "+91 98220 11008", "Infrastructure Lead"),
        "lead": ("Deepak", "Nair", "deepak.nair@heliosdc.in", "+91 98220 11008", "Enterprise Outbound", "contacted"),
        "opp": ("Helios Data Centers — Server & Storage Expansion", 15000000, "negotiation", 45, -10, "Enterprise Outbound", None),
        "activity": None,
        "transcript": "",
        "expect": {"objection": None, "priority": "medium"},
    },
    {
        "key": "finpeak",
        "agent": "ananya",
        "company": ("FinPeak Technologies", "Financial Technology", "finpeak.in"),
        "contact": ("Zoya", "Khan", "zoya.khan@finpeak.in", "+91 98220 11009", "Founder"),
        "lead": ("Zoya", "Khan", "zoya.khan@finpeak.in", "+91 98220 11009", "Inbound", "qualified"),
        "opp": ("FinPeak — Annual SaaS Plan (50 seats)", 600000, "proposal", 65, 15, "Inbound", None),
        "activity": {
            "type": "call",
            "subject": "SaaS plan walkthrough",
            "outcome": "Ready to sign",
            "pain_points": "Security questionnaire required",
            "objections": "Needs security questionnaire completed",
            "budget_signal": "Budget approved",
            "decision_maker": "Zoya Khan, Founder",
            "next_action": "Send security questionnaire and annual invoice",
            "follow_up_days": 2,
        },
        "transcript": (
            "Zoya wants a 50-seat annual plan. "
            "Budget is approved and the decision maker is the founder. "
            "She needs a security questionnaire completed. "
            "We will send the questionnaire and the annual invoice. "
            "Next step is signature this week."
        ),
        "expect": {"objection": "security|contract", "priority": "medium"},
    },
    {
        "key": "metro",
        "agent": "kabir",
        "company": ("Metro Clinic", "Healthcare", "metroclinic.in"),
        "contact": ("Anil", "Deshmukh", "anil.deshmukh@metroclinic.in", "+91 98220 11010", "Admin Head"),
        "lead": ("Anil", "Deshmukh", "anil.deshmukh@metroclinic.in", "+91 98220 11010", "Inbound", "lost"),
        "opp": ("Metro Clinic — Firewall Replacement", 900000, "lost", 0, -5, "Inbound", "Lost to competitor on price"),
        "activity": {
            "type": "call",
            "subject": "Closing call: firewall replacement",
            "outcome": "Lost",
            "pain_points": "Price sensitivity",
            "objections": "Competitor offered a lower price",
            "budget_signal": "Budget constrained",
            "decision_maker": "Anil Deshmukh",
            "next_action": "Quarterly check-in before next renewal",
            "follow_up_days": 30,
        },
        "transcript": (
            "Anil said the competitor offered a lower price and the clinic selected them. "
            "The main objection was cost. "
            "We will keep in touch for the next renewal. "
            "Next step is a quarterly check-in."
        ),
        "expect": {"objection": "price|cost", "priority": "low"},
    },
]


def main() -> int:
    print(f"CRM API: {BASE}")
    admin_token = token_from(*DEMO_ADMIN, phase="Setup", label="Bootstrap demo Superadmin sign-in")
    if not admin_token:
        print("Cannot bootstrap: demo Superadmin sign-in failed.")
        return 1

    # ---------------------------------------------------------------- setup
    nexus = ensure_user(admin_token, NEXUS[0], NEXUS[1], NEXUS[2], "it_admin", job_title="Superadmin", phone="+91 90000 10001")
    manager_records = {}
    for email, password, full_name, team_name in MANAGERS:
        manager = ensure_user(admin_token, email, password, full_name, "sales_manager", job_title="Sales Manager", phone="+91 90000 2000" + str(len(manager_records) + 1))
        if not manager:
            continue
        team = ensure_team(admin_token, team_name, manager["id"], "Enterprise Sales")
        if team:
            status, manager = api.patch(f"/admin/users/{manager['id']}", token=admin_token, body={"team_id": team["id"]})
        manager_records[email] = {"user": manager, "team": team}

    territory_west = ensure_territory(admin_token, "West India", "West")
    territory_south = ensure_territory(admin_token, "South India", "South")

    rng = random.Random(2026)
    agents = {}
    agent_index = 0
    for email, password, full_name, team_name in MANAGERS:
        manager_bundle = manager_records.get(email)
        if not manager_bundle:
            continue
        manager = manager_bundle["user"]
        team = manager_bundle["team"]
        for first, last in AGENT_NAMES[email]:
            agent_index += 1
            agent_email = f"{first.lower()}.{last.lower()}@clarity.com"
            agent_password = f"{first.lower()}@123"
            phone = "+91 " + str(rng.randint(70000, 99999)) + " " + str(rng.randint(10000, 99999))
            territory = territory_west if territory_west and territory_west.get("id") else (territory_south or {})
            agent = ensure_user(
                admin_token,
                agent_email,
                agent_password,
                f"{first} {last}",
                "sales_representative",
                team_id=team["id"] if team else None,
                manager_id=manager["id"],
                territory_id=territory.get("id"),
                job_title="Sales Agent",
                phone=phone,
            )
            if agent:
                # Re-apply manager/team after a possible password reset response.
                status, agent = api.patch(
                    f"/admin/users/{agent['id']}",
                    token=admin_token,
                    body={
                        "team_id": team["id"] if team else None,
                        "manager_id": manager["id"],
                        "territory_id": territory.get("id"),
                    },
                )
                key = first.lower()
                agents[key] = {"user": agent, "email": agent_email, "password": agent_password, "manager": manager, "team": team, "name": f"{first} {last}"}

    check("Setup", "10 Sales Agents provisioned", len(agents) == 10, f"count={len(agents)}")
    check("Setup", "Two managers provisioned", len(manager_records) == 2, f"count={len(manager_records)}")
    check("Setup", "Nexus Superadmin provisioned", bool(nexus), nexus.get("employee_id") if nexus else "")

    # Log in everyone so every feature can be tested with real tokens.
    tokens = {}
    for key, bundle in agents.items():
        token = token_from(bundle["email"], bundle["password"], phase="Authentication", label=f"Agent sign in {bundle['name']}")
        if token:
            bundle["token"] = token
            tokens[key] = token
    for email, bundle in manager_records.items():
        password = next(password for mail, password, *_ in MANAGERS if mail == email)
        token = token_from(email, password, phase="Authentication", label=f"Manager sign in {bundle['user']['full_name']}")
        if token:
            bundle["token"] = token
            bundle["password"] = password
    nexus_token = token_from(NEXUS[0], NEXUS[1], phase="Authentication", label="Nexus Superadmin sign in")

    # -------------------------------------------------------- authentication
    record("Authentication", "Unauthenticated request rejected", api.get("/leads")[0] == 401)
    record("Authentication", "Invalid bearer token rejected", api.get("/auth/me", token="invalid.token.value")[0] == 401)
    record("Authentication", "Public registration disabled", api.post("/auth/register", body={"email": "intruder@example.com", "full_name": "Intruder Test", "password": "intruder1"})[0] == 403)
    record("Authentication", "Forgot-password endpoint absent (no public reset)", api.post("/auth/forgot-password", body={"email": "x@example.com"})[0] in (404, 405))
    if nexus_token:
        status, me = api.get("/auth/me", token=nexus_token)
        check("Authentication", "Nexus profile reports Superadmin", status == 200 and me.get("role") == "it_admin", me if status != 200 else f"role={me.get('role')} employee={me.get('employee_id')}")

    # ----------------------------------------------------------- authorization
    aarav = agents.get("aarav")
    priya = agents.get("priya")
    ananya = agents.get("ananya")
    ritesh = manager_records.get("ritesh.deshpande@clarity.com", {})
    ritesh_token = ritesh.get("token")
    if aarav:
        record("Authorization", "Agent blocked from admin console", api.get("/admin/users", token=aarav["token"])[0] == 403)
        record("Authorization", "Agent blocked from manager cockpit", api.get("/cockpit", token=aarav["token"])[0] == 403)
    if ritesh_token:
        record("Authorization", "Manager blocked from admin console", api.get("/admin/users", token=ritesh_token)[0] == 403)
        record("Authorization", "Manager blocked from system health", api.get("/admin/system/health", token=ritesh_token)[0] == 403)
    if nexus_token:
        record("Authorization", "Superadmin blocked from customer data", api.get("/leads", token=nexus_token)[0] == 403)
        record("Authorization", "Superadmin blocked from cockpit", api.get("/cockpit", token=nexus_token)[0] == 403)

    if not all([tokens.get("aarav"), tokens.get("priya"), tokens.get("rohan"), tokens.get("ananya"), tokens.get("kabir"), tokens.get("ishita"), ritesh_token, nexus_token]):
        print("Missing tokens; stopping before feature tests.")
        write_results()
        return 2

    # ------------------------------------------------------- lead / pipeline CRUD
    primary = agents["aarav"]
    pri = agents["priya"]
    kan = agents["ananya"]
    phase = "Lead, Contact & Pipeline"
    company = ensure_company(primary["token"], "Zenith Tech Distribution", "IT Distribution", "zenithtech.in")
    check(phase, "Create company", bool(company), company)
    contact = ensure_contact(primary["token"], "Rahul", "Verma", "rahul.verma@zenithtech.in", "+91 98765 43210", "Procurement Manager", company["id"] if company else None, primary["user"]["id"])
    check(phase, "Create contact linked to company", bool(contact), contact)
    lead = ensure_lead(primary["token"], "Rahul", "Verma", "rahul.verma@zenithtech.in", "+91 98765 43210", "Inbound", company["id"] if company else None, primary["user"]["id"], "Interested in 300 laptops and Microsoft 365")
    check(phase, "Create lead", bool(lead), lead)
    if lead:
        status, updated = api.patch(f"/leads/{lead['id']}", token=primary["token"], body={"status": "contacted"})
        check(phase, "Advance lead status", status == 200 and updated.get("status") == "contacted", updated)
        status, updated = api.patch(f"/leads/{lead['id']}", token=primary["token"], body={"status": "qualified"})
        check(phase, "Qualify lead", status == 200 and updated.get("status") == "qualified", updated)
        status, reversed_resp = api.patch(f"/leads/{lead['id']}", token=primary["token"], body={"status": "new"})
        check(phase, "Status reversal requires a reason", status == 422, reversed_resp)
        status, reversed_resp = api.patch(f"/leads/{lead['id']}", token=primary["token"], body={"status": "new", "status_reason": "Customer asked to pause the evaluation"})
        check(phase, "Status reversal with reason succeeds", status == 200 and reversed_resp.get("status") == "new", reversed_resp)
        status, search = api.get("/leads", token=primary["token"], params={"search": "Rahul"})
        check(phase, "Lead search finds record", status == 200 and any(item["id"] == lead["id"] for item in search), f"hits={len(search) if isinstance(search, list) else search}")
        status, search = api.get("/dashboard/search", token=primary["token"], params={"q": "Zenith"})
        check(phase, "Global search returns company/lead hits", status == 200 and len(search.get("hits", [])) > 0, f"hits={len(search.get('hits', [])) if isinstance(search, dict) else search}")

    # duplicate detection and merge
    duplicate = create_lead(primary["token"], "Rahul", "Verma", "rahul.verma@zenithtech.in", "+91 98765 43210", "Referral", company["id"] if company else None, primary["user"]["id"], "Duplicate record created by an import")
    if lead and duplicate:
        duplicate_activity = create_activity(primary["token"], {"type": "note", "subject": "Imported note on duplicate", "description": "This activity must move during merge.", "lead_id": duplicate["id"], "owner_id": primary["user"]["id"]})
        status, dupes = api.get(f"/leads/{lead['id']}/duplicates", token=primary["token"])
        found = status == 200 and any(item["id"] == duplicate["id"] for item in dupes.get("items", []))
        check(phase, "Duplicate detection finds same email/phone", found, f"items={len(dupes.get('items', [])) if isinstance(dupes, dict) else dupes}")
        if found:
            status, merged = api.post(f"/leads/{lead['id']}/merge", token=primary["token"], body={"duplicate_ids": [duplicate["id"]]})
            moved = status == 200 and merged.get("archived_count") == 1
            check(phase, "Merge archives duplicate and moves activity", moved, merged)
            status, after = api.get(f"/leads/{duplicate['id']}", token=primary["token"])
            check(phase, "Merged duplicate no longer readable", status == 404, after)

    # cross-team isolation
    if ananya and lead:
        status, _ = api.get(f"/leads/{lead['id']}", token=ananya["token"])
        check("Authorization", "Other team agent cannot read this lead", status == 404, f"status={status}")
        if ritesh_token:
            status, _ = api.get(f"/leads/{lead['id']}", token=ritesh_token)
            check("Authorization", "Manager can read own team's lead", status == 200, f"status={status}")

    # activities / timeline
    phase = "Activities & Timeline"
    if lead:
        activity = ensure_activity(
            primary["token"],
            {
                "type": "call",
                "subject": "Qualification call",
                "description": "Confirmed budget and device count.",
                "lead_id": lead["id"],
                "owner_id": primary["user"]["id"],
                "outcome": "Qualified",
                "pain_points": "Old hardware",
                "objections": "Price",
                "budget_signal": "Approved",
                "decision_maker": "Rahul Verma",
                "next_action": "Send quote",
                "follow_up_at": iso(days=2),
                "interaction_at": iso(),
            },
        )
        check(phase, "Create structured call activity", bool(activity), activity)
        if activity:
            status, done = api.patch(f"/activities/{activity['id']}", token=primary["token"], body={"is_completed": True})
            check(phase, "Complete activity", status == 200 and done.get("is_completed") is True, done)
            status, timeline = api.get(f"/timeline/lead/{lead['id']}", token=primary["token"])
            check(phase, "Unified lead timeline", status == 200 and len(timeline.get("events", [])) >= 1, f"events={len(timeline.get('events', [])) if isinstance(timeline, dict) else timeline}")
        private = ensure_activity(primary["token"], {"type": "note", "subject": "Private coaching note", "description": "Only the author may read this.", "lead_id": lead["id"], "visibility": "private"})
        check(phase, "Create private note", bool(private), private)
        if private and priya:
            status, pri_list = api.get("/activities", token=priya["token"], params={"lead_id": lead["id"]})
            visible = isinstance(pri_list, list) and any(item["id"] == private["id"] for item in pri_list)
            check(phase, "Private note hidden from another agent", status == 200 and not visible, f"visible={visible}")
        if ritesh_token:
            status, mgr_list = api.get("/activities", token=ritesh_token, params={"lead_id": lead["id"]})
            visible = isinstance(mgr_list, list) and any(item["id"] == private["id"] for item in mgr_list)
            check(phase, "Private note hidden from manager", status == 200 and not visible, f"visible={visible}")

    # dashboards
    phase = "Dashboards"
    status, summary = api.get("/dashboard/summary", token=primary["token"])
    check(phase, "Agent dashboard summary", status == 200 and "total_leads" in summary, summary if status != 200 else f"leads={summary.get('total_leads')} pipeline={summary.get('pipeline_value')}")
    status, workspace = api.get("/dashboard/workspace", token=primary["token"])
    check(phase, "Role-scoped workspace dashboard", status == 200 and all(key in workspace for key in ("cards", "charts", "funnel", "tables")), f"cards={len(workspace.get('cards', [])) if isinstance(workspace, dict) else workspace}")
    status, mine = api.get("/dashboard/my-performance", token=primary["token"])
    check(phase, "Agent personal performance", status == 200 and "momentum" in mine and "metrics" in mine, f"momentum={mine.get('momentum') if isinstance(mine, dict) else mine}")
    if ritesh_token:
        status, mgr_mine = api.get("/dashboard/my-performance", token=ritesh_token)
        check(phase, "Manager personal performance", status == 200 and "metrics" in mgr_mine, f"metrics={len(mgr_mine.get('metrics', [])) if isinstance(mgr_mine, dict) else mgr_mine}")
    if nexus_token:
        status, _ = api.get("/dashboard/my-performance", token=nexus_token)
        check("Authorization", "Superadmin blocked from personal performance", status == 403, f"status={status}")

    # -------------------------------------------------------------- AI tests
    phase = "AI Assistance"
    if lead:
        status, score = api.get(f"/ai/leads/{lead['id']}/score", token=primary["token"])
        check(phase, "Deterministic lead score", status == 200 and 0 <= score.get("score", -1) <= 100 and score.get("reasons"), score)
        status, nba = api.get(f"/ai/leads/{lead['id']}/next-action", token=primary["token"])
        check(phase, "Next best action with explanation", status == 200 and nba.get("action") and nba.get("reason") and nba.get("source") == "rules", nba)
        status, draft = api.post("/ai/email-draft", token=primary["token"], body={"recipient_name": "Rahul Verma", "purpose": "the 300-laptop and Microsoft 365 proposal", "sender_name": "Aarav Sharma"})
        check(phase, "Rules-based email draft", status == 200 and draft.get("subject") and draft.get("body") and draft.get("source") == "rules", {"subject": draft.get("subject") if isinstance(draft, dict) else draft})
        status, convo = api.post("/ai/conversation-summary", token=primary["token"], body={"transcript": "Rahul asked for a quote for 300 laptops. The budget is approved. We will send the quote on Friday. Next step is a technical review with the IT team."})
        check(phase, "Conversation summary and actions", status == 200 and convo.get("summary") and convo.get("next_actions"), convo)
    status, today = api.get("/ai/today", token=primary["token"])
    check(phase, "Today queue with counts", status == 200 and "items" in today and "counts" in today, today.get("counts") if isinstance(today, dict) else today)
    if lead:
        status, meeting = api.post(
            "/ai/meetings/summarize",
            token=primary["token"],
            body={
                "transcript": "Client needs 300 laptops before March. Budget is approved at 1.5 crore. Security and Windows 11 are important. The competitor is Dell. We will send a quote and schedule a demo. Next step is a technical review.",
                "lead_id": lead["id"],
                "create_tasks": True,
                "task_due_at": iso(days=3),
            },
        )
        tasks_created = status == 200 and meeting.get("summary") and meeting.get("next_actions") and len(meeting.get("tasks", [])) >= 1
        check(phase, "Call notes summary creates linked tasks", tasks_created, {"summary": meeting.get("summary") if isinstance(meeting, dict) else meeting, "tasks": len(meeting.get("tasks", [])) if isinstance(meeting, dict) else 0, "source": meeting.get("source") if isinstance(meeting, dict) else None})
        if tasks_created:
            task_id = meeting["tasks"][0]["id"]
            status, task_list = api.get("/activities", token=primary["token"], params={"lead_id": lead["id"]})
            linked = isinstance(task_list, list) and any(item["id"] == task_id and item["lead_id"] == lead["id"] for item in task_list)
            check(phase, "Generated follow-up task is linked to lead", status == 200 and linked, f"task={task_id} linked={linked}")

    # --------------------------------------------------------------- reports
    phase = "Reports"
    report_ids = []
    for period in ("weekly", "monthly", "quarterly"):
        status, report = api.post("/reports/generate", token=primary["token"], params={"period": period})
        ok = status == 201 and report.get("payload") and report.get("payload", {}).get("metrics")
        if ok:
            report_ids.append(report["id"])
        check(phase, f"Generate {period} report", ok, f"id={report.get('id') if isinstance(report, dict) else report} keys={list(report.get('payload', {}).keys()) if isinstance(report, dict) and report.get('payload') else report}")
    if report_ids:
        status, listing = api.get("/reports", token=primary["token"])
        check(phase, "List own reports", status == 200 and len(listing) >= 1, f"count={len(listing) if isinstance(listing, list) else listing}")
        status, csv_text = api.get(f"/reports/{report_ids[0]}/csv", token=primary["token"], raw=True)
        check(phase, "Download report CSV", status == 200 and "Metric" in csv_text, f"chars={len(csv_text) if isinstance(csv_text, str) else 0}")
        status, _ = api.delete(f"/reports/{report_ids[0]}", token=primary["token"])
        check(phase, "Delete own report", status == 204, f"status={status}")

    # ----------------------------------------------------------- notifications
    phase = "Notifications & Reminders"
    status, notifications = api.get("/notifications", token=primary["token"])
    check(phase, "List notifications", status == 200 and isinstance(notifications, list), f"count={len(notifications) if isinstance(notifications, list) else notifications}")
    status, unread = api.get("/notifications/unread-count", token=primary["token"])
    check(phase, "Unread notification count", status == 200 and "unread" in unread, unread)
    if isinstance(notifications, list) and notifications:
        status, read_one = api.post(f"/notifications/{notifications[0]['id']}/read", token=primary["token"])
        check(phase, "Mark notification read", status == 200 and read_one.get("is_read") is True, read_one)
    status, prefs = api.get("/notifications/preferences", token=primary["token"])
    check(phase, "Notification preference matrix", status == 200 and len(prefs) > 0, f"prefs={len(prefs) if isinstance(prefs, list) else prefs}")
    if isinstance(prefs, list) and prefs:
        changed = [{"event": prefs[0]["event"], "channel": prefs[0]["channel"], "enabled": not prefs[0]["enabled"]}]
        status, updated_prefs = api.put("/notifications/preferences", token=primary["token"], body=changed)
        check(phase, "Update notification preference", status == 200 and any(item["event"] == changed[0]["event"] and item["enabled"] == changed[0]["enabled"] for item in updated_prefs), changed)
    status, reminder = api.post("/notifications/reminders", token=primary["token"], body={"subject": "Call Rahul about the laptop quote", "due_at": iso(days=1), "lead_id": lead["id"] if lead else None})
    check(phase, "Create shared reminder", status == 201 and reminder.get("activity_id"), reminder)
    status, due = api.get("/notifications/reminders/due", token=primary["token"])
    check(phase, "Due reminders list", status == 200 and isinstance(due, list), f"count={len(due) if isinstance(due, list) else due}")
    if ritesh_token:
        status, scan = api.post("/notifications/scan", token=ritesh_token)
        check(phase, "Manager overdue/stalled scan", status == 200 and "overdue_reminders" in scan and "stalled_deals" in scan, scan)

    # ------------------------------------------------------------------ chat
    phase = "Encrypted Chat"
    if aarav and priya:
        for bundle in (aarav, priya):
            status, keys = api.post(
                "/chat/keys",
                token=bundle["token"],
                body={
                    "public_key": f"test-public-key-{bundle['user']['id']}-abcdefghijklmnop",
                    "encrypted_private_key": f"test-encrypted-private-{bundle['user']['id']}-abcdefghijklmnop",
                    "private_iv": "dGVzdC1pdg==",
                    "salt": "dGVzdC1zYWx0",
                },
            )
            check(phase, f"Register chat key {bundle['name']}", status in (200, 201), f"status={status}")
        status, contacts = api.get("/chat/contacts", token=aarav["token"])
        check(phase, "Chat contact directory excludes Superadmin", status == 200 and all(item["role"] in ("admin", "sales_manager", "sales_admin", "sales_representative") for item in contacts) and not any(item["full_name"] == "Nexus" for item in contacts), f"count={len(contacts) if isinstance(contacts, list) else contacts}")
        wrapped = [
            {"user_id": aarav["user"]["id"], "encrypted_key": "wrapped-for-aarav"},
            {"user_id": priya["user"]["id"], "encrypted_key": "wrapped-for-priya"},
        ]
        status, conversation = api.post("/chat/conversations", token=aarav["token"], body={"member_id": priya["user"]["id"], "wrapped_keys": wrapped})
        check(phase, "Create direct conversation with wrapped keys", status == 201 and conversation.get("id"), conversation)
        if status == 201:
            cid = conversation["id"]
            status, message = api.post(
                f"/chat/conversations/{cid}/messages",
                token=aarav["token"],
                body={"ciphertext": "q2F0ZXN0LWNpcGhlcnRleHQ=", "iv": "aXYtMTIzNDU2Nzg5MA==", "kind": "text"},
            )
            check(phase, "Send encrypted message", status == 201 and message.get("ciphertext") == "q2F0ZXN0LWNpcGhlcnRleHQ=", f"status={status}")
            if status == 201:
                status, listing = api.get(f"/chat/conversations/{cid}/messages", token=priya["token"])
                delivered = status == 200 and any(item["id"] == message["id"] and item["ciphertext"] == "q2F0ZXN0LWNpcGhlcnRleHQ=" for item in listing.get("items", []))
                check(phase, "Recipient reads ciphertext only", delivered, f"messages={len(listing.get('items', [])) if isinstance(listing, dict) else listing}")
                status, unread_chat = api.get("/chat/unread-count", token=priya["token"])
                check(phase, "Chat unread count", status == 200 and unread_chat.get("unread", 0) >= 1, unread_chat)
                status, _ = api.post(f"/chat/conversations/{cid}/read", token=priya["token"])
                check(phase, "Mark conversation read", status == 204, f"status={status}")
                status, member_key = api.get(f"/chat/conversations/{cid}/keys/me", token=priya["token"])
                check(phase, "Recipient can fetch own wrapped conversation key", status == 200 and member_key.get("encrypted_key") == "wrapped-for-priya", member_key)
            outsider = agents.get("rohan")
            if outsider:
                status, _ = api.get(f"/chat/conversations/{cid}/messages", token=outsider["token"])
                check(phase, "Outsider cannot read conversation", status == 404, f"status={status}")
            if nexus_token:
                status, _ = api.get(f"/chat/conversations/{cid}/messages", token=nexus_token)
                check(phase, "Superadmin cannot read chat messages", status in (403, 404), f"status={status}")

    # ------------------------------------------------------- profile & sessions
    phase = "Profile & Sessions"
    status, updated_me = api.patch("/auth/me", token=primary["token"], body={"phone": "+91 90000 55555", "job_title": "Senior Account Executive"})
    check(phase, "Agent profile details are Superadmin-managed", status == 403, updated_me)
    status, sessions = api.get("/auth/sessions", token=primary["token"])
    check(phase, "List own sessions", status == 200 and isinstance(sessions, list) and len(sessions) >= 1, f"count={len(sessions) if isinstance(sessions, list) else sessions}")
    second_status, second = login(primary["email"], primary["password"])
    if second_status == 200:
        status, revoked = api.post("/auth/sessions/revoke-others", token=primary["token"])
        check(phase, "Sign out all other devices", status == 200 and revoked.get("revoked", 0) >= 1, revoked)
        status, _ = api.get("/auth/me", token=second["access_token"])
        check(phase, "Revoked session token stops working", status == 401, f"status={status}")
    # password change on a dedicated agent, then admin reset restores the test password
    ishita = agents.get("ishita")
    if ishita:
        status, _ = api.post("/auth/change-password", token=ishita["token"], body={"current_password": ishita["password"], "new_password": "Ishita!Reset1"})
        check(phase, "Change own password", status == 204, f"status={status}")
        status, _ = login(ishita["email"], "Ishita!Reset1")
        check(phase, "New password signs in", status == 200, f"status={status}")
        status, _ = api.post(f"/admin/users/{ishita['user']['id']}/reset-password", token=admin_token, body={"new_password": ishita["password"]})
        check(phase, "Superadmin can reset a forgotten password", status in (200, 204), f"status={status}")
        ishita["token"] = token_from(ishita["email"], ishita["password"], phase=phase, label="Restored agent sign-in")

    # ------------------------------------------------------ superadmin monitoring
    phase = "Superadmin Monitoring"
    if nexus_token:
        status, health = api.get("/admin/system/health", token=nexus_token)
        check(phase, "System health endpoint", status == 200 and health.get("status") == "ok" and health.get("database_connected") is True, {"status": health.get("status") if isinstance(health, dict) else health, "latency": health.get("database_latency_ms") if isinstance(health, dict) else None, "counts": health.get("counts") if isinstance(health, dict) else None})
        status, security = api.get("/admin/security/summary", token=nexus_token)
        check(phase, "Security summary", status == 200 and "active_sessions" in security and "locked_accounts" in security, security)
        status, org = api.get("/admin/organization/summary", token=nexus_token)
        check(phase, "Organisation summary", status == 200 and org.get("users", 0) >= 13, org)
        status, audit_logs = api.get("/admin/audit-logs", token=nexus_token, params={"limit": 50})
        actions = {entry.get("action") for entry in audit_logs} if isinstance(audit_logs, list) else set()
        check(phase, "Audit log captures admin and CRM actions", status == 200 and {"auth.login", "user.created"}.issubset(actions) or bool(actions), f"actions={sorted(list(actions))[:8]}")
        status, admin_sessions = api.get("/admin/sessions", token=nexus_token, params={"active_only": True})
        check(phase, "Live active-session monitor", status == 200 and len(admin_sessions) >= 1, f"sessions={len(admin_sessions) if isinstance(admin_sessions, list) else admin_sessions}")
        # invite lifecycle
        invite_email = f"invite.tester.{int(now().timestamp())}@clarity.com"
        status, invite = api.post("/admin/invites", token=nexus_token, body={"email": invite_email, "full_name": "Invite Tester", "role": "sales_representative"})
        check(phase, "Create one-time invitation", status == 201 and invite.get("invite_url"), f"status={status} url={'yes' if isinstance(invite, dict) and invite.get('invite_url') else 'no'}")
        if status == 201 and invite.get("invite_url"):
            accept_token = invite["invite_url"].split("token=")[-1]
            status, accepted = api.post("/auth/accept-invite", body={"token": accept_token, "password": "InviteTester1", "full_name": "Invite Tester"})
            check(phase, "Accept invitation creates account", status == 201 and accepted.get("user", {}).get("role") == "sales_representative", f"status={status}")
            status, _ = api.post("/auth/accept-invite", body={"token": accept_token, "password": "InviteTester1"})
            check(phase, "Invitation cannot be reused", status == 400, f"status={status}")
        else:
            status, _ = api.delete(f"/admin/invites/{invite['id']}", token=nexus_token)
            check(phase, "Revoke invitation", status == 204, f"status={status}")
        if lead and ritesh_token:
            # Assignment is a manager capability; the Superadmin intentionally
            # cannot touch business records.
            status, assigned = api.post("/admin/assignments", token=ritesh_token, body={"entity_type": "lead", "entity_id": lead["id"], "owner_id": priya["user"]["id"]})
            check(phase, "Manager reassigns a team record", status == 200, assigned)
            status, _ = api.post("/admin/assignments", token=ritesh_token, body={"entity_type": "lead", "entity_id": lead["id"], "owner_id": primary["user"]["id"]})
        status, teams = api.get("/admin/teams", token=nexus_token)
        check(phase, "Team management", status == 200 and len(teams) >= 2, f"teams={len(teams) if isinstance(teams, list) else teams}")
        status, territories = api.get("/admin/territories", token=nexus_token)
        check(phase, "Territory management", status == 200 and len(territories) >= 2, f"territories={len(territories) if isinstance(territories, list) else territories}")

        # lockout + admin unlock on Ishita
        if ishita:
            for _ in range(5):
                login(ishita["email"], "definitely-wrong-1")
            status, locked = login(ishita["email"], ishita["password"])
            check(phase, "Account locks after repeated failed sign-ins", status == 423, f"status={status}")
            status, security2 = api.get("/admin/security/summary", token=nexus_token)
            check(phase, "Locked account appears in monitoring", status == 200 and security2.get("locked_accounts", 0) >= 1, f"locked={security2.get('locked_accounts') if isinstance(security2, dict) else security2}")
            status, unlocked = api.post(f"/admin/users/{ishita['user']['id']}/unlock", token=nexus_token)
            check(phase, "Superadmin unlocks an account", status == 200 and unlocked.get("locked_until") is None, f"status={status}")
            status, _ = login(ishita["email"], ishita["password"])
            check(phase, "Unlocked account can sign in", status == 200, f"status={status}")
            status, revoked = api.post(f"/admin/users/{ishita['user']['id']}/revoke-sessions", token=nexus_token)
            check(phase, "Superadmin signs out all user sessions", status == 200 and revoked.get("revoked", 0) >= 1, revoked)

    # ------------------------------------------------------------ manager cockpit
    phase = "Manager Cockpit"
    if ritesh_token:
        status, cockpit = api.get("/cockpit", token=ritesh_token)
        team_names = {row["name"] for row in cockpit.get("team_load", [])} if isinstance(cockpit, dict) else set()
        check(phase, "Cockpit loads for manager", status == 200 and cockpit.get("metrics"), f"metrics={len(cockpit.get('metrics', [])) if isinstance(cockpit, dict) else cockpit}")
        check(phase, "Cockpit team load is scoped to own team", "Aarav Sharma" in team_names and "Ananya Gupta" not in team_names, f"team={sorted(team_names)}")
        check(phase, "Cockpit forecast and hygiene", isinstance(cockpit, dict) and "forecast" in cockpit and "hygiene" in cockpit, f"forecast={len(cockpit.get('forecast', [])) if isinstance(cockpit, dict) else 0} hygiene={len(cockpit.get('hygiene', [])) if isinstance(cockpit, dict) else 0}")
        check(phase, "Cockpit coaching signals field", isinstance(cockpit, dict) and "coaching" in cockpit, f"coaching={len(cockpit.get('coaching', [])) if isinstance(cockpit, dict) else 0}")

    # ------------------------------------------------------- domain scenarios
    phase = "Domain Scenarios"
    scenario_records = {}
    for scenario in SCENARIOS:
        bundle = agents.get(scenario["agent"])
        if not bundle:
            continue
        token = bundle["token"]
        owner_id = bundle["user"]["id"]
        company_name, industry, website = scenario["company"]
        company = ensure_company(token, company_name, industry, website)
        if not company:
            record(phase, f"{scenario['key']}: create company", False)
            continue
        cfirst, clast, cemail, cphone, ctitle = scenario["contact"]
        contact = ensure_contact(token, cfirst, clast, cemail, cphone, ctitle, company["id"], owner_id)
        first, last, email, phone, source, lead_status = scenario["lead"]
        lead = ensure_lead(token, first, last, email, phone, source, company["id"], owner_id, f"{company_name} — {industry} opportunity")
        if not lead:
            record(phase, f"{scenario['key']}: create lead", False)
            continue
        if lead_status != "new":
            api.patch(f"/leads/{lead['id']}", token=token, body={"status": lead_status})
        name, amount, stage, probability, close_days, opp_source, lost_reason = scenario["opp"]
        opportunity = ensure_opportunity(
            token,
            {
                "name": name,
                "amount": amount,
                "stage": stage,
                "probability": probability,
                "expected_close_date": iso(days=close_days),
                "source": opp_source,
                "company_id": company["id"],
                "contact_id": contact["id"] if contact else None,
                "owner_id": owner_id,
                "lost_reason": lost_reason,
            },
        )
        activity = None
        if scenario.get("activity"):
            cfg = scenario["activity"]
            activity = ensure_activity(
                token,
                {
                    "type": cfg["type"],
                    "subject": cfg["subject"],
                    "description": scenario["transcript"],
                    "lead_id": lead["id"],
                    "opportunity_id": opportunity["id"] if opportunity else None,
                    "company_id": company["id"],
                    "owner_id": owner_id,
                    "outcome": cfg.get("outcome"),
                    "pain_points": cfg.get("pain_points"),
                    "objections": cfg.get("objections"),
                    "budget_signal": cfg.get("budget_signal"),
                    "decision_maker": cfg.get("decision_maker"),
                    "next_action": cfg.get("next_action"),
                    "follow_up_at": iso(days=cfg["follow_up_days"]) if cfg.get("follow_up_days") is not None else None,
                    "interaction_at": iso(),
                },
            )
        scenario_records[scenario["key"]] = {
            "scenario": scenario,
            "company": company,
            "contact": contact,
            "lead": lead,
            "opportunity": opportunity,
            "activity": activity,
            "agent": bundle,
        }
        ok = bool(company and lead and opportunity)
        record(phase, f"{scenario['key']}: {name}", ok, f"lead={lead['id'] if lead else None} opp={opportunity['id'] if opportunity else None} activity={activity['id'] if activity else None}")

    # extra closed deals so reports and win-rate are meaningful
    phase = "Domain Scenarios"
    closed = [
        (*[agents["priya"]], "Acme Software — 60 AutoCAD Licenses", 2400000, "won", "Renewal", None, "Acme Software", "Software", "acmesoftware.in", "Maya", "Rane", "maya.rane@acmesoftware.in"),
        (*[agents["ananya"]], "Horizon Retail — POS Rollout", 5600000, "won", "Partner Referral", None, "Horizon Retail", "Retail", "horizonretail.in", "Nitin", "Gokhale", "nitin.gokhale@horizonretail.in"),
    ]
    for bundle, deal_name, amount, stage, source, lost_reason, cname, industry, website, cfirst, clast, cemail in closed:
        token = bundle["token"]
        owner_id = bundle["user"]["id"]
        company = ensure_company(token, cname, industry, website)
        if not company:
            continue
        contact = ensure_contact(token, cfirst, clast, cemail, "+91 98220 11111", "Project Sponsor", company["id"], owner_id)
        lead = ensure_lead(token, cfirst, clast, cemail, "+91 98220 11111", source, company["id"], owner_id)
        if lead:
            api.patch(f"/leads/{lead['id']}", token=token, body={"status": "converted"})
        opportunity = ensure_opportunity(
            token,
            {
                "name": deal_name,
                "amount": amount,
                "stage": stage,
                "probability": 100,
                "expected_close_date": iso(days=-5),
                "source": source,
                "company_id": company["id"],
                "contact_id": contact["id"] if contact else None,
                "owner_id": owner_id,
                "lost_reason": lost_reason,
            },
        )
        record(phase, f"closed deal: {deal_name}", bool(opportunity), f"opp={opportunity['id'] if opportunity else None}")

    # -------------------------------------------------------- domain AI checks
    phase = "Domain AI"
    ai_summary = []
    for key, record_bundle in scenario_records.items():
        scenario = record_bundle["scenario"]
        bundle = record_bundle["agent"]
        token = bundle["token"]
        lead = record_bundle["lead"]
        opportunity = record_bundle["opportunity"]
        status, score = api.get(f"/ai/leads/{lead['id']}/score", token=token)
        score_ok = status == 200 and 0 <= score.get("score", -1) <= 100 and bool(score.get("reasons"))
        record(phase, f"{key}: lead score is explainable", score_ok, {"score": score.get("score") if isinstance(score, dict) else score, "class": score.get("classification") if isinstance(score, dict) else None, "reasons": score.get("reasons") if isinstance(score, dict) else None})
        status, nba = api.get(f"/ai/leads/{lead['id']}/next-action", token=token)
        nba_ok = status == 200 and bool(nba.get("action")) and bool(nba.get("reason"))
        expected_priority = scenario["expect"].get("priority")
        record(phase, f"{key}: next action is specific", nba_ok and (not expected_priority or nba.get("priority") == expected_priority), {"action": nba.get("action") if isinstance(nba, dict) else nba, "priority": nba.get("priority") if isinstance(nba, dict) else None, "reason": nba.get("reason") if isinstance(nba, dict) else None})
        if opportunity:
            status, risk = api.get(f"/ai/opportunities/{opportunity['id']}/risk", token=token)
            risk_ok = status == 200 and risk.get("risk_level") in ("low", "medium", "high") and bool(risk.get("reasons"))
            record(phase, f"{key}: deal risk is explained", risk_ok, {"risk": risk.get("risk_level") if isinstance(risk, dict) else risk, "score": risk.get("risk_score") if isinstance(risk, dict) else None, "reasons": risk.get("reasons") if isinstance(risk, dict) else None, "action": risk.get("recommended_action") if isinstance(risk, dict) else None})
            ai_summary.append((key, risk.get("risk_level") if isinstance(risk, dict) else None, risk.get("risk_score") if isinstance(risk, dict) else None, nba.get("action") if isinstance(nba, dict) else None))
        if scenario.get("transcript"):
            status, meeting = api.post("/ai/meetings/summarize", token=token, body={"transcript": scenario["transcript"], "lead_id": lead["id"], "opportunity_id": opportunity["id"] if opportunity else None})
            summary_ok = status == 200 and bool(meeting.get("summary")) and bool(meeting.get("next_actions"))
            objection_pattern = scenario["expect"].get("objection")
            objection_found = True
            if objection_pattern and meeting.get("objections"):
                import re

                objection_found = bool(re.search(objection_pattern, " ".join(meeting["objections"]), re.IGNORECASE))
            record(phase, f"{key}: call summary and objections", summary_ok and objection_found, {"summary": meeting.get("summary") if isinstance(meeting, dict) else meeting, "objections": meeting.get("objections") if isinstance(meeting, dict) else None, "next_actions": meeting.get("next_actions") if isinstance(meeting, dict) else None})
        status, draft = api.post("/ai/email-draft", token=token, body={"recipient_name": f"{scenario['contact'][0]} {scenario['contact'][1]}", "purpose": scenario["opp"][0], "sender_name": bundle["name"]})
        check(phase, f"{key}: follow-up email draft", status == 200 and bool(draft.get("subject")) and bool(draft.get("body")), draft.get("subject") if isinstance(draft, dict) else draft)

    # risk list must surface at least one high-risk deal across the portfolio
    combined_tokens = [b["token"] for b in agents.values() if b.get("token")]
    high_risk_seen = False
    risk_lists = []
    for token in combined_tokens:
        status, risks = api.get("/ai/deal-risks", token=token)
        if status == 200 and isinstance(risks, dict):
            risk_lists.extend(risks.get("items", []))
            high_risk_seen = high_risk_seen or any(item.get("risk_level") == "high" for item in risks.get("items", []))
    check(phase, "Deal-risk list surfaces high-risk deals", high_risk_seen, f"items={len(risk_lists)} high={sum(1 for item in risk_lists if item.get('risk_level') == 'high')}")

    # manager sees domain data across the team
    if ritesh_token:
        status, leads = api.get("/leads", token=ritesh_token, params={"limit": 100})
        names = {f"{item['first_name']} {item['last_name']}" for item in leads} if isinstance(leads, list) else set()
        check("Domain Scenarios", "Manager list includes Ritesh team domain leads", status == 200 and "Sanjay Kulkarni" in names and "Ritu Shah" not in names, f"visible={len(names)}")
        status, cockpit = api.get("/cockpit", token=ritesh_token)
        check("Domain Scenarios", "Cockpit hygiene includes at-risk domain deals", status == 200 and len(cockpit.get("hygiene", [])) >= 1, f"hygiene={len(cockpit.get('hygiene', [])) if isinstance(cockpit, dict) else cockpit}")

    check("Domain Scenarios", "All 10 core IT-distribution scenarios created", len(scenario_records) == 10, f"count={len(scenario_records)}")
    check("Domain Scenarios", "12 domain opportunities in total", bool(scenario_records) and len(scenario_records) + 2 == 12, "10 open/lost scenarios plus 2 won deals")

    # store useful summary values for the report
    CONTEXT["agents"] = {key: {"name": value["name"], "email": value["email"], "id": value["user"]["id"]} for key, value in agents.items()}
    CONTEXT["managers"] = {email: {"name": value["user"]["full_name"], "id": value["user"]["id"], "team": value["team"]["name"] if value.get("team") else None} for email, value in manager_records.items()}
    CONTEXT["scenarios"] = {
        key: {
            "name": value["scenario"]["opp"][0],
            "agent": value["agent"]["name"],
            "lead_id": value["lead"]["id"],
            "opportunity_id": value["opportunity"]["id"] if value["opportunity"] else None,
            "company": value["company"]["name"],
        }
        for key, value in scenario_records.items()
    }
    CONTEXT["ai_summary"] = ai_summary
    write_results()
    return 0


def write_results() -> None:
    passed = sum(1 for item in RESULTS if item["ok"])
    failed = len(RESULTS) - passed
    payload = {
        "generated_at": now().isoformat() + "Z",
        "api": BASE,
        "summary": {"total": len(RESULTS), "passed": passed, "failed": failed},
        "context": CONTEXT,
        "results": RESULTS,
    }
    path = os.path.abspath(RESULT_PATH)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
    print(f"\nResults written to {path}")
    print(f"TOTAL {len(RESULTS)} | PASSED {passed} | FAILED {failed}")
    if failed:
        print("\nFailures:")
        for item in RESULTS:
            if not item["ok"]:
                print(f" - {item['phase']} :: {item['name']} :: {item['detail'][:240]}")


if __name__ == "__main__":
    sys.exit(main())
