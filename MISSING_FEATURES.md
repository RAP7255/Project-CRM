# Clarity AI CRM — Missing Features & Product Gaps

**Date:** 05 December 2026
**Scope:** Features that are absent, incomplete, or present in the API but not surfaced in the UI, discovered during the full QA pass
**Note:** Broken existing behaviour is recorded in `BUG_REPORT.md`; this document lists capability gaps and one security/privacy gap.

---

## 1. Priority summary

| Priority | Count | Items |
| --- | ---: | --- |
| P0 — before mobile/pilot | 3 | M-01 mobile chat navigation, M-02 chat key recovery, M-03 profile self-service UI |
| P1 — near term | 3 | M-04 email delivery, M-05 data-export auditing, M-06 canonical routes / Superadmin notifications |
| P2 — hardening / enterprise | 4 | M-07 MFA/SSO, M-08 self-service password reset, M-09 audit retention/export, M-10 dialog accessibility |
| Informational | 1 | M-11 bulk import / duplicate-review UI (not required by current scope) |

---

## 2. Gap details

### M-01 — Mobile chat has no master–detail or drawer navigation

| Field | Value |
| --- | --- |
| **Priority** | **P0** |
| **Area** | Internal Chat |
| **Current state** | Below `md` the conversation sidebar is hidden. The page shows an empty “Direct message” pane with no way to list, switch or start conversations. |
| **Impact** | Internal chat is effectively unusable on phones and narrow windows — a core collaboration feature. |
| **Workaround** | Use a desktop-width browser. |
| **Recommendation** | Add a mobile conversation drawer or split `/chat` (list) and `/chat/[id]` (thread) routes with a back button; keep the encryption/key logic unchanged. |
| **Related defect** | D-02 |

---

### M-02 — Chat encryption keys cannot be backed up or recovered

| Field | Value |
| --- | --- |
| **Priority** | **P0** |
| **Area** | Internal Chat |
| **Current state** | Keys are generated per browser (`crm-chat-secret`) with no export, backup, device pairing or re-wrap flow. A new browser shows “This browser can’t unlock your chat key.” |
| **Impact** | Users permanently lose access to conversation history when changing devices or clearing storage; support cannot recover plaintext by design. |
| **Workaround** | Continue using the original browser profile. |
| **Recommendation** | Offer encrypted key backup (password-derived wrapping) or device pairing via an existing trusted session. Never add server-side plaintext escrow. Document the trade-off in the security model. |

---

### M-03 — Profile self-service is incomplete

| Field | Value |
| --- | --- |
| **Priority** | **P0** |
| **Area** | My Profile |
| **Current state** | `/profile` shows only the change-password form. The API already exposes `PATCH /auth/me`, `GET /auth/sessions`, `POST /auth/sessions/{id}/revoke` and `POST /auth/sessions/revoke-others`, but none are surfaced. |
| **Impact** | Users cannot update their name, phone or job title, and cannot review or revoke suspicious sessions without an administrator. |
| **Workaround** | Superadmin edits the account / revokes sessions from the admin console. |
| **Recommendation** | Add a profile form and a session list with “revoke” / “sign out other devices” actions. Preserve server-side restrictions (agents cannot escalate fields/roles). |
| **Related defect** | D-09 |

---

### M-04 — Email notification delivery is not configured

| Field | Value |
| --- | --- |
| **Priority** | P1 |
| **Area** | Notifications |
| **Current state** | The preference matrix offers “Email — Only when email delivery is configured”, but no provider/queue is implemented; only in-app notifications are delivered. |
| **Impact** | Renewal, tender, reassignment and overdue alerts are missed when users are not in the app. |
| **Workaround** | Rely on the in-app bell and dashboard. |
| **Recommendation** | Add a transactional email provider (SES/SendGrid/Postmark), a retryable outbox, per-user preferences enforcement, unsubscribe handling and delivery audit. The UI already communicates the limitation honestly. |

---

### M-05 — Customer-data exports are not audited

| Field | Value |
| --- | --- |
| **Priority** | P1 |
| **Area** | Reports / Leads / Security |
| **Current state** | Report CSV (`GET /reports/{id}/csv`) and client-side lead CSV export are read-only requests. The audit middleware logs only mutating methods. |
| **Impact** | Bulk PII egress is not attributable, weakening DLP and incident investigation. |
| **Workaround** | Rely on report-generation audit entries and server logs. |
| **Recommendation** | Emit explicit `report.exported` / `data.exported` audit events (actor, row count, report/scope, IP), rate-limit exports and consider watermarking. |
| **Related finding** | S-06 in `SECURITY_AUDIT.md` |

---

### M-06 — Canonical route and Superadmin notification experience

| Field | Value |
| --- | --- |
| **Priority** | P1 |
| **Area** | Navigation / Superadmin |
| **Current state** | The leads list lives at `/`; `/leads` returns 404. The Superadmin shell renders a notification bell that polls business-only endpoints and receives 403s. |
| **Impact** | Broken bookmarks/integrations for `/leads`; console noise and a dead control on the highest-privilege screen. |
| **Workaround** | Use the in-app navigation; ignore the Superadmin bell. |
| **Recommendation** | Add a `/leads` alias/redirect and hide the bell for `it_admin` (or provide a security-scoped notification feed). |
| **Related defects** | D-03, D-08 |

---

### M-07 — No MFA or SSO

| Field | Value |
| --- | --- |
| **Priority** | P2 |
| **Area** | Authentication |
| **Current state** | Password-only login; no TOTP, WebAuthn, OIDC or SAML. |
| **Impact** | Single-factor compromise of a Manager or Superadmin grants broad access; enterprise buyers commonly require SSO/MFA. |
| **Recommendation** | Add TOTP/WebAuthn for privileged roles first, recovery codes, and then OIDC/SAML with domain-based enforcement. |

---

### M-08 — No self-service password reset

| Field | Value |
| --- | --- |
| **Priority** | P2 |
| **Area** | Authentication |
| **Status** | **Implemented (December 2026)** — `POST /auth/forgot-password`, `POST /auth/reset-password/validate`, `POST /auth/reset-password`, and the `/forgot-password` and `/reset-password` pages. |
| **Current state** | Users can request a reset link from the sign-in page. Tokens are stored only as SHA-256 hashes, expire after 60 minutes by default, work once, and are mailed from the workspace relay. A completed reset clears lockout state and revokes every other session. Responses do not reveal whether an email is registered, and requests are audited (`auth.password_reset_requested`, `auth.password_reset_completed`). Admin-initiated resets still exist for accounts without email delivery. |
| **Impact** | Administrative burden and lockout delays; poor experience for remote users. |
| **Recommendation** | If policy allows, add a tokenized email reset flow with single-use, short-lived tokens and audit events; otherwise document the admin-only policy in the UI/FAQ (already partially stated). |

---

### M-09 — Audit retention, immutability and export are undefined

| Field | Value |
| --- | --- |
| **Priority** | P2 |
| **Area** | Superadmin / Compliance |
| **Current state** | The audit log is queryable but has no retention schedule, WORM/append-only export, tamper alerting or CSV/JSON export. |
| **Impact** | Limits forensic and compliance readiness; a DB-level actor could alter history. |
| **Recommendation** | Define retention, stream to append-only storage, add export with access control, and alert on audit-write failures. |
| **Related finding** | S-10 |

---

### M-10 — Dialog accessibility layer

| Field | Value |
| --- | --- |
| **Priority** | P2 |
| **Area** | Accessibility |
| **Current state** | Modals are plain overlays without `role="dialog"`, `aria-modal`, focus trap, Escape handling or focus restoration. |
| **Impact** | Keyboard and screen-reader users can lose context or interact with the page behind the modal. |
| **Recommendation** | Introduce one shared accessible `Modal` primitive and migrate all dialogs to it. |
| **Related defect** | D-07 |

---

### M-11 — Bulk lead import and duplicate-review UI (informational)

| Field | Value |
| --- | --- |
| **Priority** | Informational |
| **Area** | Leads |
| **Current state** | Single-record create, duplicate detection and merge APIs exist; no bulk import or dedicated duplicate-review queue was observed in the UI. |
| **Impact** | Manual data migration for large books of business; duplicates require one-by-one handling. |
| **Recommendation** | Consider CSV import with validation/preview and a duplicate-review queue once volume justifies it. Not required by the current scope. |

---

## 3. Deliberate design choices (not gaps)

These were reviewed and should **not** be treated as missing functionality:

| Item | Rationale |
| --- | --- |
| Rules-based AI only (`AI provider = none`) | Intentional: deterministic, explainable outputs; no external data processing. |
| Superadmin cannot open customer records | Intentional separation of duties; security-only workspace. |
| Invitations create pending invites; accounts exist only after acceptance | Intentional onboarding model. |
| Managers cannot see other teams even via direct-report relationships | Intentional strict `team_id` scoping. |
| Private notes hidden from managers/team feeds | Intentional privacy control. |
| Email preference shown but disabled | Honest placeholder until a provider is configured (still tracked as M-04). |

---

## 4. Suggested delivery sequence

1. **Sprint 1:** M-01 mobile chat, M-03 profile/session UI, D-01 modal height, D-03/D-08 quick fixes.
2. **Sprint 2:** M-02 key backup/recovery design + implementation, M-05 export auditing, dialog accessibility (M-10).
3. **Sprint 3:** M-04 email provider/outbox, M-06 route/bell cleanup, M-09 audit retention/export.
4. **Later:** M-07 MFA/SSO, M-08 reset flow, M-11 bulk import.

Re-run the QA harness and UI checklist after each sprint; the regression surface is documented in `FEATURE_TEST_RESULTS.xlsx`.
