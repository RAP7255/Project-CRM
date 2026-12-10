# Clarity AI CRM — Bug Report

**Date:** 05 December 2026
**Build:** local `main` working tree, Alembic `0016_it_solution_fields`, Next.js dev server
**Scope:** Browser UI/UX audit (Chromium, 565×564 viewport), API evidence, database cross-checks
**Application code modified to fix bugs:** No — defects documented for triage; no functional changes were made during the audit.

---

## 1. Summary

| Severity | Count | IDs |
| --- | ---: | --- |
| Critical | 0 | — |
| High | 0 | — |
| Medium | 2 | D-01, D-02 |
| Low | 6 | D-03 … D-07, D-09 |
| Informational | 1 | D-08 |
| **Total** | **9** | |

All 160 API/security/business checks passed. Every defect below is confined to presentation, mobile layout, accessibility or console hygiene; none blocks a desktop core workflow.

---

## 2. Defect details

### D-01 — Create-lead modal submit is unreachable on short viewports

| Field | Value |
| --- | --- |
| **Severity** | Medium |
| **Module** | Leads |
| **Status** | Open |
| **Environment** | Viewport 565×564 (short laptop / landscape phone) |

**Steps to reproduce**
1. Sign in as a manager or agent.
2. Open **Leads** (`/`).
3. Click **+ New lead**.
4. Attempt to scroll to the **Create lead** button and click it.

**Expected:** The modal fits the viewport or scrolls so the primary action is always reachable.

**Actual:** The modal panel is 634 px tall inside a fixed `grid place-items-center` overlay with `overflow: visible`. The submit button sits at `y = 568` while the viewport is 564 px tall. Neither the overlay nor the page can scroll the button into view; only pressing Enter submits the form.

**Evidence**
- Measured: `overlay overflow-y = visible`, `scrollHeight = 634`, `clientHeight = 564`, submit `getBoundingClientRect().y = 568`.
- The same form works at normal desktop heights.

**Likely location:** `frontend/app/page.tsx:278-279`

**Suggested fix**
```tsx
// overlay
<div className="fixed inset-0 z-50 grid place-items-start overflow-y-auto bg-slate-950/40 p-4 sm:place-items-center">
  // panel
  <div className="my-8 w-full max-w-md rounded-2xl bg-white p-6 shadow-2xl">
```
Add `max-h-[calc(100dvh-2rem)] overflow-y-auto` to the panel as a second safety net.

---

### D-02 — Chat conversation list is inaccessible below the `md` breakpoint

| Field | Value |
| --- | --- |
| **Severity** | Medium |
| **Module** | Internal Chat |
| **Status** | Open |
| **Environment** | Width < 768 px |

**Steps to reproduce**
1. Sign in as a manager with at least one conversation.
2. Open **Internal chat** (`/chat`) at 565 px width.

**Expected:** A drawer, back button or stacked list/detail view lets the user select or start a conversation.

**Actual:** The sidebar (`aside`) is `display: none`. The content area shows only an empty **Direct message** pane; no conversation list, no new-conversation action and no way to navigate between threads.

**Evidence**
- `document.querySelector('aside')` exists but computed `display` is `none`.
- Visible text reduces to `Chat | Direct message`.

**Likely location:** `frontend/app/chat/page.tsx` (responsive classes and missing mobile drawer).

**Suggested fix:** Add a mobile header toggle that opens the existing conversation list as a full-screen drawer, plus a back button in the thread header; or switch to a stacked route (`/chat` list → `/chat/[id]` detail) below `md`.

---

### D-03 — Superadmin console polls endpoints forbidden to its role

| Field | Value |
| --- | --- |
| **Severity** | Low |
| **Module** | Superadmin / Notifications |
| **Status** | Open |

**Steps to reproduce**
1. Sign in as `nexus@clarity.com` (Superadmin).
2. Open `/admin` and inspect DevTools → Console/Network.

**Expected:** No failed requests; the bell is hidden for Superadmin or uses a security-scoped endpoint.

**Actual:** Every admin page issues `GET /api/v1/notifications?limit=8` and `GET /api/v1/notifications/unread-count`, both returning **403** because the notifications router is `business_only`. This produces repeated console errors and a dead bell control.

**Evidence:** Network panel shows both 403s on Overview, Monitoring, Invitations, Teams & territories and Audit log.

**Likely location:** `frontend/components/app-shell.tsx` (bell rendered for all roles); `backend/app/main.py` (notifications router dependency).

**Suggested fix:** Hide the notification bell for `it_admin`, or add a Superadmin-safe read-only notification endpoint.

---

### D-04 — Lead summary renders the owner as an internal ID

| Field | Value |
| --- | --- |
| **Severity** | Low |
| **Module** | Leads |
| **Status** | Open |

**Steps to reproduce**
1. Open any lead detail, e.g. `/leads/14`.
2. Read the **Lead summary** card.

**Expected:** `Owner: Ritesh Deshpande`

**Actual:** `Owner: User #2`

**Likely location:** `frontend/app/leads/[id]/page.tsx` (summary owner field), using `owner_id` instead of the hydrated owner name.

---

### D-05 — Timeline exposes raw enum names and database IDs

| Field | Value |
| --- | --- |
| **Severity** | Low |
| **Module** | Leads / Timeline |
| **Status** | Open |

**Steps to reproduce**
1. Open a converted lead (e.g. `/leads/14`).
2. Inspect **Customer timeline**.

**Expected:** Human labels such as “Record converted”, “Status: Converted”, “Opportunity: UI Validation Lead solution deal”.

**Actual:**
- Event title `RECORD.CONVERTED`
- Detail `Opportunity Id: 10`
- Detail `Owner Id: 2`
- Detail `Status: LeadStatus.CONVERTED`

**Likely location:** frontend timeline event label/detail formatting (lead detail and shared timeline component).

**Suggested fix:** Map event types and statuses through the same label dictionary used elsewhere; resolve opportunity/owner IDs to names server-side or via the loaded lookup lists.

---

### D-06 — First chat visit logs a 404 for the key endpoint

| Field | Value |
| --- | --- |
| **Severity** | Low |
| **Module** | Internal Chat |
| **Status** | Open |

**Steps to reproduce**
1. Clear site data or use an account that has never registered chat keys.
2. Open `/chat` and watch the network panel.

**Expected:** A clean bootstrap (200/204 empty state) with no console error.

**Actual:** `GET /api/v1/chat/keys/me` returns **404**; the UI recovers and key registration succeeds, but the error is logged.

**Likely location:** `frontend/app/chat/page.tsx` key bootstrap; `backend/app/api/chat.py` GET keys.

**Suggested fix:** Treat 404 as “no key yet” and suppress the console error, or return `204 No Content` when no key exists.

---

### D-07 — Modals lack dialog semantics and focus management

| Field | Value |
| --- | --- |
| **Severity** | Low |
| **Module** | Accessibility |
| **Status** | Open |

**Steps to reproduce**
1. Open any modal (lead, contact, deal, activity, admin user).
2. Inspect the markup and press Tab repeatedly; press Escape.

**Expected:** `role="dialog"`, `aria-modal="true"`, an accessible name, initial focus inside, focus trapped, Escape closes, background inert.

**Actual:** Plain `div` overlays; focus can move behind the modal; no Escape handling observed.

**Likely location:** shared modal wrappers in `frontend/app/page.tsx`, `pipeline/page.tsx`, `contacts/page.tsx`, `activities/page.tsx`, `admin/page.tsx`, `leads/[id]/page.tsx`.

**Suggested fix:** Extract a shared `Modal` component using a focus trap (or `<dialog>`), wire `aria-labelledby`, restore focus on close.

---

### D-08 — Canonical `/leads` path returns 404

| Field | Value |
| --- | --- |
| **Severity** | Informational |
| **Module** | Navigation |
| **Status** | Open |

**Steps to reproduce**
1. Enter `http://localhost:3000/leads` directly.

**Expected:** The leads list resolves, or redirects to `/`.

**Actual:** Next.js 404 page. The application’s Leads navigation item correctly targets `/`, so no in-app user is affected.

**Likely location:** `frontend/app` routing.

**Suggested fix:** Add `frontend/app/leads/page.tsx` that re-exports the list view, or a redirect to `/`.

---

### D-09 — Profile page does not expose sessions or profile editing

| Field | Value |
| --- | --- |
| **Severity** | Low |
| **Module** | My Profile |
| **Status** | Open |

**Steps to reproduce**
1. Open `/profile` as any role.

**Expected:** View/revoke active sessions; edit name, phone and job title (APIs exist and are permission-controlled).

**Actual:** Only the change-password form is rendered. Users cannot review or revoke their own sessions, and cannot edit their profile fields.

**Likely location:** `frontend/app/profile/page.tsx`.

**Suggested fix:** Render the existing `GET /auth/sessions` (or equivalent) list with revoke actions, and a profile form bound to the existing update endpoint; keep agent restrictions server-side.

---

## 3. Non-defects / expected behaviour (checked to avoid false positives)

| Observation | Verdict |
| --- | --- |
| Pipeline edit modal is 1,449 px tall at 565×564 | **Not a bug** — overlay scrolls; Save moves from y=1336 to y=451. |
| Contact edit modal extends below the fold | **Not a bug** — overlay scrolls and Save is reachable. |
| Admin “New user” modal is taller than the viewport | **Not a bug** — panel has internal scroll (`clientHeight 508`, `scrollHeight 1,036`). |
| Overdue follow-ups changed from 3 to 5 during the session | **Not a bug** — two reminders reached their due time; counts are time-dependent. |
| Chat shows “This browser can’t unlock your chat key” | **Expected** — E2E keys are device-bound; documented as a product limitation (see `MISSING_FEATURES.md`). |
| Dashboard “Total leads 9” vs DB 12 | **Expected** — three archived leads are excluded. |
| Report “Leads created 9” vs DB 12 | **Expected** — archived leads are excluded consistently. |

---

## 4. Recommended fix order

1. **D-01** and **D-02** before any mobile/pilot release.
2. **D-03** (console noise on the highest-privilege screen) and **D-07** (accessibility) in the next UI sprint.
3. **D-04**, **D-05**, **D-09** as UI polish.
4. **D-06**, **D-08** opportunistically.

After fixes, rerun the backend suite (`cd backend; .\venv\Scripts\python.exe -m pytest -q`) and repeat the browser checks described in this report. The one-off QA harness scripts were removed after the audit.

---

## 5. Evidence

- `FEATURE_TEST_RESULTS.xlsx` → **Defects** and **UI UX Checks** sheets.
- `FEATURE_TEST_RESULTS.xlsx` (defects and UI UX Checks sheets).
- Browser screenshots captured during the session under  
  `C:\Users\Rajvardhan Pilankar\.cache\opencode\browser-exports\...` (transient session artefacts).
- Network captures: PATCH `/opportunities/10 → 200`, POST `/reports/generate → 201`, DELETE `/reports/14 → 204`, PUT `/notifications/preferences → 200`, POST `/notifications/read-all → 200`, PATCH `/leads/10 → 200` (×2), PATCH `/contacts/3 → 200`, GET `/notifications → 403` for Superadmin.
