#!/usr/bin/env python3
"""Populate a Clarity CRM workspace with two realistic sales teams.

The script talks only to a running Clarity CRM API (the live deployment by
default), so it never needs direct database access. It is safe to run more
than once: accounts, teams, territories, companies, contacts, leads,
opportunities, activities, attachments, reminders, reports, and chats are
matched by natural keys before anything new is created.

Required environment variables (never commit them):

    CLARITY_SUPERADMIN_EMAIL     Superadmin sign-in email
    CLARITY_SUPERADMIN_PASSWORD  Superadmin password

Optional environment variables:

    CLARITY_API_URL              API base (default: live Render API)
    SEED_MANAGER_PASSWORD        Password for the two seeded manager accounts
    SEED_AGENT_PASSWORD          Password for the two seeded agent accounts
    SEED_CHAT_BACKUP_PASSPHRASE  Passphrase for the seeded chat key backups

Run with a Python that has the backend requirements installed (the backend
virtualenv already includes ``cryptography``)::

    python backend/scripts/seed_workspace.py
"""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import os
import time
import uuid
import zipfile
from collections import deque
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib import error as urlerror
from urllib import parse as urlparse
from urllib import request as urlrequest

try:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
except ImportError as exc:  # pragma: no cover - depends on local environment
    raise SystemExit(
        "The 'cryptography' package is required. Run this with the backend virtualenv Python."
    ) from exc

API_BASE = os.environ.get("CLARITY_API_URL", "https://project-crm-6r3u.onrender.com/api/v1").rstrip("/")
SUPER_EMAIL = os.environ.get("CLARITY_SUPERADMIN_EMAIL", "").strip().lower()
SUPER_PASSWORD = os.environ.get("CLARITY_SUPERADMIN_PASSWORD", "")
MANAGER_PASSWORD = os.environ.get("SEED_MANAGER_PASSWORD", "manager@12345")
AGENT_PASSWORD = os.environ.get("SEED_AGENT_PASSWORD", "sales@123345")
CHAT_BACKUP_PASSPHRASE = os.environ.get("SEED_CHAT_BACKUP_PASSPHRASE", "ClarityChat!2026")
CHAT_BACKUP_ITERATIONS = 600_000
REQUEST_WINDOW_LIMIT = 108

OAEP = padding.OAEP(
    mgf=padding.MGF1(algorithm=hashes.SHA256()),
    algorithm=hashes.SHA256(),
    label=None,
)


def log(message: str) -> None:
    print(f"[seed] {message}", flush=True)


def now_utc() -> datetime:
    return datetime.utcnow().replace(microsecond=0)


def at(days: float = 0, hours: float = 0) -> datetime:
    return (now_utc() + timedelta(days=days, hours=hours)).replace(microsecond=0)


def iso(value: datetime) -> str:
    return value.replace(microsecond=0).isoformat()


def parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.replace(tzinfo=None)


class ApiError(RuntimeError):
    def __init__(self, method: str, path: str, status_code: int, detail: Any):
        self.method = method
        self.path = path
        self.status_code = status_code
        self.detail = detail
        super().__init__(f"{method} {path} -> HTTP {status_code}: {detail}")


class Client:
    """Small API client with per-token pacing and automatic 429 retry."""

    def __init__(self, token: str | None = None):
        self.token = token
        self.window: deque[float] = deque()

    def _pace(self) -> None:
        now = time.monotonic()
        while self.window and now - self.window[0] > 60:
            self.window.popleft()
        if len(self.window) >= REQUEST_WINDOW_LIMIT:
            wait = 61 - (now - self.window[0])
            if wait > 0:
                time.sleep(wait)
        self.window.append(time.monotonic())

    def _request(
        self,
        method: str,
        path: str,
        *,
        body: bytes | None = None,
        content_type: str | None = None,
        query: dict[str, Any] | None = None,
        allow_status: tuple[int, ...] = (),
    ) -> tuple[int, bytes]:
        url = API_BASE + path
        if query:
            clean = {key: value for key, value in query.items() if value is not None}
            if clean:
                url += "?" + urlparse.urlencode(clean)
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        if content_type:
            headers["Content-Type"] = content_type

        status_code = 0
        raw = b""
        for attempt in range(5):
            request = urlrequest.Request(url, data=body, headers=headers, method=method)
            self._pace()
            try:
                with urlrequest.urlopen(request, timeout=120) as response:
                    status_code = response.status
                    raw = response.read()
                break
            except urlerror.HTTPError as error:
                status_code = error.code
                raw = error.read()
                if status_code == 429 and attempt < 4:
                    retry = error.headers.get("Retry-After") if error.headers else None
                    wait = float(retry) if retry and retry.replace(".", "", 1).isdigit() else 10.0
                    time.sleep(min(max(wait, 1.0), 65.0) + 1.0)
                    continue
                if status_code >= 500 and attempt < 4:
                    time.sleep(2 * (attempt + 1))
                    continue
                break
            except (urlerror.URLError, TimeoutError, ConnectionError) as error:
                if attempt == 4:
                    raise ApiError(method, path, 0, str(error)) from error
                time.sleep(2 * (attempt + 1))

        if status_code >= 400 and status_code not in allow_status:
            try:
                detail: Any = json.loads(raw.decode("utf-8"))
            except Exception:
                detail = raw.decode("utf-8", "replace")[:600]
            if isinstance(detail, dict) and "detail" in detail:
                detail = detail["detail"]
            raise ApiError(method, path, status_code, detail)
        return status_code, raw

    def _json(
        self,
        method: str,
        path: str,
        *,
        data: Any = None,
        query: dict[str, Any] | None = None,
        allow_status: tuple[int, ...] = (),
    ) -> Any:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8") if data is not None else None
        status_code, raw = self._request(
            method,
            path,
            body=body,
            content_type="application/json" if body is not None else None,
            query=query,
            allow_status=allow_status,
        )
        if status_code >= 400 or not raw:
            return None
        return json.loads(raw.decode("utf-8"))

    def get(self, path: str, query: dict[str, Any] | None = None, allow_status: tuple[int, ...] = ()) -> Any:
        return self._json("GET", path, query=query, allow_status=allow_status)

    def post(self, path: str, data: Any = None, query: dict[str, Any] | None = None, allow_status: tuple[int, ...] = ()) -> Any:
        return self._json("POST", path, data=data, query=query, allow_status=allow_status)

    def patch(self, path: str, data: Any, allow_status: tuple[int, ...] = ()) -> Any:
        return self._json("PATCH", path, data=data, allow_status=allow_status)

    def put(self, path: str, data: Any, allow_status: tuple[int, ...] = ()) -> Any:
        return self._json("PUT", path, data=data, allow_status=allow_status)

    def delete(self, path: str, query: dict[str, Any] | None = None, allow_status: tuple[int, ...] = ()) -> Any:
        return self._json("DELETE", path, query=query, allow_status=allow_status)

    def upload(self, path: str, filename: str, content: bytes, content_type: str) -> Any:
        boundary = "----ClaritySeed" + uuid.uuid4().hex
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode("utf-8") + content + f"\r\n--{boundary}--\r\n".encode("utf-8")
        _, raw = self._request(
            "POST",
            path,
            body=body,
            content_type=f"multipart/form-data; boundary={boundary}",
        )
        return json.loads(raw.decode("utf-8")) if raw else None

    def download(self, path: str) -> bytes:
        _, raw = self._request("GET", path)
        return raw


def login(email: str, password: str) -> tuple[Client, dict[str, Any]]:
    client = Client()
    payload = client.post("/auth/login", {"email": email, "password": password})
    client.token = payload["access_token"]
    return client, payload["user"]


def b64e(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def b64d(value: str) -> bytes:
    return base64.b64decode(value)


def seeded_chat_secret(email: str, employee_id: str) -> str:
    """Deterministic browser secret (base64 of 32 bytes) for seeded accounts."""
    digest = hashlib.sha256(f"clarity-crm-chat-seed-v1:{email}:{employee_id}".encode()).digest()
    return b64e(digest)


def derive_chat_user_key(secret: str, employee_id: str, salt: str) -> bytes:
    material = f"{employee_id}:{secret}".encode("utf-8")
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b64d(salt),
        info=b"clarity-crm-chat-user-v1",
    ).derive(material)


class ChatIdentity:
    def __init__(self, client: Client, user: dict[str, Any]):
        self.client = client
        self.user = user
        self.email = user["email"].lower()
        self.employee_id = user.get("employee_id") or ""
        if not self.employee_id:
            raise RuntimeError(f"Account {self.email} has no employee ID; cannot set up chat keys")
        self.secret = seeded_chat_secret(self.email, self.employee_id)
        record = client.get("/chat/keys/me", allow_status=(404,))
        if record is None:
            salt = b64e(os.urandom(16))
            user_key = derive_chat_user_key(self.secret, self.employee_id, salt)
            private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            public_der = private.public_key().public_bytes(
                serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
            )
            private_der = private.private_bytes(
                serialization.Encoding.DER,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
            private_iv = os.urandom(12)
            encrypted_private = AESGCM(user_key).encrypt(private_iv, private_der, None)
            record = client.post(
                "/chat/keys",
                {
                    "public_key": b64e(public_der),
                    "encrypted_private_key": b64e(encrypted_private),
                    "private_iv": b64e(private_iv),
                    "salt": salt,
                },
            )
            log(f"registered chat key for {self.email}")
        else:
            try:
                user_key = derive_chat_user_key(self.secret, self.employee_id, record["salt"])
                private_der = AESGCM(user_key).decrypt(
                    b64d(record["private_iv"]),
                    b64d(record["encrypted_private_key"]),
                    None,
                )
            except Exception as error:
                raise RuntimeError(
                    f"Chat key for {self.email} exists but cannot be unlocked by the seed secret. "
                    "Use a fresh seeded account or reset its chat keys before seeding chat."
                ) from error
            private = serialization.load_der_private_key(private_der, password=None)

        self.private_key = private
        self.public_key = serialization.load_der_public_key(b64d(record["public_key"]))
        self.public_key_b64 = record["public_key"]

        backup_salt = os.urandom(16)
        backup_iv = os.urandom(12)
        backup_key = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=backup_salt,
            iterations=CHAT_BACKUP_ITERATIONS,
        ).derive(CHAT_BACKUP_PASSPHRASE.encode("utf-8"))
        wrapped = AESGCM(backup_key).encrypt(backup_iv, self.secret.encode("utf-8"), None)
        client.put(
            "/chat/key-backup",
            {
                "wrapped_secret": b64e(wrapped),
                "salt": b64e(backup_salt),
                "iv": b64e(backup_iv),
                "kdf_iterations": CHAT_BACKUP_ITERATIONS,
            },
        )

    def wrap_conversation_key(self, raw_key: bytes, public_key_b64: str | None = None) -> str:
        key = self.public_key if public_key_b64 is None else serialization.load_der_public_key(b64d(public_key_b64))
        return b64e(key.encrypt(raw_key, OAEP))

    def unwrap_conversation_key(self, encrypted_b64: str) -> bytes:
        return self.private_key.decrypt(b64d(encrypted_b64), OAEP)


def encrypt_chat_payload(raw_key: bytes, plain: bytes) -> tuple[str, str]:
    iv = os.urandom(12)
    return b64e(AESGCM(raw_key).encrypt(iv, plain, None)), b64e(iv)


def decrypt_chat_payload(raw_key: bytes, ciphertext: str, iv: str) -> bytes:
    return AESGCM(raw_key).decrypt(b64d(iv), b64d(ciphertext), None)


def make_pdf(title: str, lines: list[str]) -> bytes:
    def escape(text: str) -> str:
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    content = ["BT", "/F1 16 Tf", "50 760 Td", f"({escape(title)}) Tj", "/F1 10 Tf"]
    y = 730
    for line in lines:
        content.append(f"1 0 0 1 50 {y} Tm")
        content.append(f"({escape(line[:105])}) Tj")
        y -= 16
    content.append("ET")
    stream = "\n".join(content).encode("latin-1", "replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    output = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(output))
        output += f"{index} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref_pos = len(output)
    output += f"xref\n0 {len(objects) + 1}\n".encode()
    output += b"0000000000 65535 f \n"
    for offset in offsets:
        output += f"{offset:010d} 00000 n \n".encode()
    output += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode()
    return bytes(output)


def make_xlsx(sheet_name: str, rows: list[list[Any]]) -> bytes:
    def escape(value: Any) -> str:
        return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def column(index: int) -> str:
        letters = ""
        while index:
            index, remainder = divmod(index - 1, 26)
            letters = chr(65 + remainder) + letters
        return letters

    row_xml = []
    for row_index, row in enumerate(rows, 1):
        cells = []
        for column_index, value in enumerate(row, 1):
            ref = f"{column(column_index)}{row_index}"
            if isinstance(value, (int, float)):
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
            else:
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(value)}</t></is></c>')
        row_xml.append(f'<row r="{row_index}">' + "".join(cells) + "</row>")
    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<sheetData>" + "".join(row_xml) + "</sheetData></worksheet>"
    )
    files = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            "</Types>"
        ),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>"
        ),
        "xl/workbook.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets><sheet name="{escape(sheet_name[:31])}" sheetId="1" r:id="rId1"/></sheets>'
            "</workbook>"
        ),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            "</Relationships>"
        ),
        "xl/worksheets/sheet1.xml": sheet,
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content.encode("utf-8"))
    return buffer.getvalue()


def make_csv(rows: list[list[Any]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue().encode("utf-8")


# === TEAM DATA ===

TEAM_ENTERPRISE: dict[str, Any] = {
    "key": "enterprise",
    "team": {
        "name": "Enterprise Solutions",
        "department": "Enterprise Sales",
        "description": "West India enterprise accounts across BFSI, manufacturing, healthcare and logistics.",
    },
    "territory": {
        "name": "West India Enterprise",
        "region": "West India",
        "description": "Mumbai, Pune and Nashik enterprise accounts.",
    },
    "manager": {
        "email": "manager@clarity.com",
        "full_name": "Meera Deshmukh",
        "password": MANAGER_PASSWORD,
        "job_title": "Enterprise Sales Manager",
        "phone": "+91 98200 41127",
        "hire_date": "2024-02-12",
    },
    "agent": {
        "email": "salesagent@clarity.com",
        "full_name": "Rohan Kulkarni",
        "password": AGENT_PASSWORD,
        "job_title": "Senior Account Executive",
        "phone": "+91 98670 24518",
        "hire_date": "2025-04-07",
    },
    "companies": [
        {
            "name": "Sahyadri Financial Services",
            "website": "https://www.sahyadrifinancial.in",
            "industry": "Financial Services",
            "phone": "+91 22 6124 8800",
            "address": "Sahyadri House, Bandra Kurla Complex, Mumbai 400051",
        },
        {
            "name": "Deccan Precision Manufacturing",
            "website": "https://www.deccanprecision.in",
            "industry": "Manufacturing",
            "phone": "+91 20 6721 4430",
            "address": "Plot 14, Chakan MIDC, Pune 410501",
        },
        {
            "name": "Aster Multispeciality Hospitals",
            "website": "https://www.asterhospitals.in",
            "industry": "Healthcare",
            "phone": "+91 22 4890 2211",
            "address": "Aster Health Park, Andheri East, Mumbai 400069",
        },
        {
            "name": "Konkan Port Logistics",
            "website": "https://www.konkanportlogistics.in",
            "industry": "Transportation & Logistics",
            "phone": "+91 22 2757 9040",
            "address": "JNPT Road, Nhava Sheva, Navi Mumbai 400707",
        },
    ],
    "contacts": [
        {
            "company": "Sahyadri Financial Services",
            "first_name": "Aditi",
            "last_name": "Deshpande",
            "title": "Chief Information Officer",
            "email": "aditi.deshpande@sahyadrifinancial.in",
            "phone": "+91 98200 14521",
        },
        {
            "company": "Deccan Precision Manufacturing",
            "first_name": "Nikhil",
            "last_name": "Bhandari",
            "title": "Head of IT Infrastructure",
            "email": "nikhil.bhandari@deccanprecision.in",
            "phone": "+91 98220 67314",
        },
        {
            "company": "Aster Multispeciality Hospitals",
            "first_name": "Farah",
            "last_name": "Qureshi",
            "title": "Director - Digital Health",
            "email": "farah.qureshi@asterhospitals.in",
            "phone": "+91 98330 90842",
        },
        {
            "company": "Konkan Port Logistics",
            "first_name": "Sandeep",
            "last_name": "Naik",
            "title": "General Manager - Port Operations",
            "email": "sandeep.naik@konkanportlogistics.in",
            "phone": "+91 98190 44870",
        },
    ],
    "leads": [
        {
            "key": "aditi",
            "first_name": "Aditi",
            "last_name": "Deshpande",
            "email": "aditi.deshpande@sahyadrifinancial.in",
            "phone": "+91 98200 14521",
            "source": "Enterprise inbound",
            "notes": "Evaluating a phased cloud migration for core banking workloads ahead of the 2026 audit cycle.",
            "company": "Sahyadri Financial Services",
            "contact_email": "aditi.deshpande@sahyadrifinancial.in",
            "status": "qualified",
            "duplicate": {
                "first_name": "Aditi",
                "last_name": "Deshpande",
                "email": "aditi.deshpande@sahyadrifinancial.in",
                "phone": "+91 98200 14521",
                "source": "Website enquiry",
                "notes": "Legacy enquiry logged by the inside-sales desk for the same core banking programme.",
                "activity": {
                    "type": "call",
                    "subject": "Initial qualification call: core banking programme",
                    "description": "Reviewed the audit findings, workload dependencies and preferred migration waves.",
                    "due_days": -4,
                    "interaction_days": -4,
                    "outcome": "Logged the initial requirements and confirmed the audit-driven timeline.",
                    "next_action": "Share the phased migration outline with the CIO office.",
                    "completed": True,
                },
            },
            "convert": {
                "name": "Sahyadri Core Banking Cloud Migration",
                "amount": 18500000,
                "stage": "negotiation",
                "probability": 70,
                "expected_close_date": iso(at(days=18)),
                "solution_type": "cloud",
                "oem_vendor": "Amazon Web Services",
                "sku_reference": "AWS-EKS-RESERVED-3YR",
                "license_seats": 180,
                "contract_term_months": 36,
                "renewal_date": iso(at(days=14)),
                "gross_margin_percent": 22.5,
            },
        },
        {
            "key": "nikhil",
            "first_name": "Nikhil",
            "last_name": "Bhandari",
            "email": "nikhil.bhandari@deccanprecision.in",
            "phone": "+91 98220 67314",
            "source": "Partner referral",
            "notes": "Partner confirmed budget for a private cloud refresh; technical validation is underway.",
            "company": "Deccan Precision Manufacturing",
            "status": "qualified",
        },
        {
            "key": "farah",
            "first_name": "Farah",
            "last_name": "Qureshi",
            "email": "farah.qureshi@asterhospitals.in",
            "phone": "+91 98330 90842",
            "source": "Webinar follow-up",
            "notes": "Followed up after the hospital cyber-resilience roundtable; requested a zero-trust workshop.",
            "company": "Aster Multispeciality Hospitals",
            "status": "contacted",
        },
        {
            "key": "sandeep",
            "first_name": "Sandeep",
            "last_name": "Naik",
            "email": "sandeep.naik@konkanportlogistics.in",
            "phone": "+91 98190 44870",
            "source": "Trade show",
            "notes": "Met at the India Maritime Tech Expo; evaluating a managed service desk for two terminals.",
            "company": "Konkan Port Logistics",
            "status": "new",
            "manager_owned_then_assigned": True,
        },
        {
            "key": "priya",
            "first_name": "Priya",
            "last_name": "Kulkarni",
            "email": "priya.kulkarni@peninsulatelecom.in",
            "phone": "+91 98200 77431",
            "source": "Cold outreach",
            "notes": "Asked to revisit the discussion after their ERP go-live.",
            "company": None,
            "initial_status": "contacted",
            "final_status": "new",
            "status_reason": "Prospect requested to revisit after their ERP go-live in the next quarter.",
        },
        {
            "key": "rakesh",
            "first_name": "Rakesh",
            "last_name": "Sharma",
            "email": "rakesh.sharma@deccanprecision.in",
            "phone": "+91 98220 41905",
            "source": "Cold outreach",
            "notes": "Legacy MES server refresh evaluation at the Chakan plant.",
            "company": "Deccan Precision Manufacturing",
            "initial_status": "contacted",
            "final_status": "lost",
            "status_reason": "Selected incumbent vendor after a pricing renegotiation.",
        },
    ],
    "opportunities": [
        {
            "name": "Deccan Precision Private Cloud Fabric",
            "company": "Deccan Precision Manufacturing",
            "contact": "nikhil.bhandari@deccanprecision.in",
            "amount": 12400000,
            "stage": "proposal",
            "probability": 55,
            "expected_close_date": iso(at(days=32)),
            "source": "Partner referral",
            "solution_type": "hardware",
            "oem_vendor": "Dell Technologies",
            "sku_reference": "DELL-POWEREDGE-R760-8N",
            "contract_term_months": 60,
            "renewal_date": iso(at(days=330)),
            "tender_due_date": iso(at(days=9)),
            "quote_reference": "CLR-QT-2026-0431",
            "gross_margin_percent": 8.5,
        },
        {
            "name": "Aster Hospitals Zero-Trust Security Programme",
            "company": "Aster Multispeciality Hospitals",
            "contact": "farah.qureshi@asterhospitals.in",
            "amount": 9750000,
            "stage": "qualification",
            "probability": 30,
            "expected_close_date": iso(at(days=58)),
            "source": "Webinar follow-up",
            "solution_type": "cybersecurity",
            "oem_vendor": "Palo Alto Networks",
            "sku_reference": "PAN-PA-5450-3YR",
            "license_seats": 850,
            "contract_term_months": 36,
            "renewal_date": iso(at(days=22)),
            "quote_reference": "CLR-QT-2026-0427",
            "gross_margin_percent": 19.0,
        },
        {
            "name": "Konkan Port Logistics Managed SOC and Service Desk",
            "company": "Konkan Port Logistics",
            "contact": "sandeep.naik@konkanportlogistics.in",
            "amount": 6100000,
            "stage": "won",
            "initial_stage": "negotiation",
            "initial_probability": 80,
            "probability": 100,
            "expected_close_date": iso(at(days=-10)),
            "source": "Customer referral",
            "solution_type": "managed_services",
            "oem_vendor": "Microsoft",
            "sku_reference": "MS-DEFENDER-M365-E5",
            "license_seats": 420,
            "contract_term_months": 24,
            "renewal_date": iso(at(days=160)),
            "quote_reference": "CLR-QT-2026-0392",
            "gross_margin_percent": 27.5,
        },
        {
            "name": "Deccan Precision Branch Network Refresh",
            "company": "Deccan Precision Manufacturing",
            "contact": "nikhil.bhandari@deccanprecision.in",
            "amount": 14300000,
            "stage": "lost",
            "initial_stage": "negotiation",
            "initial_probability": 65,
            "probability": 0,
            "expected_close_date": iso(at(days=-5)),
            "source": "Tender/RFP",
            "solution_type": "hardware",
            "oem_vendor": "Cisco",
            "sku_reference": "CISCO-C9300-48P-5YR",
            "contract_term_months": 60,
            "quote_reference": "CLR-QT-2026-0368",
            "gross_margin_percent": 12.5,
            "lost_reason": "Incumbent matched pricing and offered extended payment terms.",
        },
    ],
    "activities": [
        {
            "type": "call",
            "subject": "Discovery call: core banking cloud roadmap",
            "description": "Reviewed the audit findings and mapped the core banking workloads to migration waves.",
            "lead": "aditi",
            "contact": "aditi.deshpande@sahyadrifinancial.in",
            "opportunity": "Sahyadri Core Banking Cloud Migration",
            "company": "Sahyadri Financial Services",
            "due_days": -2,
            "interaction_days": -2,
            "follow_up_days": 2,
            "outcome": "CIO confirmed the audit timeline and asked for a phased migration plan.",
            "pain_points": "Core banking audit findings and manual reconciliation effort.",
            "objections": "Concern about cutover downtime during quarter-end.",
            "budget_signal": "Budget approved for FY27",
            "decision_maker": "Aditi Deshpande, CIO",
            "next_action": "Share wave-one migration schedule and reference architecture.",
            "completed": True,
        },
        {
            "type": "email",
            "subject": "Proposal follow-up: private cloud fabric",
            "description": "Shared the revised bill of materials, rack layout and lease options with procurement.",
            "lead": "nikhil",
            "contact": "nikhil.bhandari@deccanprecision.in",
            "opportunity": "Deccan Precision Private Cloud Fabric",
            "company": "Deccan Precision Manufacturing",
            "due_days": -1,
            "interaction_days": -1,
            "follow_up_days": 3,
            "outcome": "Shared revised BOQ and rack layout; awaiting procurement review.",
            "pain_points": "Aging server refresh cycle and power constraints in the Pune data centre.",
            "objections": "Commercial team asked for a longer lease option.",
            "budget_signal": "Committed in annual capex",
            "decision_maker": "Nikhil Bhandari, Head of IT Infrastructure",
            "next_action": "Confirm lease versus outright purchase preference.",
            "completed": False,
        },
        {
            "type": "meeting",
            "subject": "Technical workshop: zero-trust segmentation",
            "description": "Walked through clinical VLAN segmentation, device profiling and the proposed pilot scope.",
            "lead": "farah",
            "contact": "farah.qureshi@asterhospitals.in",
            "opportunity": "Aster Hospitals Zero-Trust Security Programme",
            "company": "Aster Multispeciality Hospitals",
            "due_days": 1,
            "interaction_days": -1,
            "follow_up_days": 4,
            "outcome": "Security team walked through micro-segmentation requirements for clinical VLANs.",
            "pain_points": "Unmanaged medical devices and flat network segments.",
            "objections": "Clinical teams want zero downtime during rollout.",
            "budget_signal": "Parallel budget review with CISO office",
            "decision_maker": "Farah Qureshi, Director - Digital Health",
            "next_action": "Send workshop readout and pilot scope.",
            "completed": False,
        },
        {
            "type": "whatsapp",
            "subject": "Shared hospital cyber-resilience brief",
            "description": "Shared the resilience checklist and confirmed receipt with the digital health office.",
            "contact": "farah.qureshi@asterhospitals.in",
            "company": "Aster Multispeciality Hospitals",
            "due_days": -1,
            "interaction_days": -1,
            "follow_up_days": 2,
            "outcome": "Shared the resilience checklist and confirmed receipt.",
            "next_action": "Confirm attendees for the technical workshop.",
            "completed": True,
        },
        {
            "type": "task",
            "subject": "Update renewal forecast for Sahyadri",
            "description": "Align the renewal date, commercial sheet and forecast notes before the Friday review.",
            "opportunity": "Sahyadri Core Banking Cloud Migration",
            "company": "Sahyadri Financial Services",
            "due_days": 3,
            "interaction_days": -0.5,
            "next_action": "Update the forecast notes and share the revised renewal schedule.",
            "completed": False,
        },
        {
            "type": "follow_up",
            "subject": "Confirm port operations walkthrough slot",
            "description": "Coordinate a terminal walkthrough with operations and the service desk lead.",
            "lead": "sandeep",
            "contact": "sandeep.naik@konkanportlogistics.in",
            "company": "Konkan Port Logistics",
            "due_days": 2,
            "interaction_days": -0.5,
            "follow_up_days": 2,
            "next_action": "Lock a walkthrough date with terminal operations.",
            "completed": False,
        },
        {
            "type": "note",
            "subject": "Account plan: Aster Hospital security programme",
            "description": "Champion is the Director of Digital Health; procurement will require a joint pilot plan with clinical engineering before the commercial review.",
            "contact": "farah.qureshi@asterhospitals.in",
            "opportunity": "Aster Hospitals Zero-Trust Security Programme",
            "company": "Aster Multispeciality Hospitals",
            "visibility": "private",
            "due_days": -1,
            "interaction_days": -1,
            "next_action": "Prepare the joint pilot plan outline.",
            "completed": False,
        },
        {
            "type": "attachment",
            "subject": "Signed engagement scope: Sahyadri cloud migration",
            "description": "Signed scope document and commercial assumptions shared with the client.",
            "lead": "aditi",
            "contact": "aditi.deshpande@sahyadrifinancial.in",
            "opportunity": "Sahyadri Core Banking Cloud Migration",
            "company": "Sahyadri Financial Services",
            "due_days": 5,
            "interaction_days": -1,
            "completed": True,
        },
    ],
    "manager_private_note": {
        "type": "note",
        "subject": "Manager note: Enterprise pipeline priorities",
        "description": "Focus this week on the Sahyadri renewal forecast and Aster security workshop preparation. Keep the Deccan margin exception ready for the Friday review.",
        "company": "Sahyadri Financial Services",
        "visibility": "private",
        "due_days": 1,
        "interaction_days": -0.25,
        "next_action": "Review the margin exception with the commercial desk.",
        "completed": False,
    },
    "reminder": {
        "subject": "Reminder: confirm Sahyadri commercial sheet",
        "message": "Check that the revised commercial sheet has been filed before the Friday forecast review.",
        "due_days": 2,
        "lead": "aditi",
        "opportunity": "Sahyadri Core Banking Cloud Migration",
    },
    "attachments": {
        "activity_subject": "Signed engagement scope: Sahyadri cloud migration",
        "files": [
            {
                "kind": "pdf",
                "filename": "Sahyadri-Cloud-Migration-Scope-v2.pdf",
                "content_type": "application/pdf",
                "title": "Sahyadri Core Banking Cloud Migration - Engagement Scope",
                "lines": [
                    "Prepared for: Sahyadri Financial Services",
                    "Prepared by: Clarity CRM Enterprise Solutions",
                    "Scope: Phased migration of core banking workloads to AWS",
                    "Wave 1: Reporting and reconciliation workloads",
                    "Commercial reference: pending final confirmation",
                    "Contract term: 36 months",
                    "Gross margin: 22.5 percent",
                    "Renewal review: " + at(days=14).strftime("%d %b %Y"),
                    "Next milestone: Technical validation and wave-one plan sign-off",
                ],
            },
            {
                "kind": "xlsx",
                "filename": "Sahyadri-Migration-Wave-Plan.xlsx",
                "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "sheet": "Migration Waves",
                "rows": [
                    ["Workstream", "Owner", "Duration (weeks)", "Milestone"],
                    ["Discovery and dependency mapping", "Rohan Kulkarni", 2, "Architecture baseline"],
                    ["Landing zone and security controls", "Cloud Engineering", 3, "Security sign-off"],
                    ["Reporting and reconciliation wave", "Migration Squad", 4, "Wave-one cutover"],
                    ["Core banking wave", "Migration Squad", 6, "Production handover"],
                ],
            },
        ],
        "temporary": {
            "filename": "Commercial-Assumptions-Draft.txt",
            "content_type": "text/plain",
            "text": "Draft commercial assumptions for the wave-one reserved capacity and migration support window.\n",
        },
    },
    "ai": {
        "search_query": "Sahyadri",
        "lead": "nikhil",
        "opportunity": "Sahyadri Core Banking Cloud Migration",
        "email_draft": {
            "recipient_name": "Aditi Deshpande",
            "purpose": "Share the wave-one cloud migration plan and confirm the technical validation session for the Sahyadri core banking programme.",
        },
        "conversation_transcript": (
            "Aditi: We need a migration plan that keeps core banking available through the audit window. "
            "Rohan: We can phase the move by workload and keep the reporting stack on the current platform during wave one. "
            "Aditi: That works if the cutover avoids quarter-end. "
            "Rohan: I will share the wave-one schedule and reference architecture by Thursday."
        ),
        "meeting_transcript": (
            "Meera: Thanks for joining the Sahyadri review. "
            "Aditi: The audit committee wants evidence of disaster recovery for the lending platform before the renewal. "
            "Rohan: Our proposed architecture includes cross-region replication and a verified failover runbook. "
            "Meera: We will deliver the wave-one plan by Friday and schedule a technical validation with the infrastructure team next week. "
            "Aditi: Please include the commercial assumptions for the reserved capacity."
        ),
    },
    "chat": {
        "direct": [
            {"sender": "manager", "text": "Rohan, please share the updated Sahyadri renewal schedule before the forecast call."},
            {"sender": "agent", "text": "Meera, the procurement team confirmed the renewal date is 14 days out. I am sending the revised commercial sheet today."},
            {"sender": "manager", "text": "Good. Also confirm the Aster workshop slot for the clinical engineering team."},
            {"sender": "agent", "text": "The workshop is booked for tomorrow at 11 AM. Farah asked for the pilot scope in advance."},
            {"sender": "manager", "text": "Correction: the review is at 3 PM, not 2 PM.", "delete_for_everyone": True},
            {"sender": "manager", "text": "The forecast review is at 3 PM on Friday. Please keep the file updated."},
            {"sender": "agent", "text": "Noted. I will add the workshop notes and the pilot scope after the call."},
        ],
    },
}

# === GROWTH TEAM DATA ===

TEAM_GROWTH: dict[str, Any] = {
    "key": "growth",
    "team": {
        "name": "Growth Accounts",
        "department": "Growth Sales",
        "description": "South India growth accounts across technology, consumer, education and hospitality.",
    },
    "territory": {
        "name": "South India Growth",
        "region": "South India",
        "description": "Chennai, Bengaluru, Kochi and Hyderabad growth accounts.",
    },
    "manager": {
        "email": "manager2@clarity.com",
        "full_name": "Arjun Rao",
        "password": MANAGER_PASSWORD,
        "job_title": "Growth Sales Manager",
        "phone": "+91 98450 33816",
        "hire_date": "2024-08-19",
    },
    "agent": {
        "email": "salesagent2@clarity.com",
        "full_name": "Ananya Iyer",
        "password": AGENT_PASSWORD,
        "job_title": "Account Executive",
        "phone": "+91 99000 51742",
        "hire_date": "2025-09-03",
    },
    "companies": [
        {
            "name": "Chennai Cloudworks",
            "website": "https://www.chennaicloudworks.in",
            "industry": "Information Technology",
            "phone": "+91 44 4855 7120",
            "address": "Olympia Cyberspace, Guindy, Chennai 600032",
        },
        {
            "name": "Nandi Fresh Foods",
            "website": "https://www.nandifreshfoods.in",
            "industry": "Consumer Goods",
            "phone": "+91 80 4712 9035",
            "address": "Peenya Industrial Area, Bengaluru 560058",
        },
        {
            "name": "Kaveri EdTech Labs",
            "website": "https://www.kaveriedtech.in",
            "industry": "Education Technology",
            "phone": "+91 80 4901 6642",
            "address": "Koramangala 5th Block, Bengaluru 560095",
        },
        {
            "name": "Malabar Cove Resorts",
            "website": "https://www.malabarcove.in",
            "industry": "Hospitality",
            "phone": "+91 484 668 2200",
            "address": "Marine Drive, Kochi 682031",
        },
        {
            "name": "Vindhya Retail Ventures",
            "website": "https://www.vindhyaretail.in",
            "industry": "Retail",
            "phone": "+91 40 4855 3180",
            "address": "Hitec City, Hyderabad 500081",
        },
    ],
    "contacts": [
        {
            "company": "Chennai Cloudworks",
            "first_name": "Karthik",
            "last_name": "Subramanian",
            "title": "VP - Technology",
            "email": "karthik.subramanian@chennaicloudworks.in",
            "phone": "+91 98400 71265",
        },
        {
            "company": "Nandi Fresh Foods",
            "first_name": "Divya",
            "last_name": "Nair",
            "title": "Head of Supply Chain Technology",
            "email": "divya.nair@nandifreshfoods.in",
            "phone": "+91 98450 22319",
        },
        {
            "company": "Kaveri EdTech Labs",
            "first_name": "Imran",
            "last_name": "Khan",
            "title": "Director - Learning Platforms",
            "email": "imran.khan@kaveriedtech.in",
            "phone": "+91 99000 48352",
        },
        {
            "company": "Vindhya Retail Ventures",
            "first_name": "Sneha",
            "last_name": "Reddy",
            "title": "Chief Digital Officer",
            "email": "sneha.reddy@vindhyaretail.in",
            "phone": "+91 98490 67120",
        },
        {
            "company": "Malabar Cove Resorts",
            "first_name": "Vikram",
            "last_name": "Menon",
            "title": "General Manager",
            "email": "vikram.menon@malabarcove.in",
            "phone": "+91 98470 55903",
        },
    ],
    "leads": [
        {
            "key": "karthik",
            "first_name": "Karthik",
            "last_name": "Subramanian",
            "email": "karthik.subramanian@chennaicloudworks.in",
            "phone": "+91 98400 71265",
            "source": "SaaS partner",
            "notes": "Evaluating a secure workspace refresh for 260 knowledge workers.",
            "company": "Chennai Cloudworks",
            "contact_email": "karthik.subramanian@chennaicloudworks.in",
            "status": "qualified",
            "duplicate": {
                "first_name": "Karthik",
                "last_name": "Subramanian",
                "email": "karthik.subramanian@chennaicloudworks.in",
                "phone": "+91 98400 71265",
                "source": "Website enquiry",
                "notes": "Second enquiry from the partner summit registration desk.",
                "activity": {
                    "type": "call",
                    "subject": "Partner summit follow-up: workspace refresh",
                    "description": "Confirmed seat count, current productivity suite footprint and rollout constraints.",
                    "due_days": -3,
                    "interaction_days": -3,
                    "outcome": "Confirmed seat count and current productivity suite footprint.",
                    "next_action": "Share the annual billing options and security overview.",
                    "completed": True,
                },
            },
            "convert": {
                "name": "Chennai Cloudworks Secure Workspace Refresh",
                "amount": 4850000,
                "stage": "proposal",
                "probability": 60,
                "expected_close_date": iso(at(days=21)),
                "solution_type": "software_licensing",
                "oem_vendor": "Microsoft",
                "sku_reference": "M365-E5-ANNUAL",
                "license_seats": 260,
                "contract_term_months": 12,
                "renewal_date": iso(at(days=45)),
                "quote_reference": "CLR-QT-2026-0444",
                "gross_margin_percent": 18.5,
            },
        },
        {
            "key": "divya",
            "first_name": "Divya",
            "last_name": "Nair",
            "email": "divya.nair@nandifreshfoods.in",
            "phone": "+91 98450 22319",
            "source": "Trade show",
            "notes": "Strong interest in plant-floor connectivity; security review is next.",
            "company": "Nandi Fresh Foods",
            "status": "qualified",
        },
        {
            "key": "imran",
            "first_name": "Imran",
            "last_name": "Khan",
            "email": "imran.khan@kaveriedtech.in",
            "phone": "+91 99000 48352",
            "source": "Webinar follow-up",
            "notes": "Requested a campus network assessment across three locations.",
            "company": "Kaveri EdTech Labs",
            "status": "contacted",
        },
        {
            "key": "sneha",
            "first_name": "Sneha",
            "last_name": "Reddy",
            "email": "sneha.reddy@vindhyaretail.in",
            "phone": "+91 98490 67120",
            "source": "Inbound campaign",
            "notes": "CDO office evaluating a store modernisation roadmap for FY27.",
            "company": "Vindhya Retail Ventures",
            "status": "new",
        },
        {
            "key": "lakshmi",
            "first_name": "Lakshmi",
            "last_name": "Narayanan",
            "email": "lakshmi.narayanan@maduraitextiles.in",
            "phone": "+91 98430 81526",
            "source": "Cold outreach",
            "notes": "Requested a pause until the new finance controller joins.",
            "company": None,
            "initial_status": "contacted",
            "final_status": "new",
            "status_reason": "Buying committee deferred the evaluation to next quarter.",
        },
        {
            "key": "vikram",
            "first_name": "Vikram",
            "last_name": "Menon",
            "email": "vikram.menon@malabarcove.in",
            "phone": "+91 98470 55903",
            "source": "Hospitality partner",
            "notes": "Initial interest in guest Wi-Fi refresh; capex freeze announced.",
            "company": "Malabar Cove Resorts",
            "initial_status": "contacted",
            "final_status": "lost",
            "status_reason": "Capital expenditure paused for the season.",
        },
    ],
    "opportunities": [
        {
            "name": "Nandi Fresh Foods Plant Floor Connectivity",
            "company": "Nandi Fresh Foods",
            "contact": "divya.nair@nandifreshfoods.in",
            "amount": 7350000,
            "stage": "negotiation",
            "probability": 75,
            "expected_close_date": iso(at(days=15)),
            "source": "Trade show",
            "solution_type": "hardware",
            "oem_vendor": "HPE",
            "sku_reference": "HPE-ARUBA-CX6300-48Y",
            "contract_term_months": 60,
            "renewal_date": iso(at(days=28)),
            "tender_due_date": iso(at(days=11)),
            "gross_margin_percent": 16.0,
        },
        {
            "name": "Kaveri EdTech Labs Managed Campus Network",
            "company": "Kaveri EdTech Labs",
            "contact": "imran.khan@kaveriedtech.in",
            "amount": 11200000,
            "stage": "qualification",
            "probability": 35,
            "expected_close_date": iso(at(days=64)),
            "source": "Government tender",
            "solution_type": "tender",
            "oem_vendor": "Cisco",
            "sku_reference": "CISCO-C9500-48Y4C",
            "license_seats": 480,
            "contract_term_months": 36,
            "renewal_date": iso(at(days=200)),
            "tender_due_date": iso(at(days=5)),
            "quote_reference": "CLR-QT-2026-0449",
            "gross_margin_percent": 8.5,
        },
        {
            "name": "Malabar Cove Resorts Guest Wi-Fi and Firewall",
            "company": "Malabar Cove Resorts",
            "contact": "vikram.menon@malabarcove.in",
            "amount": 2950000,
            "stage": "won",
            "initial_stage": "negotiation",
            "initial_probability": 85,
            "probability": 100,
            "expected_close_date": iso(at(days=-6)),
            "source": "Hospitality partner",
            "solution_type": "amc_support",
            "oem_vendor": "Fortinet",
            "sku_reference": "FORTI-FORTIGATE-201G-3YR",
            "license_seats": 120,
            "contract_term_months": 36,
            "renewal_date": iso(at(days=165)),
            "quote_reference": "CLR-QT-2026-0377",
            "gross_margin_percent": 29.0,
        },
        {
            "name": "Vindhya Retail Ventures Store Modernisation",
            "company": "Vindhya Retail Ventures",
            "contact": "sneha.reddy@vindhyaretail.in",
            "amount": 5200000,
            "stage": "lost",
            "initial_stage": "negotiation",
            "initial_probability": 55,
            "probability": 0,
            "expected_close_date": iso(at(days=-8)),
            "source": "Inbound campaign",
            "solution_type": "professional_services",
            "oem_vendor": "Microsoft",
            "sku_reference": "MS-DYNAMICS-365-RETAIL",
            "license_seats": 45,
            "contract_term_months": 12,
            "quote_reference": "CLR-QT-2026-0359",
            "gross_margin_percent": 15.5,
            "lost_reason": "Project deferred after a leadership change in the retail transformation office.",
        },
    ],
    "activities": [
        {
            "type": "call",
            "subject": "Discovery call: secure workspace refresh",
            "description": "Reviewed the current collaboration stack and mapped the 260-seat rollout to two phases.",
            "lead": "karthik",
            "contact": "karthik.subramanian@chennaicloudworks.in",
            "opportunity": "Chennai Cloudworks Secure Workspace Refresh",
            "company": "Chennai Cloudworks",
            "due_days": -1,
            "interaction_days": -1,
            "follow_up_days": 2,
            "outcome": "VP Technology confirmed 260 knowledge-worker seats and a phased rollout.",
            "pain_points": "Legacy endpoint management and inconsistent email security policies.",
            "objections": "Finance wants a single annual invoice.",
            "budget_signal": "Approved for Q1",
            "decision_maker": "Karthik Subramanian, VP - Technology",
            "next_action": "Send licensing options for annual billing.",
            "completed": True,
        },
        {
            "type": "meeting",
            "subject": "Plant-floor connectivity walkthrough",
            "description": "Walked through network segmentation for the packing lines and the dispatch scanning stations.",
            "lead": "divya",
            "contact": "divya.nair@nandifreshfoods.in",
            "opportunity": "Nandi Fresh Foods Plant Floor Connectivity",
            "company": "Nandi Fresh Foods",
            "due_days": 2,
            "interaction_days": -2,
            "follow_up_days": 4,
            "outcome": "Walked through network segmentation for three production lines.",
            "pain_points": "Intermittent Wi-Fi on packing lines delays dispatch updates.",
            "objections": "Maintenance window is limited to Sunday nights.",
            "budget_signal": "Operational budget available",
            "decision_maker": "Divya Nair, Head of Supply Chain Technology",
            "next_action": "Prepare site survey checklist and request the quote reference.",
            "completed": False,
        },
        {
            "type": "email",
            "subject": "Site survey checklist for Kaveri campuses",
            "description": "Sent the campus assessment checklist and requested floor plans for the three locations.",
            "lead": "imran",
            "contact": "imran.khan@kaveriedtech.in",
            "opportunity": "Kaveri EdTech Labs Managed Campus Network",
            "company": "Kaveri EdTech Labs",
            "due_days": -1,
            "interaction_days": -1,
            "follow_up_days": 2,
            "outcome": "Sent the campus assessment checklist and requested floor plans.",
            "pain_points": "Three campuses with separate network management contracts.",
            "objections": "Tender committee needs compliance evidence for each campus.",
            "budget_signal": "Tender budget published",
            "decision_maker": "Imran Khan, Director - Learning Platforms",
            "next_action": "File the compliance matrix before the tender deadline.",
            "completed": True,
        },
        {
            "type": "whatsapp",
            "subject": "Shared resort Wi-Fi cutover timeline",
            "description": "Shared the cutover timeline and confirmed the maintenance window with the resort engineering team.",
            "contact": "vikram.menon@malabarcove.in",
            "opportunity": "Malabar Cove Resorts Guest Wi-Fi and Firewall",
            "company": "Malabar Cove Resorts",
            "due_days": -3,
            "interaction_days": -3,
            "follow_up_days": 2,
            "outcome": "Shared the cutover timeline and confirmed the overnight maintenance window.",
            "next_action": "Send the handover checklist to the resort IT coordinator.",
            "completed": True,
        },
        {
            "type": "task",
            "subject": "Prepare compliance matrix for Kaveri tender",
            "description": "Complete annexure B and gather the signed compliance pages from the delivery lead.",
            "lead": "imran",
            "contact": "imran.khan@kaveriedtech.in",
            "opportunity": "Kaveri EdTech Labs Managed Campus Network",
            "company": "Kaveri EdTech Labs",
            "due_days": 1,
            "interaction_days": -0.5,
            "next_action": "Complete annexure B and upload the signed pages.",
            "completed": False,
        },
        {
            "type": "task",
            "subject": "Confirm store modernisation discovery date",
            "description": "Call Sneha to confirm the store discovery workshop date and the participating regional leads.",
            "lead": "sneha",
            "contact": "sneha.reddy@vindhyaretail.in",
            "company": "Vindhya Retail Ventures",
            "due_days": -2,
            "interaction_days": -2,
            "next_action": "Call Sneha to confirm the store discovery workshop date.",
            "completed": False,
        },
        {
            "type": "follow_up",
            "subject": "Follow up on Nandi Fresh quote reference",
            "description": "Request the pending quote reference from the commercial desk and update the risk notes.",
            "lead": "divya",
            "contact": "divya.nair@nandifreshfoods.in",
            "opportunity": "Nandi Fresh Foods Plant Floor Connectivity",
            "company": "Nandi Fresh Foods",
            "due_days": 2,
            "interaction_days": -0.5,
            "follow_up_days": 2,
            "next_action": "Request the pending quote reference from the commercial desk.",
            "completed": False,
        },
        {
            "type": "note",
            "subject": "Account plan: Kaveri EdTech tender",
            "description": "Tender evaluation weights compliance evidence heavily. Coordinate with the managed services delivery lead before submitting annexure B.",
            "contact": "imran.khan@kaveriedtech.in",
            "opportunity": "Kaveri EdTech Labs Managed Campus Network",
            "company": "Kaveri EdTech Labs",
            "visibility": "private",
            "due_days": -1,
            "interaction_days": -1,
            "next_action": "Confirm the delivery lead's sign-off slot.",
            "completed": False,
        },
        {
            "type": "attachment",
            "subject": "Campus network assessment: Kaveri EdTech Labs",
            "description": "Assessment findings and site survey checklist for the three campuses.",
            "contact": "imran.khan@kaveriedtech.in",
            "opportunity": "Kaveri EdTech Labs Managed Campus Network",
            "company": "Kaveri EdTech Labs",
            "due_days": 4,
            "interaction_days": -1,
            "completed": True,
        },
    ],
    "manager_private_note": {
        "type": "note",
        "subject": "Manager note: Growth Accounts weekly focus",
        "description": "The Nandi Fresh quote reference is the main blocker this week. Keep the Kaveri tender compliance pack on track and review the Vindhya store modernisation deferral.",
        "company": "Nandi Fresh Foods",
        "visibility": "private",
        "due_days": 1,
        "interaction_days": -0.25,
        "next_action": "Review the tender compliance pack with the delivery lead.",
        "completed": False,
    },
    "reminder": {
        "subject": "Reminder: confirm Kaveri tender submission pack",
        "message": "Verify that the signed compliance pages are included before the tender deadline.",
        "due_days": 1,
        "lead": "imran",
        "opportunity": "Kaveri EdTech Labs Managed Campus Network",
    },
    "attachments": {
        "activity_subject": "Campus network assessment: Kaveri EdTech Labs",
        "files": [
            {
                "kind": "pdf",
                "filename": "Kaveri-Campus-Network-Assessment.pdf",
                "content_type": "application/pdf",
                "title": "Kaveri EdTech Labs - Campus Network Assessment",
                "lines": [
                    "Prepared for: Kaveri EdTech Labs",
                    "Prepared by: Clarity CRM Growth Accounts",
                    "Scope: Managed campus network across Bengaluru, Mysuru and Mangaluru",
                    "Access layer: 480 user ports across three campuses",
                    "Tender deadline: " + at(days=5).strftime("%d %b %Y"),
                    "Commercial reference: CLR-QT-2026-0449",
                    "Next milestone: Compliance matrix and site survey sign-off",
                ],
            },
            {
                "kind": "csv",
                "filename": "Kaveri-Site-Survey-Checklist.csv",
                "content_type": "text/csv",
                "rows": [
                    ["Campus", "Floor", "Access Points", "Uplink", "Survey Window"],
                    ["Bengaluru Main", "Ground to Fourth", 42, "10 Gbps fibre", "Monday morning"],
                    ["Mysuru Learning Centre", "Ground and First", 24, "1 Gbps fibre", "Tuesday morning"],
                    ["Mangaluru Studio", "Second Floor", 18, "1 Gbps fibre", "Wednesday afternoon"],
                ],
            },
        ],
        "temporary": {
            "filename": "Tender-Compliance-Notes-Draft.txt",
            "content_type": "text/plain",
            "text": "Draft notes for annexure B sign-off and campus compliance evidence.\n",
        },
    },
    "ai": {
        "search_query": "Kaveri",
        "lead": "divya",
        "opportunity": "Nandi Fresh Foods Plant Floor Connectivity",
        "email_draft": {
            "recipient_name": "Divya Nair",
            "purpose": "Share the plant-floor site survey checklist and request the pending quote reference for the Nandi Fresh connectivity programme.",
        },
        "conversation_transcript": (
            "Divya: The packing lines lose connectivity whenever the dispatch scanners come online. "
            "Ananya: We can segment the plant floor network and prioritise the packing line access points. "
            "Divya: We need the work completed on Sunday nights and the quote reference for our finance team. "
            "Ananya: I will share the site survey checklist today and follow up on the quote reference tomorrow."
        ),
        "meeting_transcript": (
            "Arjun: Thanks for walking us through the Nandi Fresh plant-floor requirements. "
            "Divya: The packing lines and cold storage scanners need reliable coverage without disrupting Sunday dispatch. "
            "Ananya: We will schedule the site survey for next week and propose a segmented network for the three production lines. "
            "Divya: Please include the quote reference so our finance team can open the purchase request. "
            "Arjun: We will confirm the survey window and compliance details by Thursday."
        ),
    },
    "chat": {
        "direct": [
            {"sender": "manager", "text": "Ananya, do we have the quote reference for Nandi Fresh yet?"},
            {"sender": "agent", "text": "Not yet, Arjun. The commercial desk is finalising it and I have flagged it in the risk notes."},
            {"sender": "manager", "text": "Let us also check the Kaveri tender checklist before tomorrow's submission review."},
            {"sender": "agent", "text": "The compliance matrix is almost ready. I need the signed annexure from the delivery lead."},
            {"sender": "manager", "text": "I will follow up with the delivery lead this evening."},
            {"sender": "agent", "text": "Thank you. I will update the site survey notes once the annexure is signed."},
        ],
    },
}

GROUP_CHAT: dict[str, Any] = {
    "name": "Q4 Renewals and Tenders Desk",
    "messages": [
        {
            "sender": "manager",
            "team": "enterprise",
            "text": "Team, please confirm the renewal dates for Sahyadri and Aster before the Friday forecast review.",
        },
        {
            "sender": "manager",
            "team": "growth",
            "text": "Chennai Cloudworks and Nandi Fresh are on track. The Nandi Fresh quote reference is still pending.",
        },
        {
            "sender": "agent",
            "team": "enterprise",
            "text": "Sahyadri renewal is 14 days out and the commercial sheet is with procurement.",
        },
        {
            "sender": "agent",
            "team": "growth",
            "text": "Kaveri EdTech tender closes in five days; I will send the compliance matrix today.",
        },
        {
            "sender": "manager",
            "team": "enterprise",
            "text": "Thanks. Let us keep the risk notes updated in the pipeline.",
        },
    ],
}

TEAM_BLUEPRINTS = [TEAM_ENTERPRISE, TEAM_GROWTH]

# === SEEDING ENGINE ===


def find_admin_user(super_client: Client, email: str) -> dict[str, Any] | None:
    rows = super_client.get("/admin/users", {"search": email, "limit": 50})
    target = email.strip().lower()
    for row in rows:
        if (row.get("email") or "").strip().lower() == target:
            return row
    return None


def ensure_territory(super_client: Client, spec: dict[str, Any]) -> dict[str, Any]:
    territories = super_client.get("/admin/territories")
    existing = next((item for item in territories if item["name"] == spec["name"]), None)
    if existing:
        return existing
    created = super_client.post(
        "/admin/territories",
        {"name": spec["name"], "region": spec.get("region"), "description": spec.get("description")},
    )
    log(f"created territory: {spec['name']}")
    return created


def ensure_team(super_client: Client, spec: dict[str, Any], manager_id: int) -> dict[str, Any]:
    teams = super_client.get("/admin/teams")
    existing = next((item for item in teams if item["name"] == spec["name"]), None)
    payload = {
        "department": spec.get("department"),
        "description": spec.get("description"),
        "manager_id": manager_id,
    }
    if existing:
        updated = super_client.patch(
            f"/admin/teams/{existing['id']}",
            {**payload, "department": spec.get("department"), "description": spec.get("description"), "is_active": True},
        )
        return updated
    created = super_client.post("/admin/teams", {"name": spec["name"], **payload})
    log(f"created team: {spec['name']}")
    return created


def ensure_seeded_user(
    super_client: Client,
    spec: dict[str, Any],
    *,
    role: str,
    team_id: int | None = None,
    manager_id: int | None = None,
    territory_id: int | None = None,
) -> tuple[dict[str, Any], bool]:
    existing = find_admin_user(super_client, spec["email"])
    payload: dict[str, Any] = {
        "full_name": spec["full_name"],
        "role": role,
        "job_title": spec.get("job_title"),
        "phone": spec.get("phone"),
        "is_active": True,
    }
    if spec.get("hire_date"):
        payload["hire_date"] = spec["hire_date"]
    if team_id is not None:
        payload["team_id"] = team_id
    if manager_id is not None:
        payload["manager_id"] = manager_id
    if territory_id is not None:
        payload["territory_id"] = territory_id

    if existing:
        user = super_client.patch(f"/admin/users/{existing['id']}", payload)
        super_client.post(f"/admin/users/{existing['id']}/reset-password", {"new_password": spec["password"]})
        return user, False

    created = super_client.post(
        "/admin/users",
        {
            "email": spec["email"],
            "password": spec["password"],
            **payload,
        },
    )
    log(f"created account: {spec['email']} ({role})")
    return created, True


def provision_workspace(super_client: Client) -> list[dict[str, Any]]:
    contexts: list[dict[str, Any]] = []
    for spec in TEAM_BLUEPRINTS:
        territory = ensure_territory(super_client, spec["territory"])
        manager, _ = ensure_seeded_user(super_client, spec["manager"], role="admin")
        team = ensure_team(super_client, spec["team"], manager["id"])
        manager = super_client.patch(
            f"/admin/users/{manager['id']}",
            {
                "full_name": spec["manager"]["full_name"],
                "role": "admin",
                "job_title": spec["manager"].get("job_title"),
                "phone": spec["manager"].get("phone"),
                "hire_date": spec["manager"].get("hire_date"),
                "team_id": team["id"],
                "territory_id": territory["id"],
                "is_active": True,
            },
        )
        agent, _ = ensure_seeded_user(
            super_client,
            spec["agent"],
            role="sales_representative",
            team_id=team["id"],
            manager_id=manager["id"],
            territory_id=territory["id"],
        )
        contexts.append(
            {
                "blueprint": spec,
                "territory": territory,
                "team": team,
                "manager": manager,
                "agent": agent,
            }
        )
        log(
            f"team ready: {team['name']} (manager {manager['email']}, agent {agent['email']})"
        )
    return contexts


def attach_sessions(contexts: list[dict[str, Any]]) -> None:
    for context in contexts:
        manager = context["manager"]
        agent = context["agent"]
        manager_client, manager_user = login(manager["email"], context["blueprint"]["manager"]["password"])
        agent_client, agent_user = login(agent["email"], context["blueprint"]["agent"]["password"])
        context["manager_client"] = manager_client
        context["agent_client"] = agent_client
        context["manager"] = manager_user
        context["agent"] = agent_user
        context["manager_user"] = manager_user
        context["agent_user"] = agent_user
        log(f"authenticated manager and agent for {context['blueprint']['team']['name']}")


def build_attachment_file(spec: dict[str, Any]) -> bytes:
    kind = spec["kind"]
    if kind == "pdf":
        return make_pdf(spec["title"], spec["lines"])
    if kind == "xlsx":
        return make_xlsx(spec["sheet"], spec["rows"])
    if kind == "csv":
        return make_csv(spec["rows"])
    raise RuntimeError(f"Unsupported attachment kind: {kind}")


def attachment_matches(kind: str, existing: bytes, expected: bytes) -> bool:
    """Compare an uploaded file with what the blueprint currently generates."""
    if kind != "xlsx":
        return existing == expected
    try:
        with zipfile.ZipFile(io.BytesIO(existing)) as old_zip, zipfile.ZipFile(
            io.BytesIO(expected)
        ) as new_zip:
            if set(old_zip.namelist()) != set(new_zip.namelist()):
                return False
            return all(
                old_zip.read(name) == new_zip.read(name)
                for name in new_zip.namelist()
            )
    except zipfile.BadZipFile:
        return False


def opportunity_value_matches(field: str, current: Any, desired: Any) -> bool:
    if field in {"expected_close_date", "renewal_date", "tender_due_date"}:
        current_dt = parse_dt(current) if isinstance(current, str) else None
        desired_dt = parse_dt(desired) if isinstance(desired, str) else None
        if current_dt is None or desired_dt is None:
            return current_dt is desired_dt
        return current_dt.date() == desired_dt.date()
    if field in {"amount", "gross_margin_percent"}:
        if current is None or desired is None:
            return current is desired
        return Decimal(str(current)) == Decimal(str(desired))
    if field == "quote_reference":
        return (current or None) == (desired or None)
    return current == desired


def reconcile_opportunity(
    manager_client: Client,
    opportunity: dict[str, Any],
    spec: dict[str, Any],
    team_name: str,
) -> dict[str, Any]:
    fields = (
        "amount",
        "expected_close_date",
        "source",
        "solution_type",
        "oem_vendor",
        "sku_reference",
        "license_seats",
        "contract_term_months",
        "renewal_date",
        "tender_due_date",
        "gross_margin_percent",
    )
    updates: dict[str, Any] = {}
    for field in fields:
        desired = spec.get(field)
        if desired is None:
            continue
        if not opportunity_value_matches(field, opportunity.get(field), desired):
            updates[field] = desired
    desired_quote = spec.get("quote_reference")
    if not opportunity_value_matches(
        "quote_reference", opportunity.get("quote_reference"), desired_quote
    ):
        updates["quote_reference"] = desired_quote
    if not updates:
        return opportunity
    updated = manager_client.patch(
        f"/opportunities/{opportunity['id']}", updates
    )
    log(
        f"{team_name}: updated opportunity {opportunity['id']} fields "
        f"({', '.join(sorted(updates))})"
    )
    return updated


# === TEAM CONTENT SEEDING ===


def ensure_activity(
    client: Client,
    existing: dict[str, dict[str, Any]],
    spec: dict[str, Any],
    maps: dict[str, dict[str, Any]],
    *,
    owner_id: int | None = None,
) -> dict[str, Any]:
    subject = spec["subject"]
    item = existing.get(subject)
    if "lead_id" in spec:
        lead_id = spec.get("lead_id")
    else:
        lead_id = maps["leads"].get(spec.get("lead"))
    link_fields: dict[str, Any] = {
        "lead_id": lead_id,
        "contact_id": maps["contacts"].get(spec.get("contact")),
        "opportunity_id": maps["opportunities"].get(spec.get("opportunity")),
        "company_id": maps["companies"].get(spec.get("company")),
    }
    if item is None:
        payload: dict[str, Any] = {
            "type": spec["type"],
            "subject": subject,
            "description": spec.get("description"),
            "due_at": iso(at(days=spec["due_days"])) if spec.get("due_days") is not None else None,
            **link_fields,
            "visibility": spec.get("visibility", "shared"),
            "outcome": spec.get("outcome"),
            "pain_points": spec.get("pain_points"),
            "objections": spec.get("objections"),
            "budget_signal": spec.get("budget_signal"),
            "decision_maker": spec.get("decision_maker"),
            "next_action": spec.get("next_action"),
            "follow_up_at": iso(at(days=spec["follow_up_days"])) if spec.get("follow_up_days") is not None else None,
            "interaction_at": iso(at(days=spec.get("interaction_days", -0.5)))
            if spec.get("interaction_days") is not None
            else None,
        }
        if owner_id is not None:
            payload["owner_id"] = owner_id
        payload = {key: value for key, value in payload.items() if value is not None}
        item = client.post("/activities", payload)
        existing[subject] = item
        log(f"created activity: {subject}")
    else:
        relinks = {
            key: value
            for key, value in link_fields.items()
            if value is not None and item.get(key) != value
        }
        if relinks:
            item = client.patch(f"/activities/{item['id']}", relinks)
            existing[subject] = item
            log(f"relinked activity: {subject} ({', '.join(sorted(relinks))})")
    if spec.get("completed") and not item.get("is_completed"):
        item = client.patch(f"/activities/{item['id']}", {"is_completed": True})
        existing[subject] = item
    return item


def seed_team_content(context: dict[str, Any]) -> dict[str, Any]:
    blueprint = context["blueprint"]
    team_name = blueprint["team"]["name"]
    manager_client: Client = context["manager_client"]
    agent_client: Client = context["agent_client"]
    agent_id: int = context["agent"]["id"]
    manager_id: int = context["manager"]["id"]

    company_map: dict[str, dict[str, Any]] = {}
    existing_companies = {
        item["name"]: item for item in manager_client.get("/companies", {"limit": 100})
    }
    for spec in blueprint["companies"]:
        company = existing_companies.get(spec["name"])
        if company is None:
            company = manager_client.post("/companies", spec)
            existing_companies[spec["name"]] = company
            log(f"{team_name}: created company {spec['name']}")
        company_map[spec["name"]] = company

    contact_map: dict[str, dict[str, Any]] = {}
    for spec in blueprint["contacts"]:
        rows = manager_client.get("/contacts", {"search": spec["email"], "limit": 100})
        contact = next(
            (
                row
                for row in rows
                if (row.get("email") or "").strip().lower() == spec["email"].lower()
            ),
            None,
        )
        payload = {
            "first_name": spec["first_name"],
            "last_name": spec["last_name"],
            "email": spec["email"],
            "phone": spec.get("phone"),
            "title": spec.get("title"),
            "company_id": company_map[spec["company"]]["id"],
            "owner_id": agent_id,
        }
        if contact is None:
            contact = manager_client.post("/contacts", payload)
            log(f"{team_name}: created contact {spec['first_name']} {spec['last_name']}")
        elif contact.get("owner_id") != agent_id:
            contact = manager_client.patch(f"/contacts/{contact['id']}", {"owner_id": agent_id})
        contact_map[spec["email"]] = contact

    activities_by_agent = {
        item["subject"]: item
        for item in agent_client.get("/activities", {"limit": 200})
    }
    activities_by_manager = {
        item["subject"]: item
        for item in manager_client.get("/activities", {"limit": 200})
    }

    # --- Leads, duplicate checks/merges, status reversals and conversion ---
    lead_ids: dict[str, int] = {}
    converted_opportunities: dict[str, dict[str, Any]] = {}

    for spec in blueprint["leads"]:
        email = spec["email"].strip().lower()
        rows = manager_client.get("/leads", {"search": email, "limit": 100})
        candidates = [row for row in rows if (row.get("email") or "").strip().lower() == email]
        notes_prefix = spec["notes"]
        lead = next(
            (
                row
                for row in candidates
                if (row.get("notes") or "").startswith(notes_prefix)
            ),
            None,
        )
        created = False
        if lead is None:
            lead_payload: dict[str, Any] = {
                "first_name": spec["first_name"],
                "last_name": spec["last_name"],
                "email": spec["email"],
                "phone": spec.get("phone"),
                "source": spec.get("source"),
                "notes": spec["notes"],
                "company_id": company_map[spec["company"]]["id"] if spec.get("company") else None,
            }
            if not spec.get("manager_owned_then_assigned"):
                lead_payload["owner_id"] = agent_id
            lead = manager_client.post("/leads", lead_payload)
            created = True
            log(f"{team_name}: created lead {spec['first_name']} {spec['last_name']}")

        if spec.get("manager_owned_then_assigned") and lead.get("owner_id") != agent_id:
            manager_client.post(
                "/admin/assignments",
                {"entity_type": "lead", "entity_id": lead["id"], "owner_id": agent_id},
            )
            lead = manager_client.get(f"/leads/{lead['id']}")
            log(f"{team_name}: assigned lead {lead['id']} to {context['agent']['full_name']}")

        if "convert" in spec:
            convert_spec = spec["convert"]
            if lead.get("status") != "converted":
                target_status = spec.get("status")
                if target_status and lead.get("status") == "new":
                    lead = manager_client.patch(
                        f"/leads/{lead['id']}", {"status": target_status}
                    )
                duplicate_spec = spec.get("duplicate")
                if duplicate_spec:
                    duplicate_notes = duplicate_spec["notes"]
                    if duplicate_notes not in (lead.get("notes") or ""):
                        rows = manager_client.get("/leads", {"search": email, "limit": 100})
                        duplicate = next(
                            (
                                row
                                for row in rows
                                if (row.get("email") or "").strip().lower() == email
                                and (row.get("notes") or "").startswith(duplicate_notes)
                                and row["id"] != lead["id"]
                            ),
                            None,
                        )
                        if duplicate is None:
                            duplicate = manager_client.post(
                                "/leads",
                                {
                                    "first_name": duplicate_spec["first_name"],
                                    "last_name": duplicate_spec["last_name"],
                                    "email": duplicate_spec["email"],
                                    "phone": duplicate_spec.get("phone"),
                                    "source": duplicate_spec.get("source"),
                                    "notes": duplicate_notes,
                                    "company_id": company_map[spec["company"]]["id"]
                                    if spec.get("company")
                                    else None,
                                    "owner_id": agent_id,
                                },
                            )
                            log(f"{team_name}: created duplicate lead candidate {duplicate['id']}")
                        if duplicate_spec.get("activity"):
                            duplicate_activity = dict(duplicate_spec["activity"])
                            duplicate_activity["lead_id"] = duplicate["id"]
                            ensure_activity(
                                agent_client,
                                activities_by_agent,
                                duplicate_activity,
                                {
                                    "leads": lead_ids,
                                    "contacts": {key: value["id"] for key, value in contact_map.items()},
                                    "opportunities": {},
                                    "companies": {key: value["id"] for key, value in company_map.items()},
                                },
                            )
                        duplicate_check = agent_client.get(
                            f"/leads/{lead['id']}/duplicates"
                        )
                        duplicate_ids = {item["id"] for item in duplicate_check["items"]}
                        if duplicate["id"] not in duplicate_ids:
                            raise RuntimeError(
                                f"{team_name}: duplicate detector did not find lead {duplicate['id']}"
                            )
                        merge_result = agent_client.post(
                            f"/leads/{lead['id']}/merge",
                            {"duplicate_ids": [duplicate["id"]]},
                        )
                        lead = merge_result.get("target") or manager_client.get(
                            f"/leads/{lead['id']}"
                        )
                        log(
                            f"{team_name}: merged duplicate {duplicate['id']} into lead {lead['id']} "
                            f"(moved {merge_result.get('moved_activity_count', 0)} activities)"
                        )
                converted = agent_client.post(
                    f"/leads/{lead['id']}/convert", convert_spec
                )
                lead = converted["lead"]
                opportunity = converted["opportunity"]
            else:
                opportunities = manager_client.get("/opportunities", {"limit": 100})
                opportunity = next(
                    (
                        item
                        for item in opportunities
                        if item["name"] == convert_spec["name"]
                    ),
                    None,
                )
                if opportunity is None:
                    raise RuntimeError(
                        f"{team_name}: converted lead {lead['id']} has no matching opportunity"
                    )
            contact = contact_map.get(spec.get("contact_email") or "")
            if contact and opportunity.get("contact_id") != contact["id"]:
                opportunity = manager_client.patch(
                    f"/opportunities/{opportunity['id']}",
                    {"contact_id": contact["id"]},
                )
            converted_opportunities[opportunity["name"]] = opportunity
            lead_ids[spec["key"]] = lead["id"]
            log(
                f"{team_name}: lead {lead['id']} ({spec['email']}) is converted to "
                f"opportunity {opportunity['id']}"
            )
            continue

        if "initial_status" in spec:
            initial_status = spec["initial_status"]
            final_status = spec["final_status"]
            reason = spec.get("status_reason")
            current_status = lead.get("status")
            if created:
                if initial_status != "new" and current_status == "new":
                    lead = manager_client.patch(
                        f"/leads/{lead['id']}", {"status": initial_status}
                    )
                    current_status = lead.get("status")
                if final_status != initial_status:
                    lead = manager_client.patch(
                        f"/leads/{lead['id']}",
                        {"status": final_status, "status_reason": reason},
                    )
                    log(
                        f"{team_name}: reversed lead {lead['id']} status "
                        f"{initial_status} -> {final_status} with a recorded reason"
                    )
            elif current_status == initial_status and final_status != initial_status:
                lead = manager_client.patch(
                    f"/leads/{lead['id']}",
                    {"status": final_status, "status_reason": reason},
                )
                log(
                    f"{team_name}: reversed lead {lead['id']} status "
                    f"{initial_status} -> {final_status} with a recorded reason"
                )
            lead_ids[spec["key"]] = lead["id"]
            continue

        target_status = spec.get("status", "new")
        if created:
            if target_status != "new":
                lead = manager_client.patch(
                    f"/leads/{lead['id']}", {"status": target_status}
                )
        elif lead.get("status") == "new" and target_status != "new":
            lead = manager_client.patch(
                f"/leads/{lead['id']}", {"status": target_status}
            )
        lead_ids[spec["key"]] = lead["id"]

    # --- Opportunities across every stage, including won/lost transitions ---
    opportunity_map: dict[str, dict[str, Any]] = dict(converted_opportunities)
    existing_opportunities = {
        item["name"]: item
        for item in manager_client.get("/opportunities", {"limit": 100})
    }
    existing_opportunities.update(converted_opportunities)
    for spec in blueprint["opportunities"]:
        name = spec["name"]
        opportunity = existing_opportunities.get(name)
        if opportunity is None:
            initial_stage = spec.get("initial_stage", spec["stage"])
            initial_probability = spec.get("initial_probability", spec["probability"])
            payload = {
                "name": name,
                "amount": spec.get("amount"),
                "stage": initial_stage,
                "probability": initial_probability,
                "expected_close_date": spec.get("expected_close_date"),
                "source": spec.get("source"),
                "solution_type": spec.get("solution_type"),
                "oem_vendor": spec.get("oem_vendor"),
                "sku_reference": spec.get("sku_reference"),
                "license_seats": spec.get("license_seats"),
                "contract_term_months": spec.get("contract_term_months"),
                "renewal_date": spec.get("renewal_date"),
                "tender_due_date": spec.get("tender_due_date"),
                "quote_reference": spec.get("quote_reference"),
                "gross_margin_percent": spec.get("gross_margin_percent"),
                "company_id": company_map[spec["company"]]["id"],
                "contact_id": contact_map[spec["contact"]]["id"],
                "owner_id": agent_id,
            }
            payload = {key: value for key, value in payload.items() if value is not None}
            opportunity = manager_client.post("/opportunities", payload)
            log(f"{team_name}: created opportunity {name}")
        initial_stage = spec.get("initial_stage")
        final_stage = spec["stage"]
        if (
            initial_stage
            and initial_stage != final_stage
            and opportunity.get("stage") == initial_stage
        ):
            stage_payload: dict[str, Any] = {
                "stage": final_stage,
                "probability": spec.get("probability", opportunity.get("probability", 0)),
            }
            if final_stage == "lost":
                stage_payload["lost_reason"] = spec.get("lost_reason")
            opportunity = manager_client.patch(
                f"/opportunities/{opportunity['id']}", stage_payload
            )
            log(f"{team_name}: moved opportunity {opportunity['id']} to {final_stage}")
        opportunity_map[name] = opportunity

    converted_specs = [
        lead["convert"] for lead in blueprint["leads"] if "convert" in lead
    ]
    for spec in [*blueprint["opportunities"], *converted_specs]:
        name = spec["name"]
        opportunity = opportunity_map.get(name)
        if opportunity is None:
            raise RuntimeError(f"{team_name}: opportunity {name} is missing before reconciliation")
        opportunity = reconcile_opportunity(
            manager_client, opportunity, spec, team_name
        )
        opportunity_map[name] = opportunity

    # --- Activities, private/shared notes and reminder creation ---
    maps = {
        "leads": lead_ids,
        "contacts": {key: value["id"] for key, value in contact_map.items()},
        "opportunities": {key: value["id"] for key, value in opportunity_map.items()},
        "companies": {key: value["id"] for key, value in company_map.items()},
    }
    for spec in blueprint["activities"]:
        ensure_activity(agent_client, activities_by_agent, spec, maps)
    manager_note = ensure_activity(
        manager_client, activities_by_manager, blueprint["manager_private_note"], maps
    )
    if not manager_note:
        raise RuntimeError(f"{team_name}: manager private note was not created")

    manager_visible = {
        item["subject"]
        for item in manager_client.get("/activities", {"limit": 200})
    }
    for spec in blueprint["activities"]:
        if spec.get("visibility") == "private" and spec["subject"] in manager_visible:
            raise RuntimeError(
                f"{team_name}: private agent note leaked into the manager activity list"
            )
    agent_visible = {
        item["subject"]
        for item in agent_client.get("/activities", {"limit": 200})
    }
    if blueprint["manager_private_note"]["subject"] in agent_visible:
        raise RuntimeError(
            f"{team_name}: manager private note leaked into the agent activity list"
        )

    reminder_spec = blueprint["reminder"]
    if reminder_spec["subject"] not in activities_by_agent:
        reminder_payload = {
            "subject": reminder_spec["subject"],
            "message": reminder_spec["message"],
            "due_at": iso(at(days=reminder_spec["due_days"])),
            "lead_id": lead_ids.get(reminder_spec.get("lead")),
            "opportunity_id": opportunity_map.get(reminder_spec.get("opportunity"), {}).get("id"),
        }
        reminder_payload = {key: value for key, value in reminder_payload.items() if value is not None}
        reminder_result = agent_client.post("/notifications/reminders", reminder_payload)
        log(
            f"{team_name}: created shared reminder activity {reminder_result['activity_id']} "
            f"for owner {reminder_result['owner_id']}"
        )

    # --- Attachments: upload, list, download and delete ---
    attachment_spec = blueprint["attachments"]
    activity = activities_by_agent.get(attachment_spec["activity_subject"])
    if activity is None:
        raise RuntimeError(f"{team_name}: attachment activity is missing")
    existing_attachments = agent_client.get(f"/activities/{activity['id']}/attachments")
    existing_names = {item["original_name"]: item for item in existing_attachments}
    kept_attachments: list[dict[str, Any]] = []
    new_uploads = 0
    for file_spec in attachment_spec["files"]:
        filename = file_spec["filename"]
        attachment = existing_names.get(filename)
        content = build_attachment_file(file_spec)
        if attachment is not None:
            try:
                uploaded = agent_client.download(
                    f"/activities/attachments/{attachment['id']}/download"
                )
            except ApiError as error:
                if error.status_code != 404:
                    raise
                uploaded = None
                log(f"{team_name}: stored file for attachment {filename} is missing")
            if uploaded is not None and attachment_matches(
                file_spec["kind"], uploaded, content
            ):
                kept_attachments.append(attachment)
                continue
            agent_client.delete(
                f"/activities/attachments/{attachment['id']}", allow_status=(404,)
            )
            existing_names.pop(filename, None)
            log(f"{team_name}: removed outdated attachment {filename}")
        attachment = agent_client.upload(
            f"/activities/{activity['id']}/attachments",
            filename,
            content,
            file_spec["content_type"],
        )
        existing_names[attachment["original_name"]] = attachment
        new_uploads += 1
        log(f"{team_name}: uploaded attachment {filename}")
        kept_attachments.append(attachment)
    if kept_attachments:
        sample = kept_attachments[0]
        downloaded = agent_client.download(
            f"/activities/attachments/{sample['id']}/download"
        )
        if len(downloaded) != sample["size_bytes"] or not downloaded:
            raise RuntimeError(f"{team_name}: attachment download size check failed")
        if sample["original_name"].lower().endswith(".pdf") and not downloaded.startswith(b"%PDF"):
            raise RuntimeError(f"{team_name}: downloaded PDF did not have a PDF header")
        log(
            f"{team_name}: verified attachment download "
            f"{sample['original_name']} ({len(downloaded)} bytes)"
        )
    if new_uploads:
        temporary = attachment_spec["temporary"]
        temp_bytes = temporary["text"].encode("utf-8")
        temp_attachment = agent_client.upload(
            f"/activities/{activity['id']}/attachments",
            temporary["filename"],
            temp_bytes,
            temporary["content_type"],
        )
        checked = agent_client.download(
            f"/activities/attachments/{temp_attachment['id']}/download"
        )
        if checked != temp_bytes:
            raise RuntimeError(f"{team_name}: temporary attachment download mismatch")
        agent_client.delete(f"/activities/attachments/{temp_attachment['id']}")
        log(
            f"{team_name}: uploaded, downloaded and deleted temporary attachment "
            f"{temporary['filename']}"
        )

    return {
        "companies": company_map,
        "contacts": contact_map,
        "leads": lead_ids,
        "opportunities": opportunity_map,
        "activities": activities_by_agent,
    }


# === TEAM FEATURES ===


def seed_team_features(
    context: dict[str, Any],
    seeded: dict[str, Any],
    *,
    run_scan_and_digest: bool = False,
) -> None:
    blueprint = context["blueprint"]
    team_name = blueprint["team"]["name"]
    manager_client: Client = context["manager_client"]
    agent_client: Client = context["agent_client"]
    agent_id: int = context["agent"]["id"]
    manager_id: int = context["manager"]["id"]
    ai_spec = blueprint["ai"]

    # Lead export and visibility checks.
    leads_list = agent_client.get("/leads", {"limit": 100})
    status_counts: dict[str, int] = {}
    for lead in leads_list:
        status_counts[lead["status"]] = status_counts.get(lead["status"], 0) + 1
    log(f"{team_name}: agent lead status counts {status_counts}")
    exported = agent_client.download("/leads/export")
    if b"First name" not in exported or b"Status" not in exported:
        raise RuntimeError(f"{team_name}: lead export did not include the expected header")
    log(f"{team_name}: verified lead export CSV ({len(exported)} bytes)")

    opportunities = agent_client.get("/opportunities", {"limit": 100})
    stage_counts: dict[str, int] = {}
    for opportunity in opportunities:
        stage_counts[opportunity["stage"]] = stage_counts.get(opportunity["stage"], 0) + 1
    log(f"{team_name}: agent opportunity stage counts {stage_counts}")

    renewals = manager_client.get("/opportunities/renewals", {"days": 180})
    log(f"{team_name}: pipeline calendar returned {len(renewals)} renewal/tender entries")

    # Notifications: read/list counts, preferences, due reminders.
    notifications = agent_client.get("/notifications", {"limit": 100})
    unread = [item for item in notifications if not item["is_read"]]
    unread_count = agent_client.get("/notifications/unread-count")
    log(
        f"{team_name}: agent notifications total={len(notifications)} "
        f"unread={unread_count.get('unread', unread_count.get('count', 0))}"
    )
    target = next(
        (
            item
            for item in unread
            if item.get("event") in ("deal.won", "deal.lost", "lead.converted", "lead.status_reversed")
        ),
        None,
    )
    if target is not None:
        agent_client.post(f"/notifications/{target['id']}/read")
        log(f"{team_name}: marked notification {target['id']} ({target.get('event')}) as read")

    preferences = agent_client.get("/notifications/preferences")
    enabled_in_app = sum(
        1 for item in preferences if item["channel"] == "in_app" and item["enabled"]
    )
    update = [
        {"event": "digest.daily", "channel": "in_app", "enabled": True},
        {"event": "chat.message", "channel": "email", "enabled": False},
    ]
    updated_preferences = agent_client.put("/notifications/preferences", update)
    log(
        f"{team_name}: notification preferences in-app enabled="
        f"{sum(1 for item in updated_preferences if item['channel'] == 'in_app' and item['enabled'])} "
        f"(was {enabled_in_app})"
    )

    due_reminders = agent_client.get("/notifications/reminders/due")
    log(f"{team_name}: agent has {len(due_reminders)} overdue reminder activities")

    if run_scan_and_digest:
        scan = manager_client.post("/notifications/scan")
        log(f"notification scan result: {scan}")
        digest = manager_client.post("/notifications/digests/run", query={"period": "daily"})
        log(f"daily digest result: {digest}")

    # Reports for the team manager, including CSV download and delete.
    today = now_utc().strftime("%Y-%m-%d")
    report_ids: dict[str, int] = {}
    weekly_created = False
    for period in ("weekly", "monthly", "quarterly"):
        existing = manager_client.get("/reports", {"period": period, "limit": 100})
        report = next(
            (
                item
                for item in existing
                if item.get("period") == period
                and str(item.get("created_at", ""))[:10] == today
                and item.get("created_by_id") == manager_id
            ),
            None,
        )
        if report is None:
            report = manager_client.post("/reports/generate", query={"period": period})
            log(f"{team_name}: generated {period} report {report['id']} ({report['title']})")
            if period == "weekly":
                weekly_created = True
        report_ids[period] = report["id"]

    weekly_report = manager_client.get(f"/reports/{report_ids['weekly']}")
    payload = weekly_report.get("payload") or {}
    if "metrics" not in payload:
        raise RuntimeError(f"{team_name}: weekly report payload is missing metrics")
    weekly_csv = manager_client.download(f"/reports/{report_ids['weekly']}/csv")
    if not weekly_csv or b"," not in weekly_csv:
        raise RuntimeError(f"{team_name}: weekly report CSV download failed")
    log(f"{team_name}: verified weekly report detail and CSV ({len(weekly_csv)} bytes)")
    if weekly_created:
        draft = manager_client.post("/reports/generate", query={"period": "weekly"})
        manager_client.delete(f"/reports/{draft['id']}")
        log(f"{team_name}: verified report deletion for {draft['id']}")

    # Dashboard views and role-specific cockpit.
    for label, client in (("manager", manager_client), ("agent", agent_client)):
        summary = client.get("/dashboard/summary")
        workspace = client.get("/dashboard/workspace")
        performance = client.get("/dashboard/my-performance")
        search = client.get("/dashboard/search", {"q": ai_spec["search_query"], "limit": 5})
        if not isinstance(workspace, dict) or not isinstance(performance, dict):
            raise RuntimeError(f"{team_name}: dashboard payloads were not returned")
        log(
            f"{team_name}: {label} dashboard summary "
            f"leads={summary.get('total_leads')} open_opps={summary.get('open_opportunities')} "
            f"won={summary.get('won_deals')} search_hits={len(search.get('hits', []))}"
        )
    cockpit = manager_client.get("/cockpit")
    log(
        f"{team_name}: manager cockpit metrics={len(cockpit.get('metrics', []))} "
        f"hygiene_items={len(cockpit.get('hygiene', []))}"
    )

    # AI assistant endpoints (rules provider).
    today_view = agent_client.get("/ai/today")
    risks = agent_client.get("/ai/deal-risks", {"limit": 20})
    lead_id = seeded["leads"][ai_spec["lead"]]
    score = agent_client.get(f"/ai/leads/{lead_id}/score")
    next_action = agent_client.get(f"/ai/leads/{lead_id}/next-action")
    opportunity_id = seeded["opportunities"][ai_spec["opportunity"]]["id"]
    opportunity_risk = agent_client.get(f"/ai/opportunities/{opportunity_id}/risk")
    log(
        f"{team_name}: AI today items={len(today_view.get('items', []))} "
        f"risk_items={len(risks.get('items', []))} lead_score={score.get('score')} "
        f"next_action={next_action.get('priority')} opp_risk={opportunity_risk.get('risk_level')}"
    )

    draft_spec = ai_spec["email_draft"]
    email_draft = agent_client.post(
        "/ai/email-draft",
        {
            "recipient_name": draft_spec["recipient_name"],
            "purpose": draft_spec["purpose"],
            "sender_name": context["agent"]["full_name"],
        },
    )
    log(f"{team_name}: AI email draft subject: {email_draft.get('subject')}")

    conversation_summary = agent_client.post(
        "/ai/conversation-summary",
        {"transcript": ai_spec["conversation_transcript"]},
    )
    log(
        f"{team_name}: AI conversation summary actions="
        f"{len(conversation_summary.get('next_actions', []))}"
    )

    meeting_summary = agent_client.post(
        "/ai/meetings/summarize",
        {
            "transcript": ai_spec["meeting_transcript"],
            "lead_id": lead_id,
            "opportunity_id": opportunity_id,
            "create_tasks": True,
            "task_due_at": iso(at(days=2)),
        },
    )
    log(
        f"{team_name}: AI meeting summary key_points={len(meeting_summary.get('key_points', []))} "
        f"tasks={len(meeting_summary.get('tasks', []))}"
    )

    # Activity timeline for lead, contact, company and opportunity.
    contact = seeded["contacts"][blueprint["contacts"][0]["email"]]
    company = seeded["companies"][blueprint["companies"][0]["name"]]
    for entity_type, entity_id in (
        ("lead", lead_id),
        ("contact", contact["id"]),
        ("company", company["id"]),
        ("opportunity", opportunity_id),
    ):
        timeline = agent_client.get(f"/timeline/{entity_type}/{entity_id}")
        if not isinstance(timeline.get("events"), list):
            raise RuntimeError(f"{team_name}: timeline failed for {entity_type} {entity_id}")
        log(
            f"{team_name}: timeline {entity_type} {entity_id} events="
            f"{len(timeline['events'])}"
        )


# === CHAT SEEDING ===


def decrypt_verified(
    member: dict[str, Any],
    conversation_id: int,
    raw_key: bytes,
    *,
    expected_texts: set[str] | None = None,
) -> None:
    listing = member["client"].get(
        f"/chat/conversations/{conversation_id}/messages", {"limit": 200}
    )
    sample = next(
        (
            item
            for item in listing["items"]
            if not item.get("deleted_for_all") and item.get("ciphertext") and item.get("iv")
        ),
        None,
    )
    if sample is None:
        return
    plaintext = decrypt_chat_payload(
        raw_key, sample["ciphertext"], sample["iv"]
    ).decode("utf-8")
    if expected_texts is not None and plaintext not in expected_texts:
        raise RuntimeError(
            f"chat decryption for conversation {conversation_id} returned unexpected plaintext"
        )


def seed_direct_chat(
    manager_member: dict[str, Any],
    agent_member: dict[str, Any],
    messages: list[dict[str, Any]],
) -> int:
    manager_client: Client = manager_member["client"]
    agent_client: Client = agent_member["client"]
    manager_id: int = manager_member["user"]["id"]
    agent_id: int = agent_member["user"]["id"]
    conversations = manager_client.get("/chat/conversations")
    conversation = next(
        (
            item
            for item in conversations
            if item.get("type") == "direct"
            and set(item.get("member_ids", [])) == {manager_id, agent_id}
        ),
        None,
    )
    if conversation is None:
        raw_key = os.urandom(32)
        wrapped_keys = [
            {
                "user_id": manager_id,
                "encrypted_key": manager_member["identity"].wrap_conversation_key(raw_key),
            },
            {
                "user_id": agent_id,
                "encrypted_key": agent_member["identity"].wrap_conversation_key(raw_key),
            },
        ]
        conversation = manager_client.post(
            "/chat/conversations",
            {"member_id": agent_id, "wrapped_keys": wrapped_keys},
        )
        log(f"created direct chat conversation {conversation['id']}")
    conversation_id = conversation["id"]
    manager_key_record = manager_client.get(
        f"/chat/conversations/{conversation_id}/keys/me"
    )
    raw_key = manager_member["identity"].unwrap_conversation_key(
        manager_key_record["encrypted_key"]
    )
    agent_key_record = agent_client.get(
        f"/chat/conversations/{conversation_id}/keys/me"
    )
    agent_raw_key = agent_member["identity"].unwrap_conversation_key(
        agent_key_record["encrypted_key"]
    )
    if agent_raw_key != raw_key:
        raise RuntimeError(f"direct conversation {conversation_id} key mismatch between participants")

    existing = manager_client.get(
        f"/chat/conversations/{conversation_id}/messages", {"limit": 200}
    )
    if not existing["items"]:
        sent: list[tuple[dict[str, Any], dict[str, Any], dict[str, Any]]] = []
        expected_texts: set[str] = set()
        for message in messages:
            sender = manager_member if message["sender"] == "manager" else agent_member
            ciphertext, iv = encrypt_chat_payload(raw_key, message["text"].encode("utf-8"))
            result = sender["client"].post(
                f"/chat/conversations/{conversation_id}/messages",
                {"ciphertext": ciphertext, "iv": iv, "kind": "text"},
            )
            sent.append((message, result, sender))
            if not message.get("delete_for_everyone"):
                expected_texts.add(message["text"])
        for message, result, sender in sent:
            if message.get("delete_for_everyone"):
                sender["client"].delete(
                    f"/chat/conversations/{conversation_id}/messages/{result['id']}",
                    query={"scope": "everyone"},
                )
        manager_messages = [
            result
            for message, result, _ in sent
            if message["sender"] == "manager" and not message.get("delete_for_everyone")
        ]
        agent_messages = [
            result
            for message, result, _ in sent
            if message["sender"] == "agent" and not message.get("delete_for_everyone")
        ]
        if manager_messages:
            target = manager_messages[0]
            agent_client.post(
                f"/chat/conversations/{conversation_id}/messages/{target['id']}/status",
                {"status": "delivered"},
            )
            agent_client.post(
                f"/chat/conversations/{conversation_id}/messages/{target['id']}/status",
                {"status": "read"},
            )
        if agent_messages:
            target = agent_messages[-1]
            manager_client.post(
                f"/chat/conversations/{conversation_id}/messages/{target['id']}/status",
                {"status": "delivered"},
            )
        agent_client.post(f"/chat/conversations/{conversation_id}/read")
        log(
            f"seeded direct conversation {conversation_id} with {len(sent)} messages "
            "and delivery/read receipts"
        )
        decrypt_verified(
            agent_member, conversation_id, raw_key, expected_texts=expected_texts
        )
    else:
        log(
            f"direct conversation {conversation_id} already has "
            f"{len(existing['items'])} messages; skipping transcript"
        )
        decrypt_verified(agent_member, conversation_id, raw_key)
    return conversation_id


def seed_group_chat(member_map: dict[tuple[str, str], dict[str, Any]]) -> int:
    participant_keys = [
        ("enterprise", "manager"),
        ("enterprise", "agent"),
        ("growth", "manager"),
        ("growth", "agent"),
    ]
    members = [member_map[key] for key in participant_keys]
    creator = member_map[("enterprise", "manager")]
    creator_id = creator["user"]["id"]
    conversations = creator["client"].get("/chat/conversations")
    conversation = next(
        (
            item
            for item in conversations
            if item.get("type") == "group" and item.get("name") == GROUP_CHAT["name"]
        ),
        None,
    )
    if conversation is None:
        raw_key = os.urandom(32)
        wrapped_keys = [
            {
                "user_id": member["user"]["id"],
                "encrypted_key": member["identity"].wrap_conversation_key(raw_key),
            }
            for member in members
        ]
        conversation = creator["client"].post(
            "/chat/conversations",
            {
                "member_ids": [
                    member["user"]["id"]
                    for member in members
                    if member["user"]["id"] != creator_id
                ],
                "name": GROUP_CHAT["name"],
                "wrapped_keys": wrapped_keys,
            },
        )
        log(f"created group chat conversation {conversation['id']} ({GROUP_CHAT['name']})")
    conversation_id = conversation["id"]
    creator_key_record = creator["client"].get(
        f"/chat/conversations/{conversation_id}/keys/me"
    )
    raw_key = creator["identity"].unwrap_conversation_key(
        creator_key_record["encrypted_key"]
    )
    second_member = member_map[("growth", "manager")]
    second_key_record = second_member["client"].get(
        f"/chat/conversations/{conversation_id}/keys/me"
    )
    if (
        second_member["identity"].unwrap_conversation_key(
            second_key_record["encrypted_key"]
        )
        != raw_key
    ):
        raise RuntimeError(f"group conversation {conversation_id} key mismatch between participants")

    existing = creator["client"].get(
        f"/chat/conversations/{conversation_id}/messages", {"limit": 200}
    )
    if not existing["items"]:
        expected_texts: set[str] = set()
        for message in GROUP_CHAT["messages"]:
            sender = member_map[(message["team"], message["sender"])]
            ciphertext, iv = encrypt_chat_payload(raw_key, message["text"].encode("utf-8"))
            sender["client"].post(
                f"/chat/conversations/{conversation_id}/messages",
                {"ciphertext": ciphertext, "iv": iv, "kind": "text"},
            )
            expected_texts.add(message["text"])
        for key in (
            ("enterprise", "manager"),
            ("growth", "manager"),
            ("enterprise", "agent"),
        ):
            member_map[key]["client"].post(
                f"/chat/conversations/{conversation_id}/read"
            )
        log(
            f"seeded group conversation {conversation_id} with "
            f"{len(GROUP_CHAT['messages'])} messages"
        )
        decrypt_verified(
            creator, conversation_id, raw_key, expected_texts=expected_texts
        )
    else:
        log(
            f"group conversation {conversation_id} already has "
            f"{len(existing['items'])} messages; skipping transcript"
        )
        decrypt_verified(creator, conversation_id, raw_key)
    return conversation_id


def verify_workspace(contexts: list[dict[str, Any]]) -> None:
    ids_by_team: dict[str, dict[str, set[int]]] = {}
    subjects_by_team: dict[str, set[str]] = {}
    for context in contexts:
        blueprint = context["blueprint"]
        seeded = context["seeded"]
        team_name = blueprint["team"]["name"]
        ids_by_team[team_name] = {
            "leads": set(seeded["leads"].values()),
            "opportunities": {item["id"] for item in seeded["opportunities"].values()},
            "contacts": {item["id"] for item in seeded["contacts"].values()},
        }
        subjects_by_team[team_name] = (
            {spec["subject"] for spec in blueprint["activities"]}
            | {blueprint["manager_private_note"]["subject"], blueprint["reminder"]["subject"]}
        )

    for context in contexts:
        blueprint = context["blueprint"]
        seeded = context["seeded"]
        team_name = blueprint["team"]["name"]
        own = ids_by_team[team_name]
        other_ids = {
            key: set().union(
                *(
                    values[key]
                    for name, values in ids_by_team.items()
                    if name != team_name
                )
            )
            for key in ("leads", "opportunities", "contacts")
        }
        other_subjects = set().union(
            *(subjects for name, subjects in subjects_by_team.items() if name != team_name)
        )
        private_agent_subjects = {
            spec["subject"]
            for spec in blueprint["activities"]
            if spec.get("visibility") == "private"
        }
        manager_note_subject = blueprint["manager_private_note"]["subject"]

        for label, client in (
            ("manager", context["manager_client"]),
            ("agent", context["agent_client"]),
        ):
            leads = {row["id"] for row in client.get("/leads", {"limit": 100})}
            opportunities = {
                row["id"] for row in client.get("/opportunities", {"limit": 100})
            }
            contacts = {row["id"] for row in client.get("/contacts", {"limit": 100})}
            activity_rows = client.get("/activities", {"limit": 200})
            activity_subjects = {row["subject"] for row in activity_rows}
            if leads != own["leads"]:
                raise RuntimeError(
                    f"{team_name} {label} sees unexpected lead ids: {sorted(leads)}"
                )
            if opportunities != own["opportunities"]:
                raise RuntimeError(
                    f"{team_name} {label} sees unexpected opportunity ids: {sorted(opportunities)}"
                )
            if contacts != own["contacts"]:
                raise RuntimeError(
                    f"{team_name} {label} sees unexpected contact ids: {sorted(contacts)}"
                )
            leaked = activity_subjects & other_subjects
            if leaked:
                raise RuntimeError(
                    f"{team_name} {label} sees activities from another team: {sorted(leaked)}"
                )
            expected = {
                spec["subject"]
                for spec in blueprint["activities"]
                if label == "agent" or spec.get("visibility") != "private"
            }
            expected.add(blueprint["reminder"]["subject"])
            if label == "manager":
                expected.add(manager_note_subject)
            missing = expected - activity_subjects
            if missing:
                raise RuntimeError(
                    f"{team_name} {label} is missing seeded activities: {sorted(missing)}"
                )
            if label == "manager" and activity_subjects & private_agent_subjects:
                raise RuntimeError(
                    f"{team_name} manager can see private agent notes: "
                    f"{sorted(activity_subjects & private_agent_subjects)}"
                )
            if label == "agent" and manager_note_subject in activity_subjects:
                raise RuntimeError(f"{team_name} agent can see the manager private note")
            log(f"{team_name}: verified {label} data isolation and activity scope")

        activity_by_subject = {
            row["subject"]: row for row in agent_client_activities(context)
        }
        for spec in blueprint["activities"]:
            row = activity_by_subject[spec["subject"]]
            for link_field, blueprint_key, seeded_key in (
                ("lead_id", "lead", "leads"),
                ("contact_id", "contact", "contacts"),
                ("opportunity_id", "opportunity", "opportunities"),
            ):
                if not spec.get(blueprint_key):
                    continue
                expected_id = seeded[seeded_key][spec[blueprint_key]]
                if isinstance(expected_id, dict):
                    expected_id = expected_id["id"]
                if row.get(link_field) != expected_id:
                    raise RuntimeError(
                        f"{team_name}: activity {spec['subject']} has {link_field}="
                        f"{row.get(link_field)}, expected {expected_id}"
                    )

        leads_by_email = {
            (row.get("email") or "").lower(): row
            for row in context["agent_client"].get("/leads", {"limit": 100})
        }
        for spec in blueprint["leads"]:
            row = leads_by_email.get(spec["email"].lower())
            if row is None:
                raise RuntimeError(f"{team_name}: seeded lead {spec['email']} is missing")
            expected_status = (
                "converted"
                if "convert" in spec
                else spec.get("final_status") or spec.get("status", "new")
            )
            if row.get("status") != expected_status:
                raise RuntimeError(
                    f"{team_name}: lead {spec['email']} has status {row.get('status')}, "
                    f"expected {expected_status}"
                )
        log(f"{team_name}: verified activity links and lead lifecycle states")

        opportunities_by_name = {
            row["name"]: row
            for row in context["agent_client"].get("/opportunities", {"limit": 100})
        }
        expected_opportunity_specs = [
            *blueprint["opportunities"],
            *(lead["convert"] for lead in blueprint["leads"] if "convert" in lead),
        ]
        for spec in expected_opportunity_specs:
            row = opportunities_by_name.get(spec["name"])
            if row is None:
                raise RuntimeError(
                    f"{team_name}: seeded opportunity {spec['name']} is missing"
                )
            if row.get("stage") != spec["stage"]:
                raise RuntimeError(
                    f"{team_name}: opportunity {spec['name']} has stage "
                    f"{row.get('stage')}, expected {spec['stage']}"
                )
            if (row.get("quote_reference") or None) != (
                spec.get("quote_reference") or None
            ):
                raise RuntimeError(
                    f"{team_name}: opportunity {spec['name']} quote reference "
                    f"{row.get('quote_reference')!r} does not match the blueprint"
                )
            desired_margin = spec.get("gross_margin_percent")
            if desired_margin is not None and (
                row.get("gross_margin_percent") is None
                or Decimal(str(row["gross_margin_percent"]))
                != Decimal(str(desired_margin))
            ):
                raise RuntimeError(
                    f"{team_name}: opportunity {spec['name']} gross margin "
                    f"{row.get('gross_margin_percent')!r} does not match {desired_margin!r}"
                )
        missing_quotes = [
            row["name"]
            for row in opportunities_by_name.values()
            if not row.get("quote_reference")
        ]
        missing_late_quotes = [
            row["name"]
            for row in opportunities_by_name.values()
            if not row.get("quote_reference")
            and row.get("stage") in {"proposal", "negotiation"}
        ]
        low_margin_deals = [
            row["name"]
            for row in opportunities_by_name.values()
            if row.get("gross_margin_percent") is not None
            and Decimal(str(row["gross_margin_percent"])) < Decimal("10")
        ]
        if len(missing_late_quotes) != 1:
            raise RuntimeError(
                f"{team_name}: expected one late-stage opportunity with a missing "
                f"quote reference, found {missing_late_quotes}"
            )
        if len(low_margin_deals) != 1:
            raise RuntimeError(
                f"{team_name}: expected one low-margin opportunity, found "
                f"{low_margin_deals}"
            )
        log(
            f"{team_name}: verified opportunity stages, quote references "
            f"(missing={missing_quotes}, low_margin={low_margin_deals})"
        )


def agent_client_activities(context: dict[str, Any]) -> list[dict[str, Any]]:
    return context["agent_client"].get("/activities", {"limit": 200})


def seed_chat(contexts: list[dict[str, Any]]) -> None:
    member_map: dict[tuple[str, str], dict[str, Any]] = {}
    for context in contexts:
        team_key = context["blueprint"]["key"]
        for role, client_key, user_key in (
            ("manager", "manager_client", "manager_user"),
            ("agent", "agent_client", "agent_user"),
        ):
            client: Client = context[client_key]
            user: dict[str, Any] = context[user_key]
            identity = ChatIdentity(client, user)
            member_map[(team_key, role)] = {
                "identity": identity,
                "client": client,
                "user": user,
            }
        log(f"chat identities ready for {context['blueprint']['team']['name']}")

    for context in contexts:
        blueprint = context["blueprint"]
        team_key = blueprint["key"]
        conversation_id = seed_direct_chat(
            member_map[(team_key, "manager")],
            member_map[(team_key, "agent")],
            blueprint["chat"]["direct"],
        )
        log(
            f"{blueprint['team']['name']}: direct chat conversation {conversation_id} ready"
        )
    group_id = seed_group_chat(member_map)
    log(f"group chat conversation {group_id} ready")

    for key, member in member_map.items():
        contacts = member["client"].get("/chat/contacts")
        conversations = member["client"].get("/chat/conversations")
        unread = member["client"].get("/chat/unread-count")
        unread_value = unread.get("unread", unread.get("count", 0))
        log(
            f"chat overview {member['user']['email']}: contacts={len(contacts)} "
            f"conversations={len(conversations)} unread={unread_value}"
        )

    backup = member_map[("enterprise", "manager")]["client"].get("/chat/key-backup")
    backup_key = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b64d(backup["salt"]),
        iterations=backup["kdf_iterations"],
    ).derive(CHAT_BACKUP_PASSPHRASE.encode("utf-8"))
    restored_secret = AESGCM(backup_key).decrypt(
        b64d(backup["iv"]), b64d(backup["wrapped_secret"]), None
    ).decode("utf-8")
    if restored_secret != member_map[("enterprise", "manager")]["identity"].secret:
        raise RuntimeError("chat key backup could not be restored with the configured passphrase")
    log("verified encrypted chat key backup restoration")


def logout_client(client: Client, label: str) -> None:
    if not client.token:
        return
    try:
        client.post("/auth/logout")
        log(f"signed out script session for {label}")
    except Exception as error:  # pragma: no cover - cleanup should not hide seed results
        log(f"could not sign out script session for {label}: {error}")
    finally:
        client.token = None


def main() -> None:
    if not SUPER_EMAIL or not SUPER_PASSWORD:
        raise SystemExit(
            "Set CLARITY_SUPERADMIN_EMAIL and CLARITY_SUPERADMIN_PASSWORD before running this script."
        )
    log(f"Seeding Clarity CRM workspace through {API_BASE}")
    super_client, super_user = login(SUPER_EMAIL, SUPER_PASSWORD)
    log(f"Authenticated superadmin account id={super_user.get('id')}")
    try:
        contexts = provision_workspace(super_client)
        attach_sessions(contexts)
        for index, context in enumerate(contexts):
            seeded = seed_team_content(context)
            context["seeded"] = seeded
            seed_team_features(
                context,
                seeded,
                run_scan_and_digest=(index == 0),
            )
        seed_chat(contexts)
        verify_workspace(contexts)
        for context in contexts:
            log(f"Completed team: {context['blueprint']['team']['name']}")
    finally:
        for context in contexts if "contexts" in locals() else []:
            logout_client(
                context["manager_client"],
                f"{context['blueprint']['team']['name']} manager",
            )
            logout_client(
                context["agent_client"],
                f"{context['blueprint']['team']['name']} agent",
            )
        logout_client(super_client, "superadmin")
    log("Workspace seeding finished successfully.")


if __name__ == "__main__":
    main()

