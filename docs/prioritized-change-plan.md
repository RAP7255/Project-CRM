# Prioritized Change Plan (after Phase E)

**Date:** 28 November 2026
**Status:** Waves 0–4 are implemented and verified. Waves 5–6 are planned. **Phase F remains pending** until you approve the AI section below.
**Verified baseline:** Phases A–E pass 13/13 backend tests, 31/31 live API checks, frontend lint and production build. See `docs/phase-a-e-verification-report-2026-11-28.md`.

## 1. Confirmed role model — three roles

| Role (code) | Display name | May manage users | May see business data | Reports | Chat | AI | Internal email |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `it_admin` | **Superadmin** (IT) | **Yes** — creates managers and agents, assigns agents to managers, issues employee IDs | **Never** — no leads, deals, activities, timelines, dashboards, or business logs. Only system logs, monitoring, account metadata, and chat *metadata* | No | Metadata logs only — never message content | No | No |
| `admin` / `sales_manager` | **Manager** | No (may view own team roster) | Own + assigned agents' leads; **not** an agent's private notes | **Yes — full team reports and all AI insights** (daily/weekly/monthly/quarterly/yearly) | Yes | Yes | Yes |
| `sales_representative` | **Sales Agent** | No | **Own records only** | **Yes — own data only**, weekly/monthly/quarterly/yearly | Yes | Yes (own data) | Yes |

**Confirmed decisions:**
- Manager and Admin are the same team-scoped role. Both stored values (`admin`, `sales_manager`) remain valid aliases with identical permissions.
- Superadmin never sees sales data — enforced in the API, not only in the UI.
- Reports: Manager gets full team reports with AI insights; Agent gets own reports only; Superadmin gets no reports.
- Chat is end-to-end encrypted with a **per-user key** derived from **employee ID + salt**.
- Portal email uses an **SMTP mailbox**.

**Remaining migration item:** the legacy `hr_admin` and `viewer` roles still exist in the database. Since the target model has three roles, they must be retired. Recommendation: deactivate those accounts and require the Superadmin to re-assign each to Manager or Agent before reactivation. Confirm this before Wave 0.

---

## 2. Priority summary

| Priority | Wave | Outcome | Roadmap slot |
| --- | --- | --- | --- |
| **P0** | 0 | Three-role access model, employee IDs for all users, complete audit trail, report ownership, status-reversal alert | Amend A–E |
| **P0** | 1 | Input sanitisation, Zod validation, placeholders/examples on every field | Amend A–E + UI |
| **P1** | 2 | Top-right-only auth, time greeting, first-login tour, Info/FAQ | Amend D |
| **P2** | 3 | E2E per-user-key chat (employee ID + client-held salt); metadata-only Superadmin logging | New migrations |
| **P2** | 4 | Send client email from the portal via SMTP; WhatsApp-ready interface | New migrations |
| **P3** | 5 | Expanded AI assist + per-deal suggestions + model provider strategy | **Phase F — pending** |
| **P3** | 6 | Production security and reliability | Phase G |

---

## Wave 0 — Roles, employee IDs, audit, reports, and status alerts (P0) ✅ COMPLETE

**Why first:** Every later feature depends on correct role boundaries, stable identity, and a trustworthy log.

### 0.1 Enforce the three roles in code

- Extend `app/core/access.py` with capability groups: `SYSTEM_ADMIN` (`it_admin`), `TEAM_MANAGER` (`admin`, `sales_manager`), `OWN_RECORDS_ONLY` (`sales_representative`).
- Add a dependency `deny_business_data` to every `/leads`, `/opportunities`, `/activities`, `/timeline`, `/dashboard`, `/reports`, `/ai`, `/chat`, `/mail` endpoint so a Superadmin gets **403 even when calling the API directly**. Hiding menu items alone is not enough.
- Manager scope: `visible_owner_ids` returns self + assigned agents + same-team members. Private notes stay author-only — a Manager cannot read an agent's private notes.
- Agent scope: self only.
- Superadmin account management:
  - Create Manager accounts with `team_id`; create Agent accounts with `team_id` and `manager_id`.
  - Validate that an assigned manager is active and holds a manager role; assign `user_teams` membership automatically.
  - No endpoint may return lead/deal/activity payloads to a Superadmin.
- Add a role-matrix test covering every endpoint for all three roles, including direct API denial.

### 0.2 Employee ID for every user (new and existing)

`users.employee_id` already exists but is nullable and **not unique**. This wave makes it the canonical, unique, role-encoded identifier and the chat key input.

- **Format:** `{ROLE}-{YEAR}-{NNNNN}`, for example `SUP-2026-00001`, `MGR-2026-00001`, `AGT-2026-00001`. Max 50 characters (fits the current column).
- **Prefix rules:** `it_admin → SUP`, `admin|sales_manager → MGR`, `sales_representative → AGT`. Legacy `hr_admin`/`viewer` accounts are deactivated before ID issuance.
- **Generation:** server-side only, at account creation, from a sequence table `employee_id_sequences(prefix, year, next_value)` inside the same transaction as user creation. Database unique constraint prevents collisions. The ID is immutable — not editable through the update-user API.
- **Backfill:** one-time migration assigns an ID to every existing active user, ordered by `created_at` then `id`, using the year the account was created. Legacy-role users get an ID only after re-assignment.
- **UI:** Superadmin user list shows employee ID with a "Generate" action for any legacy account missing one; search by employee ID added to `/admin`.
- **Validation:** Pydantic regex on the API and a Zod regex in the frontend user forms.
- **Migration:** `0008_employee_ids_and_audit`.

### 0.3 Log every activity by every user

- Add audit middleware/interceptor that records **every mutating request**: actor, role, employee ID, method, route, entity type/id where resolvable, timestamp, IP, user-agent, request ID, success/failure, and a short sanitised change summary.
- Never write private-note bodies or chat plaintext into logs — log a content hash and length instead.
- Explicitly cover: login/logout, user/role/assignment changes, employee-ID issuance, lead create/update/status change/assignment, activity create/update/delete, attachment upload/download/delete, notification preference changes, invite create/accept/revoke, password reset, session revoke, report generate/export/delete, chat message events, email sends, and AI requests.
- Extend `AuditLog` with `request_id` and sanitised `changes`; propagate request ID to responses and structured logs.
- UI: audit log page filters by actor, employee ID, role, action, entity, date, and request ID. Superadmin is the only role allowed here.

### 0.4 Reports restricted and re-scoped

- Extend periods to `daily`, `weekly`, `monthly`, `quarterly`, `yearly`.
- Manager: all team reports plus full AI insights for the team. Agent: own reports and own AI insights only. Superadmin: 403.
- Stored reports carry `created_by_id`; enforce owner scope on read, CSV export, and delete so an agent can never open another agent's report and a Manager only opens reports from visible team members.
- Dashboard report cards show only data the caller may see.

### 0.5 Backward status transitions alert the Manager

- Canonical order: `new → contacted → qualified → converted`; `lost` is terminal.
- On lead status update, compare old and new. If the new status is earlier in the order, or a terminal/advanced status is reversed (e.g. `qualified → lost`, `converted → contacted`):
  - create an in-app notification and audit entry `lead.status_reversed` with actor, employee ID, from/to status, lead, and reason;
  - notify the agent's `manager_id` (and the team manager if no direct manager);
  - require a `status_reason` before accepting the change.
- Frontend confirmation dialog for reversing a status.
- Tests: agent reverses qualified→lost; manager receives alert; Superadmin receives neither data nor alert.

---

## Wave 1 — Input safety and form quality (P0) ✅ COMPLETE

- Backend: shared sanitisation for all incoming strings — trim, strip control characters, normalise Unicode, enforce max length, reject script/HTML where not explicitly allowed; escape on render in the frontend.
- Frontend: add `zod` and define schemas beside each form (lead, activity, admin user, employee ID, invite, team, territory, report, chat, email). One `validateOrReport` helper maps Zod issues to inline field errors.
- Every input, select, and textarea gets an accessible label plus `placeholder` and, where useful, an `example` hint. Required fields marked; errors associated via `aria-describedby`.
- Add automated checks: Zod schema unit tests and a script/lint rule that flags inputs without labels or placeholders.

---

## Wave 2 — Shell, auth placement, greeting, onboarding, Info/FAQ (P1) ✅ COMPLETE

- **Sign-in/sign-out only top-right:** remove the auth modal and sign-in buttons from `/` (leads workspace). `AppShell` owns a single top-right account menu with **Sign out**; unauthenticated visitors see **Sign in** in that same slot. `/accept-invite` stays outside the shell.
- **Time greeting:** on every login and on the dashboard header, show `Good morning/afternoon/evening, {first name}` using the user's local time.
- **First-login tour:** add `onboarding_completed_at` to `users`. On first successful login, show a role-specific guided tour (3–5 steps) for the dashboard, navigation, leads, activities, and notifications. API: `GET/PATCH /auth/onboarding`.
- **Info/FAQ:** add `/info` with role-filtered sections: product overview, module instructions, role-specific guidance, and Q&A. Add it to sidebar navigation; content in a static config so it can be edited without a deploy.

---

## Wave 3 — Internal E2E chat with per-user key (P2) ✅ COMPLETE

- New models: `Conversation`, `ConversationMember`, `Message` (ciphertext, IV, key version, sender, created_at, read receipts) and `user_chat_keys` (public key, key version). Migration `0009_chat`.
- **Key design as requested:** the per-user key is derived from **employee ID + salt**:
  `userKey = HKDF-SHA256(IKM = employee_id || userSecret, salt = userSalt, info = "crm-chat-user")`
  - `userSecret`/`userSalt` are generated in the browser (WebCrypto) at first chat setup and never sent to the server. The server stores employee ID and per-conversation salts/IVs only.
  - A passphrase-protected backup of the user secret is offered so the key survives a device change. Optional at first release.
  - **Important:** if the salt were stored on the server together with the employee ID, the server could derive the key and the chat would not be E2E. At least one factor must stay client-only.
  - Conversation keys are derived from the two participants' user keys via X25519; 1:1 first, team group chat later.
- Server stores only ciphertext and metadata; it cannot decrypt. Superadmin is never a member and has no message-read endpoint; audit records only participants, timestamp, byte size, and key version — never plaintext.
- REST + WebSocket endpoints: conversations, messages, unread counts, presence (optional). Integrate with the notification centre.
- UI: `/chat` conversation list, thread, composer, unread badges, encrypted-state indicator, first-run key setup.
- Tests: browser-side encrypt/decrypt round-trip, server cannot decrypt, Superadmin gets 403 on message endpoints, audit metadata present, no plaintext in DB.

---

## Wave 4 — Send client email from the portal via SMTP (P2) ✅ COMPLETE

- Compose emails from the dashboard and lead detail: to/cc/bcc, subject, body, template, attachments (reuse the validated attachment service), send-now/schedule.
- **SMTP mailbox** is the first provider: env settings `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_TLS`; TLS required; credentials never exposed to the frontend; send rate limiting and retry/backoff. Keep an `EmailProvider` interface so another provider can be added later.
- Store sent messages with delivery status, owner, lead/opportunity link, and timestamps for future communication analytics. Unlike chat, this store is not E2E encrypted; access is limited to sender and their Manager under a documented policy.
- Audit every send; notify the sender on delivery failure.
- WhatsApp: disabled "Coming soon" action and interface stub only — no external calls now.
- Migration `0010_email_messages`.
- Tests: template rendering, SMTP failure handling, scoped access, audit entry.

---

## Wave 5 — Expanded AI assist / Phase F (P3 — pending your approval)

Keep Phase F pending until you approve this section. Scope:

1. **Per-deal AI suggestion** on every opportunity: recommended action, closure-probability impact, talk track, objection handling, decision-maker gap, and a "why" explanation derived from role-scoped CRM data.
2. Original Phase F scope: weighted lead scoring, next-best action, call/meeting intelligence, deal-risk prediction, agent coaching (private), and **Manager-only team AI insights** (Agents get insights about their own data).
3. **Safeguards before any external model:** consent and retention policy, role/ownership filtering before context construction, prompt-injection controls, structured output validation (Pydantic/Zod), human confirmation before any mutation, and AI request/output audit logging.
4. AI may propose tasks, emails, and tags; it never mutates a record without an explicit user action.

### Model options for AI Assist

| Option | Best for | Trade-off |
| --- | --- | --- |
| Deterministic rule engine (no model) | Scoring, risk flags, next action, explanations | Fully explainable, zero data egress, limited nuance |
| **Ollama `llama3.1:8b` / `mistral-nemo` (local)** | Summaries, call notes, drafting, on-prem data residency | Needs capacity; lower quality than frontier models |
| **OpenAI `gpt-4o-mini`** | Structured outputs, cheap drafts, good tool use | Sends data off-site; use zero-retention enterprise terms |
| Anthropic `claude-3-5-haiku` | Fast, careful summarisation | Same data-egress consideration |
| Google `gemini-1.5-flash` | Low-cost, multimodal (future call recordings) | Same data-egress consideration |
| Embeddings: `text-embedding-3-small` or local `nomic-embed-text` | Similar deals, knowledge search | Extra index/storage work |

**Recommendation:** ship the deterministic engine first, then a provider interface with **local Ollama as the default** and `gpt-4o-mini` as an optional, consent-gated alternative. Never send private notes; validate every response against a strict JSON schema.

---

## Wave 6 — Production hardening (P3 / Phase G)

Refresh-token rotation in HttpOnly/Secure/SameSite cookies, password reset and email verification, device/session management, login throttling, rate limiting, request IDs and structured logs, security headers/CSP/HTTPS enforcement, backups and restore drills, monitoring/error tracking/readiness checks, malware scanning for attachments, and expanded API/E2E/role-matrix/load/security tests.

---

## 3. Delivery and verification rules

- One commit per wave (or per sub-wave when a wave is large), following the existing convention `feat(phase-x): ...`.
- Every wave adds or updates backend tests and frontend checks. Green gates: `pytest -q`, `npm run lint`, `npm run build`, and the live API smoke script.
- Migrations are additive and reversible; no destructive changes to existing data.
- Keep Phase F and G commits separate from the P0–P2 change waves so they can be accepted or rejected independently.
- Update `docs/implementation-status.md` after each wave.

## 4. Immediate next step

Wave 5 (expanded AI assist / Phase F) and Wave 6 (Phase G hardening) remain. **Phase F is still pending your approval** of the model strategy and AI scope in section 6. Waves 0–4 are complete and verified with 29 backend tests and 65 live API checks.
