# Implementation status

Tracking delivery against `consolidated-product-roadmap.md`.

## Phase A — Secure multi-user administration ✅

- Public registration is disabled by default and forced off in production.
- IT Admin user administration: create, update, deactivate, password reset, role/team/manager/territory assignment.
- Invitation workflow with hashed, expiring tokens and first-login password setup (`POST /auth/accept-invite`).
- Teams, explicit `user_teams` membership, territories, and manager hierarchy.
- Account sessions recorded on login, carried in the access token (`sid`) and revocable by IT Admin or the user.
- Audit logging for user, team, territory, invite, session, password, and record-ownership changes.
- Login audit trail with failed-attempt throttling and temporary account lockout.
- Team-scoped record access for managers; read-only oversight for IT/HR admins; ownership scoping for agents.
- Record assignment/reassignment endpoint for leads, contacts, opportunities, and activities.

**API:** `/admin/*` (users, teams, territories, invites, sessions, audit-logs, assignments, security and organization summaries), `/auth/accept-invite`, `/auth/sessions`, `/auth/logout`, `/auth/change-password`.

**Migration:** `0003_admin_governance`.

## Phase B — Customer timeline, notes, and collaboration ✅

- Unified timeline across leads, contacts, companies, and opportunities (`GET /timeline/{entity_type}/{entity_id}`), merging activities, audit events, and record creation.
- Activity record types: call, email, meeting, WhatsApp, demo, task, follow-up, note, attachment.
- Structured interaction fields: outcome, pain points, objections, budget signal, decision maker, next action, follow-up date.
- Explicit `private` / `shared` visibility. Private notes are author-only in lists, timelines, dashboards, exports, and AI context.
- Secure attachment upload with extension/size validation, SHA-256 checksums, authenticated download, and delete controls.

**Migration:** `0004_timeline_notes`.

## Phase C — Notification, reminder, and workflow automation ✅

- Automatic notifications for client creation, assignment/reassignment, updates, conversion, deal creation, won/lost deals, and stalled high-value deals.
- Role-aware recipients: assigned agent, manager, and sales/admin oversight, with private-note subjects never sent to managers.
- Notification preferences by event and channel (in-app/email).
- Shared reminder creation with ownership permissions.
- Overdue follow-up escalation scan and deduplicated alerting.
- Daily/weekly digests scoped to the recipient's role and records.
- Authenticated WebSocket channel (`/api/v1/ws/notifications`) for near-real-time in-app delivery.
- In-process scheduler for escalation and digest jobs, safe to disable in tests.

**Migration:** `0005_notification_workflow`.

## Phase D — Role-specific dashboards and professional UI ⏳

Planned: shared shell, role-based navigation, IT/HR/Sales Admin/Manager/Agent dashboards, charts.

## Phase E — Reporting and business intelligence ⏳

Planned: weekly/monthly/quarterly reports, export, archive.

## Phase F — Business-growth AI ⏳

Planned: prioritisation, next-best action, call intelligence, deal risk, coaching, admin insights.

## Phase G — Production security and reliability ⏳

Planned: refresh-token rotation, password reset, rate limiting, security headers, readiness checks, expanded tests.
