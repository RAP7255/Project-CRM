# Clarity AI CRM — Security Audit

**Audit date:** 04–05 December 2026
**Target:** Local development deployment — API `http://127.0.0.1:8000/api/v1`, UI `http://localhost:3000`, PostgreSQL 18
**Method:** 42 automated security checks (API), 17 database-integrity checks, manual authorization tests through the browser, and source review of access-control, auth, audit and chat code
**Credentials tested:** Superadmin (Nexus), Managers (Ritesh, Karan), Sales Agents (Anish, and team-scoped peers)
**Result:** **42/42 security checks PASS; 0 Critical, 0 High findings.** Seven hardening opportunities remain, two of them Medium.

---

## 1. Executive assessment

The application’s authorization model is **sound and consistently enforced server-side**:

- Superadmin is confined to account administration, audit and monitoring; every customer-data router returns **403** for that role.
- Managers are scoped strictly by `team_id`; agents are scoped to their own records.
- Direct-ID access across teams/agents returns **404**, not data.
- Cross-team assignment and reassignment return **403**.
- Private notes are hidden from managers and team feeds.
- Chat is end-to-end encrypted; the database stores ciphertext and wrapped keys only.
- Passwords are scrypt-hashed; sessions are revocable; lockout and audit logging work.

Residual risk is concentrated in **browser hardening** (security headers, CSP, token storage) and **identity policy** (password strength, forced rotation, MFA), not in broken access control.

**Overall risk:** Low for the development environment; **Medium** for production until S-01 and S-02 are addressed.

---

## 2. Controls verified

### 2.1 Authentication

| Control | Result | Evidence |
| --- | --- | --- |
| All 13 seeded accounts authenticate with expected role/team/manager | PASS | 13/13 `POST /auth/login` 200; roles and `team_id` match seed |
| Unknown email rejected | PASS | HTTP 401, generic message |
| Wrong password rejected | PASS | HTTP 401; UI shows “Invalid email or password” |
| Missing / invalid bearer token rejected | PASS | HTTP 401 |
| Public self-registration disabled | PASS | Registration endpoint blocked; UI states accounts are admin-managed |
| Password hashing | PASS | `scrypt$…`, 120-char hashes, per-user salt, n=16384/r=8/p=1 |
| Token structure | PASS | HS256 JWT, `sub` + `exp` + `sid`, 60-minute expiry |
| Logout revokes the token | PASS | Post-logout request with the old token returns 401 |
| Password change revokes all sessions | PASS | Old token invalidated; new password enforced |
| Repeated failures lock the account | PASS | 5 failures → 15-minute lock; correct credentials blocked until unlock |
| Superadmin unlock | PASS | `POST /admin/users/{id}/unlock` restores access |
| Admin password reset revokes sessions | PASS | Code review: `revoke_user_sessions` + lockout reset on reset-password |
| Session inventory and revocation | PASS | Admin session list/revoke endpoints verified |
| Login failures are generic | PASS | No account enumeration in API or UI messaging |

### 2.2 Authorization matrix

| Actor | Customer data (leads/contacts/deals/activities/reports/chat/AI) | Admin console | Team data | Other teams | Own records |
| --- | --- | --- | --- | --- | --- |
| Superadmin (`it_admin`) | **403** on every business router; security-only workspace | Full | N/A | N/A | Account only |
| Manager (`sales_manager`) | Allowed within own team; cross-team IDs 404 | **403** | Full own team | **Denied** | Yes |
| Agent (`sales_representative`) | Own records only; other agents’ IDs 404 | **403** | Own + shared | **Denied** | Yes |

Verified specifics:

- Superadmin denied: `/leads`, `/contacts`, `/companies`, `/opportunities`, `/activities`, `/reports`, `/chat/contacts`, `/ai/today`, `/notifications`, and business dashboard summary.
- Superadmin `GET /dashboard/workspace` returns only security/account cards.
- Ritesh and Karan denied `/admin/users` and `/admin/audit-logs`.
- Anish (agent) denied the same admin endpoints.
- Ritesh’s lead list excludes Karan’s `QA KaranTeam*` records; direct open of those IDs returns 404 (and UI shows “Lead not found”).
- Karan cannot open Ritesh-team leads; Karan’s cockpit contains no Ritesh agents.
- Agent lead list contains only own records; agent cannot assign a lead to another agent.
- Manager cannot assign or reassign a lead across teams.
- Manager cannot read an agent’s private note; private notes are absent from team activity lists.
- Karan cannot read Ritesh’s team report.
- Reassignment transfers access: new owner can open the record; previous owner receives 404.

### 2.3 Data protection

| Control | Result | Evidence |
| --- | --- | --- |
| Chat content encrypted at rest | PASS | DB contains `ciphertext` + `iv`; no plaintext message column |
| Per-conversation wrapped keys | PASS | `conversation_members` stores per-user wrapped key; members-only retrieval |
| Non-member cannot read a conversation | PASS | HTTP 403/404 on conversation access |
| Audit log redacts secrets and private text | PASS | 442 audit rows; 0 matches for passwords, transcripts, private notes, or test message text |
| Audit records actor, IP, request ID, status | PASS | `http.patch`, `auth.login`, `record.converted`, `lead.status_reversed` entries |
| Mutating requests audited | PASS | Middleware logs POST/PUT/PATCH/DELETE with redacted body summaries |
| DB integrity | PASS | No orphan owners/sessions; required tables; Alembic at head; 10 unique valid agent phones |
| Backup before destructive reset | PASS | `backups/ai-crm_pre_reset_20261204_204322.dump` (839,575 bytes) |

### 2.4 API and transport

| Control | Result | Notes |
| --- | --- | --- |
| CORS restricted | PASS | `allow_origins=[frontend_url]`, credentials enabled; no wildcard origin |
| SQL injection resistance | PASS | SQLAlchemy ORM / parameterized queries throughout |
| Input validation | PASS | Pydantic constraints (e.g. password 8–128, search 2–80) |
| File upload controls | PASS | 10 MB activity attachment limit; checksum + stored name; download scoped to activity access |
| Error handling | PASS | Generic auth errors; 403/404 do not disclose record existence across scopes |
| Security headers | **FAIL (hardening)** | No CSP, X-Frame-Options/frame-ancestors, X-Content-Type-Options, Referrer-Policy or HSTS |
| Token storage | **Observation** | JWT in `localStorage` (`ai-crm-token`), sent as `Authorization: Bearer` |
| Rate limiting | **Observation** | Account lockout only; no per-IP throttle on auth or general API |
| API docs exposure | **Observation** | `/docs` and OpenAPI available in development |

---

## 3. Findings and recommendations

### S-01 — Missing HTTP security headers — **Medium**

**Evidence:** Responses from both servers lack `Content-Security-Policy`, `X-Frame-Options`/`frame-ancestors`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, and `Strict-Transport-Security`. Backend returns only `X-Request-ID`; Next.js returns framework headers.

**Impact:** Increased exposure to clickjacking, MIME sniffing and XSS payload execution; no defence-in-depth if an injection appears.

**Recommendation:**
- Add headers at the reverse proxy/CDN (or Next.js `headers()` and FastAPI middleware):
  `Content-Security-Policy` (start report-only, then enforce), `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `X-Frame-Options: DENY` + `frame-ancestors 'none'`, `Strict-Transport-Security` in production.
- Ensure CSP allows only the app origin, required font/image sources and WebSocket endpoints.

---

### S-02 — JWT stored in `localStorage` — **Medium**

**Evidence:** `frontend/lib/api.ts` reads/writes `ai-crm-token` in `localStorage`; requests use `Authorization: Bearer`.

**Impact:** Any XSS can exfiltrate a valid 60-minute session token. Combined with S-01 (no CSP), impact is elevated. Tokens are not auto-sent cross-site, which limits classic CSRF.

**Recommendation (choose one):**
1. Prefer an HttpOnly, Secure, SameSite=Lax cookie for the session, with CSRF protection for state-changing calls; or
2. Keep bearer tokens but enforce a strict CSP, sanitize all rendered HTML, shorten TTL and add refresh-token rotation with reuse detection.

Also add `Cache-Control: no-store` on authenticated responses.

---

### S-03 — Weak password policy — **Low**

**Evidence:** `PasswordChangeRequest`, `PasswordResetRequest` and `LoginRequest` enforce only `min_length=8`, `max_length=128`. Seeded passwords follow a predictable pattern (`firstname@123`).

**Impact:** Credential guessing and password reuse; demo credentials are weak by design.

**Recommendation:** Minimum 12 characters, block common/breached passwords, disallow the user’s email/name, and require a change of seeded/demo passwords before first use in shared environments.

---

### S-04 — Admin reset does not force a password change — **Low**

**Evidence:** `reset_user_password` hashes the supplied password, clears lockout and revokes sessions, but the `User` model has no `must_change_password` flag.

**Impact:** A temporary password chosen by an administrator can remain in use indefinitely and may be shared over insecure channels.

**Recommendation:** Add `must_change_password` (and optional `password_changed_at`), force a change before any business route, and expire reset tokens.

---

### S-05 — Account lockout enables targeted denial of service — **Low**

**Evidence:** Lockout is keyed to the account after 5 failures; there is no IP/device throttling or CAPTCHA.

**Impact:** An attacker who knows an email can lock that user out repeatedly.

**Recommendation:** Combine per-account lockout with per-IP and per-identifier rate limits, progressive delays, alerting, and a self-service or admin unlock path (already present).

---

### S-06 — CSV/data exports are not audit-logged — **Low**

**Evidence:** `GET /reports/{id}/csv` (and the leads CSV built client-side from already-fetched data) are read-only requests; `audit_request` logs only POST/PUT/PATCH/DELETE. Report generation is logged, but the export action is not.

**Impact:** Bulk customer-data egress is not attributable in the audit trail, weakening DLP and investigation capability.

**Recommendation:** Record a dedicated `report.exported` / `data.exported` audit event with actor, report ID, row count and IP. Consider rate-limiting and watermarking exports.

---

### S-07 — Chat keys are device-bound with no recovery — **Low**

**Evidence:** The UI states “This browser can’t unlock your chat key”; keys live in browser storage (`crm-chat-secret`). No recovery/backup flow exists.

**Impact:** Users lose access to conversation history on a new browser/device; support cannot recover plaintext by design. Availability risk, not a confidentiality breach.

**Recommendation:** Offer encrypted key backup (password-derived wrapping) or device pairing/re-wrap via an existing trusted session; document the trade-off. Do **not** add server-side plaintext recovery.

---

### S-08 — No MFA/SSO — **Low / product gap**

**Evidence:** Password-only authentication; no TOTP/WebAuthn or OIDC/SAML integration.

**Impact:** Single-factor compromise of a manager or Superadmin grants broad access.

**Recommendation:** Prioritise TOTP/WebAuthn for Superadmin and Managers, then SSO for enterprise buyers.

---

### S-09 — API documentation exposed — **Informational**

**Evidence:** FastAPI `/docs`, `/redoc` and `/openapi.json` are reachable in development.

**Impact:** Helps attackers map endpoints if exposed in production.

**Recommendation:** Disable docs or restrict them to an internal network/admin role in production.

---

### S-10 — Audit retention and export policy undefined — **Informational**

**Evidence:** Audit log is queryable in the admin console, but no retention schedule, immutability control or export workflow was found.

**Impact:** Compliance/forensics readiness; logs could be altered by a DB-level actor.

**Recommendation:** Define retention (e.g. 12–24 months), export to append-only/WORM storage, alert on audit-write failures, and restrict DB access.

---

## 4. Security test inventory (42 checks)

| Group | Checks | Result |
| --- | ---: | --- |
| Login / token / registration | 4 | PASS |
| Superadmin customer-data denial | 10 | PASS |
| Admin-console denial for non-admins | 6 | PASS |
| Team and agent tenant isolation | 8 | PASS |
| Private notes and report isolation | 3 | PASS |
| Session revocation and password change | 2 | PASS |
| Lockout and unlock | 1 | PASS |
| Audit logging (login, mutation, status reversal) | 3 | PASS |
| Superadmin workspace scoping | 1 | PASS |
| Remaining authorization and privacy checks | 4 | PASS |
| **Total** | **42** | **42 PASS** |

Full check-level evidence: `docs/qa_results.json` (filter `category = Security`) and `FEATURE_TEST_RESULTS.xlsx` → **API Checks**.

---

## 5. Production readiness checklist

| Item | Status |
| --- | --- |
| Server-side RBAC and tenant isolation | ✅ Ready |
| Superadmin/customer-data separation | ✅ Ready |
| Password hashing and session revocation | ✅ Ready |
| Audit logging with redaction | ✅ Ready (export action gap) |
| Encrypted chat | ✅ Ready (key recovery gap) |
| Security headers / CSP | ❌ Add before production |
| Token storage strategy | ⚠️ Harden |
| Password policy / forced rotation | ⚠️ Harden |
| MFA/SSO | ⚠️ Planned |
| Rate limiting/WAF | ⚠️ Add at edge |
| Dependency/secret scanning | ⚠️ Not performed in this audit |
| TLS/HSTS and production config | ⚠️ Verify at deployment |

---

## 6. Evidence

- `docs/qa_results.json` — 42 security-category checks, all PASS.
- `docs/qa_db_verification.json` — hashes, orphans, chat ciphertext, schema head.
- `docs/qa_seed_summary.json` — identity/team/manager baseline.
- `backend/app/core/access.py`, `dependencies.py`, `security.py`, `audit.py`, `audit_middleware.py`.
- `backend/app/api/*` routers and `backend/app/main.py` (`business_only` dependencies, CORS).
- `backend/scripts/qa_audit_privacy_check.py` — secret/private-text search in `audit_logs`.
- `backend/scripts/qa_hash_check.py` — password hash format verification.
