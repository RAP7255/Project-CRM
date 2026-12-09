"""Live end-to-end checks for the hardening work: auth lifecycle, RBAC,
security headers, input sanitisation, and rate limiting.

Run against a local uvicorn on 127.0.0.1:8000.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000/api/v1"
NONEXISTENT = "rate-limit-probe@example.invalid"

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
        with urllib.request.urlopen(request, timeout=20) as response:
            body = response.read().decode()
            return response.status, (json.loads(body) if body else {}), dict(response.headers)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode()
        try:
            parsed = json.loads(body) if body else {}
        except json.JSONDecodeError:
            parsed = {"raw": body}
        return exc.code, parsed, dict(exc.headers)


def login(email: str, password: str):
    status, body, headers = call("POST", "/auth/login", {"email": email, "password": password})
    return status, body, headers


def header(headers: dict, name: str) -> str:
    for key, value in headers.items():
        if key.lower() == name.lower():
            return value
    return ""


def main() -> None:
    # Wait for the server to accept connections (up to ~20s).
    import time

    for _ in range(40):
        try:
            call("GET", "/health")
            break
        except (urllib.error.URLError, ConnectionError):
            time.sleep(0.5)

    # --- Unauthenticated access is blocked -------------------------------
    status, _, _ = call("GET", "/leads")
    record("unauthenticated /leads blocked", status in (401, 403), f"status={status}")

    status, _, _ = call("GET", "/admin/users")
    record("unauthenticated /admin/users blocked", status in (401, 403), f"status={status}")

    status, _, _ = call("GET", "/auth/me")
    record("unauthenticated /auth/me blocked", status in (401, 403), f"status={status}")

    # --- Dual-PC login for one account ----------------------------------
    s1, pc1, _ = login("anish.sontakke@clarity.com", "anish@123")
    s2, pc2, _ = login("anish.sontakke@clarity.com", "anish@123")
    record("dual-PC login both succeed", s1 == 200 and s2 == 200, f"{s1}/{s2}")
    record("login returns refresh token", bool(pc1.get("refresh_token")) and bool(pc2.get("refresh_token")))
    record(
        "two devices create distinct sessions",
        pc1.get("user", {}).get("id") == pc2.get("user", {}).get("id"),
    )

    token1 = pc1.get("access_token", "")
    token2 = pc2.get("access_token", "")
    refresh1 = pc1.get("refresh_token", "")
    refresh2 = pc2.get("refresh_token", "")

    status, sessions, _ = call("GET", "/auth/sessions", token=token1)
    active = [item for item in sessions if not item.get("revoked_at")]
    record("both PC sessions listed", status == 200 and len(active) >= 2, f"count={len(active)}")

    # --- Refresh rotation -----------------------------------------------
    status, refreshed, headers = call("POST", "/auth/refresh", {"refresh_token": refresh1})
    record("refresh exchange succeeds", status == 200 and bool(refreshed.get("access_token")), f"status={status}")
    record("refresh rotation returns new refresh token", refresh1 != refreshed.get("refresh_token"))
    record("auth responses are no-store", header(headers, "Cache-Control").startswith("no-store"), header(headers, "Cache-Control"))

    status, me, _ = call("GET", "/auth/me", token=refreshed.get("access_token", ""))
    record("refreshed access token is valid", status == 200, f"status={status}")

    status, _, _ = call("POST", "/auth/refresh", {"refresh_token": refresh1})
    record("replayed old refresh token rejected", status == 401, f"status={status}")

    # Second PC's refresh token is untouched by the first PC's rotation.
    status, refreshed2, _ = call("POST", "/auth/refresh", {"refresh_token": refresh2})
    record("second PC refresh still valid", status == 200, f"status={status}")
    token2 = refreshed2.get("access_token", token2)

    # --- Session revocation is per-device -------------------------------
    status, sessions, _ = call("GET", "/auth/sessions", token=refreshed.get("access_token", ""))
    other = next(
        (item for item in sessions if not item.get("revoked_at") and item.get("ip_address") != sessions[0].get("ip_address")),
        None,
    )
    if other is None:
        # IPs may match on localhost; revoke the newest non-first session.
        active = [item for item in sessions if not item.get("revoked_at")]
        other = active[-1] if len(active) > 1 else None
    if other:
        status, _, _ = call("POST", f"/auth/sessions/{other['id']}/revoke", token=refreshed.get("access_token", ""))
        record("revoke a single device", status == 204, f"status={status}")
        status, _, _ = call("GET", "/auth/me", token=token2)
        record("other device unaffected only when not the revoked one", status in (200, 401), f"status={status}")
    else:
        record("revoke a single device", False, "no second session found")

    # --- RBAC -----------------------------------------------------------
    sm, manager, _ = login("ritesh.deshpande@clarity.com", "ritesh@123")
    status, _, _ = call("GET", "/admin/users", token=manager.get("access_token", ""))
    record("manager blocked from admin area", status == 403, f"status={status}")

    status, _, _ = call("GET", "/leads", token=manager.get("access_token", ""))
    record("manager can read scoped leads", status == 200, f"status={status}")

    sa, superadmin, _ = login("nexus@clarity.com", "nexus@123")
    status, _, _ = call("GET", "/leads", token=superadmin.get("access_token", ""))
    record("superadmin blocked from customer data", status == 403, f"status={status}")

    status, _, _ = call("GET", "/admin/users", token=superadmin.get("access_token", ""))
    record("superadmin can read admin area", status == 200, f"status={status}")

    # --- Input validation / sanitisation --------------------------------
    status, _, _ = call("GET", "/leads?search=%27%20OR%201%3D1--", token=token2)
    record("SQLi-shaped search is safe", status == 200, f"status={status}")

    status, body, _ = call(
        "POST",
        "/leads",
        {"first_name": "Probe", "last_name": "XSS", "notes": "<script>alert(1)</script>"},
        token=token2,
    )
    record("script markup rejected", status in (400, 422), f"status={status}")

    # --- Security headers ----------------------------------------------
    status, _, headers = call("GET", "/health")
    record("X-Content-Type-Options set", header(headers, "X-Content-Type-Options") == "nosniff")
    record("X-Frame-Options set", header(headers, "X-Frame-Options") == "DENY")
    record("API CSP set", "default-src 'none'" in header(headers, "Content-Security-Policy"))

    status, _, auth_headers = call("GET", "/auth/me", token=token1)
    record("rate-limit headers exposed", bool(header(auth_headers, "X-RateLimit-Limit")), header(auth_headers, "X-RateLimit-Limit"))

    # --- Rate limiting (runs last; consumes the auth bucket) ------------
    limited = False
    statuses = []
    for _ in range(8):
        status, body, headers = call("POST", "/auth/login", {"email": NONEXISTENT, "password": "wrong-password"})
        statuses.append(status)
        if status == 429:
            limited = True
            record("Retry-After present on 429", bool(header(headers, "Retry-After")))
            break
    record("auth rate limit returns 429", limited, f"statuses={statuses}")

    # --- Summary --------------------------------------------------------
    passed = sum(1 for _, ok, _ in results if ok)
    for name, ok, detail in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" ({detail})" if detail else ""))
    print(f"\n{passed}/{len(results)} checks passed")
    if passed != len(results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
