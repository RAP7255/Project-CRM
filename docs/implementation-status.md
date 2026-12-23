# Implementation status

Tracking delivery against `consolidated-product-roadmap.md`.

**Verification (3 Dec 2026):** 50/50 backend tests, frontend lint and production build, Alembic head `0016_it_solution_fields`, and live API checks of renewals, notification preferences, workspace dashboard, and cockpit. See `it-solutions-customization.md`.

**Pending change requests:** Zod/sanitisation, top-right-only auth, onboarding tour, Info/FAQ, per-user-key E2E chat (employee ID + client-held salt), and expanded AI assist are planned in `prioritized-change-plan.md`. Phase F is partially delivered through rules-first AI insights.

## Wave 0 — Three roles, employee IDs, audit, and status alerts ✅

- Three active roles: Superadmin (`it_admin`), Manager (`admin`/`sales_manager`), Sales Agent (`sales_representative`). Legacy `hr_admin`/`viewer` rows are deactivated and re-assigned by migration.
- Superadmin is denied all business-data APIs at the router level; only account administration, audit logs, and the monitoring workspace are available.
- Manager sees self + team records (not private notes); Agent sees own records only.
- Unique role-encoded employee IDs (`SUP|MGR|AGT-YYYY-NNNNN`) for new and existing users; generated server-side with a sequence table, immutable, and searchable in `/admin`.
- Every mutating HTTP request is audited with actor, employee ID, request ID, IP, sanitised field summary, and outcome. Audit log UI filters by request ID.
- Reports restricted to Manager (team) and Agent (own); daily/weekly/monthly/quarterly/yearly periods.
- Backward lead-status changes require a reason and alert the agent's manager; audit entry `lead.status_reversed`.

**Migration:** `0008_employee_ids_and_audit`.

**Verification:** 18/18 backend tests and 46/46 live API checks passed at this wave.

## Wave 1 — Input safety and form validation ✅

- Backend `SanitizedModel` normalises Unicode, strips control characters, trims strings, and rejects script-like markup on all create/update request schemas.
- Frontend `zod` schemas for auth, lead, activity, user, invite, team, territory, and invitation acceptance with a shared `validateOrReport` helper.
- Placeholders and examples added to form fields, including employee ID (`AGT-2026-00001`), email, phone, subjects, and outcomes.
- Visible labels added to every form control; compact search/filter controls use accessible `aria-label` text. Verified with an automated label scan (0 unlabelled controls).

**Verification:** 22/22 backend tests and 47/47 live API checks passed, including a rejected `<script>` payload and valid form submissions.

## Wave 2 — Shell auth, greeting, onboarding, and Info/FAQ ✅

- Sign-in and sign-out now exist only in the top-right account menu. The leads page no longer renders an auth modal or its own sign-in/sign-out controls.
- Time-based greeting (`Good morning/afternoon/evening`) shown to the user in the top-right account area.
- First-login guided tour with role-specific steps; completion is stored on the user via `GET/PATCH /auth/onboarding`.
- Role-aware `/info` page with product information, instructions, and role-specific Q&A, linked from the sidebar.
- Navigation is filtered to the three roles: Superadmin sees Dashboard, Admin console, and Info; Sales roles see the sales modules and Info.

**Migration:** `0009_onboarding`.

**Verification:** 23/23 backend tests and 52/52 live API checks passed at this wave.

## Wave 3 — End-to-end encrypted internal chat ✅

- Manager and Sales Agent accounts can chat directly; Superadmin is denied all chat endpoints and never receives message content.
- Per-user key derived in the browser from **employee ID + salt** with a browser-held secret; a client-generated RSA key pair protects the private key and each conversation key.
- Server stores only ciphertext, IVs, wrapped conversation keys, and metadata. Audit entries record participant IDs, employee IDs, and byte counts — never plaintext.
- REST endpoints for key registration, contacts, conversations, messages, and read receipts; WebSocket delivers new-message events without message content.
- `/chat` UI with key setup, conversation list, encrypted composer, unread badges, and live refresh.
- Message status tickers (Sent, Delivered, Read, Failed) with per-recipient timestamps; failed decryption is reported back to the sender.
- Group chat creation with named groups and wrapped conversation keys for every member.
- In-app notifications for new chat messages and group membership, without any message plaintext in the notification.
- Message deletion: "Delete for me" hides a message only from the current user; "Delete for everyone" is sender-only and replaces the ciphertext with a tombstone.
- Encrypted file/image messages (up to 8 MB) with inline image previews and download for any file type.
- Simplified, Teams-like chat layout: compact chat list, quiet message metadata, and no repeated security taglines.
- Right-click or the `⋯` menu on any message offers **Message info**, **Delete for me**, and (for the sender) **Delete for everyone**; a WhatsApp-style info sheet lists each recipient with Sent/Delivered/Read/Failed and timestamps.
- Live read receipts and delivery status updates are pushed over the chat WebSocket (`websockets` is now a declared backend dependency).
- Chat timestamps are serialised as absolute UTC instants (`Z`) and rendered in the viewer's system time zone, so sent, delivered, and read times always match the device clock.
- Named groups can include a single participant; the header shows the member count.
- WhatsApp remains out of scope.

**Migrations:** `0010_chat`, `0012_chat_statuses`, `0013_chat_files`.

**Verification:** 32/32 backend tests, frontend lint and production build, and a browser smoke test of send, delete-for-me, delete-for-everyone, info sheet, and file attachment.

### Superadmin customer-data guard

The API already returned 403 for every customer endpoint. A client-side guard was added to the shared shell so a Superadmin opening a business URL (leads, contacts, pipeline, activities, reports, AI Assist, or chat) sees an explicit restriction notice instead of the workspace UI.

## Wave 4 — Client email (removed)

- The portal-to-client email feature (compose page, lead-detail shortcut, SMTP sender, delivery history, `/mail` API) was removed at the product owner's request.
- Migration `0014_remove_email` drops the `email_messages` table; the earlier `0011_email_messages` migration remains in history for databases that already applied it.
- Contact and lead email addresses remain normal CRM fields. AI Assist can still draft email text. The removed client-email feature is not coming back; account email for invitations, welcome messages, and mailbox tests is handled separately (see *Account email delivery*).

## Wave 5 — Today view and explainable AI insights ✅

- New `/today` work queue for Managers and Sales Agents: overdue follow-ups, work due within 24 hours, leads without recent contact, and at-risk deals. Every item links back to the record.
- `GET /ai/leads/{id}/next-action` returns one recommended action, channel, priority, due date, and the reasons behind it. The lead page shows this as a "Next best action" card with a one-click follow-up shortcut.
- `GET /ai/deal-risks` and `GET /ai/opportunities/{id}/risk` flag stalled deals, passed close dates, missing next steps, low confidence, and missing values. The pipeline shows "At risk" / "Watch" badges with the reasons in the tooltip.
- AI suggestions are rules-first, so they work with no model configured and remain explainable. An optional external model can add a short coaching note only.
- Provider layer in `app/services/ai_provider.py` supports any OpenAI-compatible endpoint (`AI_PROVIDER=openai`) and Ollama (`AI_PROVIDER=ollama`). Failures silently fall back to the rules.
- When a provider is configured, follow-up email drafts and conversation summaries use it; otherwise the existing deterministic text is returned.
- Role scoping is unchanged: agents see their own records, managers see their team, private notes are never used for manager-facing insights, and Superadmin still has no customer access.

**Migration:** none.

**Verification:** 37/37 backend tests, frontend lint and production build, and a browser check of the Today queue and lead next-action card.

## Wave 6 — Manager cockpit and call notes ✅

- New manager-only `/cockpit` page and `GET /cockpit` endpoint: forecast buckets, team workload, deal hygiene, coaching signals, and recent wins.
- The cockpit uses the same role scoping as the rest of the CRM. Managers see themselves, direct reports, and same-team members; private notes are excluded.
- New `/call-notes` page and `POST /ai/meetings/summarize` endpoint. A transcript becomes a short summary, key points, objections, and next actions.
- Follow-up tasks are optional. When the user asks for them, each task is assigned to the current user, linked to the selected lead or deal, and deduplicated against open tasks.
- The raw transcript is not stored. Only the tasks the user approves are written to the CRM.
- Rules remain the source of truth. An external model can improve the wording, but a failure silently falls back to the built-in rules.

**Migration:** none.

**Verification:** 37/37 backend tests, frontend lint and production build, and live API checks of the cockpit and call-summary endpoints.

## Wave 7 — Duplicate lead detection and merge ✅

- `GET /leads/{id}/duplicates` finds likely duplicates using explainable signals: same email, same phone number, same full name, and same company.
- Each candidate carries a score, a high/medium/low confidence label, and the reasons it matched. Detection is scoped exactly like the leads list.
- `POST /leads/{id}/merge` merges selected duplicates into the chosen lead. Activities and attachments move across, empty fields are filled, notes are appended, and duplicates are archived rather than deleted.
- The lead detail page shows a duplicate panel with per-record selection, a confirm step, and a link to open the candidate.
- Merges are audited with the merged IDs and the number of activities moved.

**Migration:** none.

**Verification:** 39/39 backend tests, frontend lint and production build.

## Wave 8 — Dedicated sign-in, self-service, and Superadmin monitoring ✅

- New dedicated `/login` page. Protected routes redirect unauthenticated visitors there, and the in-shell sign-in/sign-up modal and registration link are gone.
- Role-based landing after sign-in: Superadmin to the monitoring dashboard, Managers and Sales Agents to Today.
- Sales Agents get `/my-performance`: month metrics, momentum and streak, revenue trend, activity mix, pipeline by stage, recent wins, and a ranked focus list. It only reads the signed-in user's own records.
- Self-service `/profile`: update name, phone, and job title; change password (which signs out every session); view and revoke active sessions or sign out all other devices.
- Leads list now exports the current filtered view to CSV on the client.
- Superadmin `/admin` is restricted to `it_admin` and adds a Monitoring tab: database connectivity and latency, uptime, record counts, security signals, non-secret configuration, and live active sessions with per-session sign-out.
- User actions add account unlock and sign-out-all-sessions. Every action is written to the audit log.

**API:** `GET /dashboard/my-performance`, `PATCH /auth/me`, `POST /auth/sessions/revoke-others`, `POST /admin/users/{id}/unlock`, `POST /admin/users/{id}/revoke-sessions`, `GET /admin/sessions`, `POST /admin/sessions/{id}/revoke`, `GET /admin/system/health`.

**Migration:** none.

**Verification:** 42/42 backend tests, frontend lint and production build.

## Wave 9 — IT solutions and software distribution ✅

- Opportunities capture solution type, OEM/vendor, SKU/bundle, licence or device seats, contract term, renewal date, tender deadline, quote reference, and gross margin (`0016_it_solution_fields`).
- Pipeline is an IT **Solution pipeline** with solution-type/OEM/text filters, create and edit forms, renewal/tender calendar, risk reasons, and deep-link highlighting (`/pipeline?deal=<id>`).
- Leads convert directly into a linked solution opportunity from the lead detail page (`POST /leads/{id}/convert`).
- Risk scoring adds renewal urgency, tender deadlines, low margin, and missing quote signals.
- Renewal and tender alerts notify the owner and their own manager only; other teams and the Superadmin are excluded. The background scan and scheduler cover them.
- Workspace dashboards, team cockpit, reports, CSV exports, and my-performance include solution mix, renewal/tender counts, margin, solution-level performance, and renewal/tender rows.
- Notification preferences now have a dedicated settings page with in-app/email toggles and human-readable event labels.
- `GET /opportunities/renewals?days=180` returns scoped renewal and tender calendar items.

**Migration:** `0016_it_solution_fields`.

**Verification:** 50/50 backend tests, frontend lint and production build, and live API checks.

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

## Phase D — Role-specific dashboards and professional UI ✅

- Shared responsive sidebar/topbar shell with role-based navigation, global search, a notification centre, and WebSocket-driven in-app updates.
- IT Admin console (`/admin`): user creation/editing, activation, password resets, session revocation, invitations, teams, territories, security summaries, and audit-log monitoring.
- HR Admin dashboard: roster, hierarchy, workload indicators, and unassigned-user alerts.
- Sales Admin dashboard: pipeline, weighted forecast, revenue, win rate, source ROI, team performance, and high-risk deals.
- Sales Manager dashboard: team workload, follow-up compliance, conversion funnel, stalled deals, and coaching signals.
- Sales Agent dashboard: today's priorities, personal pipeline, recent customers, and follow-up alerts.
- Customer detail page with unified timeline, private/shared notes, structured interaction capture, activity completion, and attachment upload/download.
- Invitation acceptance page (`/accept-invite`) with first-login password setup.
- Saved lead views, loading skeletons, accessible forms, and mobile navigation.

**API:** `GET /dashboard/workspace`, `GET /dashboard/search`.

**Migration:** `0006_workspace_analytics`.

## Phase E — Reporting and business intelligence ✅

- Weekly, monthly, and quarterly report generation from role-scoped CRM data.
- Archived report records with an in-app report viewer and CSV export.
- Agent leaderboard, conversion funnel, win rate, average deal size, and sales-cycle duration.
- Performance by agent, lead source, and lost-deal reason.
- Deterministic AI improvement recommendations based on win rate, missed follow-ups, target attainment, source performance, and stalled deals.
- Revenue-versus-target tracking via `MONTHLY_REVENUE_TARGET`.
- Lost-deal reason capture on opportunities.

**API:** `/reports` (list, generate, read, CSV export, delete).

**Migration:** `0007_reports`.

## Phase F — Business-growth AI ⏳

Planned: prioritisation, next-best action, call intelligence, deal risk, coaching, admin insights.

## Phase G — Production security and reliability ⏳

Planned: refresh-token rotation, password reset, rate limiting, security headers, readiness checks, expanded tests.

## Phase G — Production hardening (December 2026)

- **Theme:** Emerald three-colour system (emerald brand, ink neutrals, mist surfaces) with a light/dark toggle, no-flash theme bootstrap, and CSS-variable remapping so existing utilities switch automatically.
- **Feedback UX:** Custom toast, confirm, and prompt provider with focus trap, Escape handling, role="dialog"/aria-modal, and typed validation. All browser alert/confirm/prompt calls replaced.
- **Error pages:** App Router not-found, error, and global-error pages with recovery actions and error references.
- **Sessions:** Refresh tokens are issued at login, hashed at rest, rotated on every /auth/refresh, and bound to revocable device sessions. Access tokens carry the session id, so revocation is immediate. The frontend refreshes once on a 401 with a single-flight request and falls back to sign-in.
- **Dual-device:** Each PC gets an independent session; the profile screen lists devices for every role and can revoke one device or all others.
- **RBAC/access:** Verified unauthenticated API calls are rejected, Superadmin cannot read customer data, and managers/agents remain owner-scoped.
- **Rate limiting:** Sliding-window limiter per IP with separate credential and general API buckets, X-RateLimit-* headers, and Retry-After on 429.
- **Security headers:** CSP, X-Frame-Options, nosniff, referrer/permissions policy, COOP/CORP, and production HSTS. Auth responses are no-store.
- **Passwords:** Shared policy enforces stronger production passwords while keeping local fixtures usable.
- **Database:** Explicit PostgreSQL pool sizing/LIFO reuse, guaranteed rollback on request failure, and migration 0017_performance_indexes for owner/status/stage/timeline query paths.
- **Verification:** 27/27 live hardening checks, 10/10 concurrency and rollback checks, backend/tests/test_rate_limit_and_headers.py, plus the existing suite (53 tests). Results are recorded in the retained QA reports.

## Account email delivery (December 2026) ✅

- **Per-user mailbox:** Every role, including the Superadmin, can configure an SMTP account under **Settings → Email** (`user_mail_accounts`, migration `0018_mail_accounts`). The API exposes `GET/PUT/DELETE /auth/mail-account` and `POST /auth/mail-account/test`.
- **Encrypted secrets:** SMTP passwords are encrypted with Fernet using a key derived from `SECRET_KEY`, never returned by the API, and re-entered if the application secret rotates.
- **Fallback relay:** If the sender has no mailbox, the workspace `SMTP_*` configuration is used. If neither exists, sending fails with a helpful message and the caller keeps working.
- **Invitations:** Creating an invitation emails the one-time activation link to the invitee. Delivery status (`email_sent_at` / `email_last_error`) is shown in the admin invitations table; the link is still shown once as a secure fallback. Failures never block invitation creation.
- **Welcome mail:** Directly created accounts receive a welcome email with the sign-in URL and a reminder that the password was provided by the Superadmin.
- **Guarded acceptance:** `POST /auth/invite/validate` checks the token before `/accept-invite` renders the setup form. Missing, expired, revoked, used, or already-registered tokens show an informational state instead.
- **Docs/config:** `backend/.env.example` documents the SMTP relay, and `backend/requirements-crm.txt` pins `cryptography`.
- **Verification:** 62 backend tests (including fake-SMTP delivery, fallback, encryption, mail-account CRUD, and invite acceptance), frontend lint and production build, and a dark-mode browser smoke test of the no-token invite page, Settings → Email save/remove, and the admin invitation email-status flow.

## Chat key backup and recovery (December 2026) ✅

- **Problem:** Chat keys were bound to one browser's `localStorage`; clearing storage or moving to a new device lost access to conversation history permanently.
- **Backup:** The chat key button opens **Back up chat key**. The browser derives an AES-GCM key from a user-chosen passphrase with PBKDF2-SHA256 (600,000 iterations) and wraps the chat secret. `GET/PUT/DELETE /chat/key-backup` stores or removes the opaque ciphertext, salt, IV, and iteration count in `user_chat_key_backups` (migration `0019_chat_key_backup`).
- **Recovery:** When a browser cannot unlock the key, `/chat` shows a restore banner and passphrase form. A correct passphrase writes the secret back to this browser and reloads the private key; a wrong passphrase leaves local state unchanged.
- **Management:** The same dialog can replace or delete the saved backup. Audit entries `chat.key_backup_saved` and `chat.key_backup_deleted` never include secret material.
- **Security boundary:** The passphrase never leaves the browser, so the server cannot decrypt the backup or chat history. There is deliberately no password reset for chat.
- **Verification:** 68 backend tests (six new backup lifecycle tests), frontend lint and production build, plus a browser round trip on a fresh agent account: save backup → remove the browser secret → reload → restore → chat unlocks. The test backup was deleted afterwards.

## Notification email delivery (December 2026) ✅

- **Gap:** Notification preferences offered an email channel, but nothing ever sent mail; only in-app rows were written.
- **Queue:** Every alert a user has enabled for email is written to `email_outbox` (migration `0020_email_outbox`) inside the same transaction as the in-app notification. The rendered subject, text, and HTML are stored, so retries cannot drift from the event that created them.
- **Worker:** A background task polls due rows every 30 seconds (`EMAIL_OUTBOX_INTERVAL_SECONDS`), sends off the event loop, and retries failures after 1, 5, 15, 60, and 180 minutes before marking the row failed. Each row is committed individually, so a crash or restart resumes cleanly and never loses a queued alert.
- **Channels:** In-app and email preferences are independent. Turning email on does not duplicate the bell entry, and turning in-app off suppresses only the in-app row. Events without an explicit dedupe window get a 60-second per-recipient throttle so a burst cannot send one email per record.
- **Sender:** The workspace relay is used when configured; otherwise the recipient's own mailbox sends the mail. If neither exists, the row retries with a clear "email delivery is not configured" message and business actions are unaffected.
- **Content:** Emails carry the alert title, body, a branded Emerald HTML shell, and an absolute deep link built from `FRONTEND_URL`; chat alerts never include message text.
- **UI:** Settings → Notifications now states whether email alerts will use the user's verified mailbox, an unverified saved mailbox, or need a mailbox/relay. The channel toggles use the Emerald accent.
- **Verification:** 78 backend tests (ten new outbox tests covering opt-in, email-only mode, duplicate suppression, throttling, successful delivery, backoff, attempt exhaustion, inactive recipients, and future retries), frontend lint and production build, and a live check where a queued alert was attempted by the running worker, failed with the expected configuration message, and was rescheduled.

## Export auditing and canonical routes (December 2026) ✅

- **Gap:** Report CSV downloads and the in-browser lead CSV export were untracked bulk reads, and `/leads` returned 404 for bookmarks and integrations.
- **Server-side lead export:** `GET /leads/export` applies the same owner scoping and `status`/`search`/`owner_id` filters as the list endpoint, caps output at 5,000 rows (flagged via `X-Export-Truncated`), and throttles each user to six exports a minute with `Retry-After`. It returns UTF-8 CSV with the row count in `X-Export-Rows`.
- **Audit trail:** Lead exports write `data.exported` and report downloads write `report.exported`, each recording actor, entity, row count, filters or period, and client IP. Both commit with the response-producing request and never include row data.
- **UI:** **Export CSV** now downloads the audited server file, shows progress while it streams, reports the row count, and notes that the export was recorded. Filters and search carry into the file.
- **CORS:** `X-Export-Rows`, `X-Export-Truncated`, and `Content-Disposition` are readable by the frontend.
- **Route:** `/leads` is now a supported alias that redirects (307) to `/` with the query string preserved, so filtered bookmarks and partner links keep working.
- **Verification:** 84 backend tests (six new scope, filter, cap, throttle, and audit tests), frontend lint and production build, plus live checks: `/leads?search=acme&status=qualified` redirects to `/?search=acme&status=qualified`; a manager export produced `data.exported` with 10 rows and the caller's IP; a qualified-only export recorded `status: qualified` and 3 rows; a report CSV download produced `report.exported` with 76 rows.

## Self-service password reset (December 2026) ✅

- **Gap:** Locked-out users had to wait for a Superadmin because the UI offered no reset flow and the public schemas had no routes.
- **Endpoints:** `POST /auth/forgot-password` always returns the same generic message, whether or not the email belongs to an active account. `POST /auth/reset-password/validate` lets the page greet the user by email, and `POST /auth/reset-password` completes the change.
- **Tokens:** Emailed links carry a 32-byte URL-safe token; only its SHA-256 hash is stored in `password_reset_tokens` (migration `0021_password_reset`). Links expire after `PASSWORD_RESET_EXPIRE_MINUTES` (default 60), work once, and a newer request retires older unused links.
- **Reset effects:** Completing a reset clears failed-login and lockout state, revokes every live session for the account, and consumes all outstanding reset links.
- **Delivery:** Reset mail always uses the workspace `SMTP_*` relay instead of the recipient's own mailbox, because the requester cannot sign in. If delivery fails, no usable token is stored; the user still sees the generic response and can retry or ask a Superadmin.
- **Auditing:** `auth.password_reset_requested` records the email, IP, and delivery outcome (`sent`, `failed`, `no_match`); `auth.password_reset_completed` records the actor, IP, and number of revoked sessions. Tokens and passwords never appear in audit details.
- **UI:** The sign-in page links to `/forgot-password`; both `/forgot-password` and `/reset-password` render outside the authenticated app shell. The reset page validates the link on load, shows the account email, and ends on a "Password updated" step.
- **Verification:** 93 backend tests (eight new reset tests covering hashed storage, generic unknown-email response, link retirement, failed delivery, validation, session revocation, lockout clearing, expiry, and inactive accounts), frontend lint and production build, plus a live browser run: an unknown email produced the generic card; a seeded single-use link reset a temporary account, showed "Password updated", and allowed an API sign-in with the new password; the token was marked used and `auth.password_reset_completed` was recorded. Temporary accounts, tokens, sessions, and audit rows were removed after the check.

## Separate integration and production branches (December 2026)

- **Branch model:** `main` is the integration branch and runs the full test suite on every push and pull request without deploying. `production` is the release branch and runs the identical suite, then migrations, the Render deploy, the API health check, and the Vercel deploy.
- **Promotion:** fast-forward `production` to the tested `main` commit (`git merge --ff-only main`) and push. The release history stays linear and only the tested commit ships.
- **Workflow:** `.github/workflows/ci.yml` now triggers on `main` and `production`, gates the deploy job on `refs/heads/production`, runs one production release at a time, and targets the optional `production` GitHub Environment for approvals.
- **Docs:** README development workflow and the free-deployment guide describe the branch model, first-run bootstrap on `production`, and branch protection recommendations.

## Repository cleanup (December 2026)

- **Removed dead code:** deleted the unrouted `backend/app/api/test.py` endpoint (never imported by `router.py` or `main.py`) and the empty accidental `backend/package-lock.json` inside the Python backend.
- **Untracked local artifacts:** `backend/ai_crm.db` (0 bytes) and `backups/ai-crm_pre_reset_20261204_204322.dump` (840 KB) are no longer committed. The local copies remain on disk, and `.gitignore` now excludes `backend/ai_crm.db` and `backups/`.
- **Removed historical test reports:** `docs/crm-test-report.md`, `docs/test-report-2026-11-28.md`, and `docs/phase-a-e-verification-report-2026-11-28.md`. The one cross-reference in `docs/prioritized-change-plan.md` was rewritten so no link dangles.
- **Kept in place:** all 21 active test modules (93 collected tests) and `backend/conftest.py`, because CI runs `pytest` on both branches; `backend/scripts/bootstrap_it_admin.py`, used by the deploy job; migrations; and the deployment/migration/docker docs linked from the README.
- **Dependency check:** no import, route registration, test, migration, Dockerfile, or workflow referenced any removed file. Backend suite still collects and passes; frontend lint, type check, and production build remain green.

## Swagger UI locked down (December 2026)

- **Gap:** `/docs`, `/redoc`, and `/openapi.json` were reachable without authentication on the deployed API, exposing the full endpoint and schema map.
- **Protection:** docs are served only when both `DOCS_USERNAME` and `DOCS_PASSWORD` are configured. Every request to the docs paths requires a signed-in documentation session; there is no Basic-auth fallback and no anonymous access. If either variable is missing, the docs routes are not registered at all and return 404 in every environment.
- **Branded sign-in:** `/docs-login` renders a Clarity/Emerald login page. Successful authentication issues a signed, HttpOnly, `SameSite=Strict` session cookie; `Secure` is set automatically behind HTTPS. Sessions expire after `DOCS_SESSION_MINUTES` (default 480) and are bound to a credential fingerprint, so changing either docs credential invalidates every existing session.
- **Abuse controls:** login attempts are throttled per IP with `DOCS_LOGIN_RATE_LIMIT` and `DOCS_LOGIN_WINDOW_SECONDS`; forms carry a short-lived signed CSRF token that must match its HttpOnly cookie. Failed passwords and CSRF tokens never echo back into the page.
- **Response hardening:** docs and login responses are `no-store`, `noindex`, frame-denied, and served with a restrictive CSP that allows only the Swagger UI/ReDoc CDN assets and inline bootstrap scripts.
- **Production default:** docs stay off unless `DOCS_ENABLED=true`; turning them on there also requires the credentials above. This is fail-closed, so a forgotten environment variable cannot reopen them.
- **Dev aid:** `/db-test` now returns 404 when `ENVIRONMENT=production`; it remains available in local development.
- **Custom paths:** `DOCS_PATH`, `REDOC_PATH`, and `OPENAPI_PATH` move the docs routes (for example `DOCS_PATH=/internal/api-docs-7f3a`); `DOCS_LOGIN_PATH` and `DOCS_LOGOUT_PATH` move the sign-in routes. The middleware protects whichever docs paths are registered. Obscurity is optional hardening on top of the session login, not a replacement for it.
- **Verification:** 116 backend tests pass, including credential gating, signed-session/CSRF validation, custom-path protection, login throttling, logout, and `/db-test` hiding. A local production-mode run confirmed anonymous docs requests redirect to the login page (or return 401 for API clients), the old `/docs` path returns 404 when moved, authenticated Swagger/ReDoc/OpenAPI responses return 200, and logout immediately invalidates the session.

## Sales Director role and company oversight (December 2026)

- **New corporate role:** `sales_director` (**Sales Director**, employee ID prefix `DIR`) sits above Manager. It reads and writes customer records across every business team, can assign records to any active business-role owner, and gets company-wide dashboard, cockpit, reports, and AI scope through the shared access helpers.
- **Privacy preserved:** Private notes remain author-only (including from the Sales Director), encrypted chat stays end-to-end encrypted and out of scope, and the Superadmin still cannot read customer records.
- **Oversight API:** `/oversight/filters`, `/oversight/performance`, `/oversight/audit-logs`, `/oversight/security/summary`, `/oversight/sessions` (list/revoke), `/oversight/users/{id}/revoke-sessions`, and `/oversight/authorization` are restricted to the Sales Director. Session revocation covers business users; Superadmin and other Sales Director sessions are protected.
- **Filtered reports:** `POST /reports/generate` accepts `team_id`, `manager_id`, or `agent_id` for the Sales Director, narrows the generated report scope without widening access, appends the filter label to the report title, and records the filters in `report.generated`.
- **Sign-in and provisioning:** `/auth/login` accepts a work email or an exact, case-insensitive trimmed full name (ambiguous duplicate names are rejected). `scripts/bootstrap_sales_director.py` provisions or resets the Sales Director account directly in the database with `DIRECTOR_EMAIL` / `DIRECTOR_PASSWORD` / `DIRECTOR_NAME` so the production password policy is not weakened.
- **Frontend:** `/oversight` provides Performance overview, Audit trail, Security & sessions, and Authorization tabs; `/reports` adds team/manager/individual filters for the Sales Director; `/admin` accepts the new role; navigation, guided tour, Info guide, and sign-in redirects recognize `sales_director`.
- **Verification:** Backend pytest suite, frontend ESLint, TypeScript typecheck, and production Next.js build pass.
