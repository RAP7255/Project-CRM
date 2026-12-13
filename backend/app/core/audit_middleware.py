"""Request auditing for every mutating API call.

The middleware records who did what, when, and from where. It never stores
request bodies verbatim: only field names, types, and lengths are logged, and
secrets/private text are redacted.
"""

from __future__ import annotations

import json
import logging
import uuid

from fastapi import Request

from app.core.audit import client_ip, record_audit
from app.core.database import SessionLocal
from app.core.dependencies import authenticate_token

logger = logging.getLogger(__name__)

MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
REDACTED_FIELDS = {
    "password", "new_password", "current_password", "confirm_password",
    "confirm_passphrase", "passphrase", "smtp_password", "token",
    "access_token", "refresh_token", "hashed_password", "secret", "api_key",
    "transcript", "notes", "description", "private_note", "body", "content",
}


def summarize_body(raw: bytes) -> dict:
    if not raw:
        return {}
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return {"size_bytes": len(raw), "format": "non-json"}
    if not isinstance(payload, dict):
        return {"size_bytes": len(raw), "format": type(payload).__name__}
    summary: dict[str, object] = {}
    for key, value in list(payload.items())[:40]:
        lowered = str(key).lower()
        if lowered in REDACTED_FIELDS:
            summary[key] = "[redacted]"
        elif isinstance(value, (str, list, dict)):
            summary[key] = {"type": type(value).__name__, "length": len(value)}
        else:
            summary[key] = value
    return summary


async def audit_request(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:24]
    request.state.request_id = request_id
    raw = await request.body() if request.method in MUTATING_METHODS else b""
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id

    if request.method in MUTATING_METHODS:
        try:
            authorization = request.headers.get("authorization", "")
            token = authorization[7:] if authorization.lower().startswith("bearer ") else ""
            with SessionLocal() as db:
                user = authenticate_token(token, db) if token else None
                record_audit(
                    db,
                    action=f"http.{request.method.lower()}",
                    entity_type="request",
                    actor=user,
                    details={
                        "path": request.url.path,
                        "method": request.method,
                        "status": response.status_code,
                        "actor_employee_id": user.employee_id if user else None,
                    },
                    changes=summarize_body(raw),
                    request_id=request_id,
                    ip_address=client_ip(request),
                    success=response.status_code < 400,
                )
                db.commit()
        except Exception:  # pragma: no cover - auditing must never break a request
            logger.exception("Could not record request audit entry")
    return response
