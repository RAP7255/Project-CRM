# Clarity AI CRM: Consolidated Product Roadmap

**Status date:** 28 November 2026  
**Purpose:** Merge the original CRM implementation plan with the expanded product vision for private customer intelligence, manager/admin oversight, reporting, and sales AI.

## 1. Current delivery status

### Completed foundation

| Area | Delivered |
| --- | --- |
| Application foundation | Next.js frontend, FastAPI backend, PostgreSQL, SQLAlchemy, Docker Compose, GitHub Actions CI |
| Database | Initial Alembic migration, users, companies, contacts, leads, opportunities, activities, and notifications |
| Authentication | Password hashing, JWT access tokens, role primitives, protected API routes |
| Leads | Create, search, filter, update status, archive API, ownership-based access |
| Contacts and companies | Create, list, read, update APIs; contact-to-company links |
| Opportunities | Create, update, pipeline stages, amount, probability, close date, ownership controls |
| Activities | Calls, emails, meetings, notes, tasks, follow-ups, due dates, completion state |
| Dashboard | Lead totals, open/won/lost opportunities, pipeline value, won revenue, pending follow-ups |
| Notifications | In-app notification list/read state and overdue reminder query |
| AI assistance | Explainable lead score, email drafting, conversation summary and next actions |
| Frontend | Leads, pipeline, contacts/companies, activities, dashboard, and AI Assist screens |
| Quality | Backend regression tests, linting, TypeScript checks, live API/security smoke testing |

### Important current limitations

| Area | Current limitation |
| --- | --- |
| User onboarding | Public registration is still enabled; no IT-admin-only invitation flow |
| Teams and hierarchy | No teams, managers, territories, or organisational hierarchy |
| Privacy | Activities are ownership-scoped, but there is no explicit private-note versus shared-note model |
| Administration | No dedicated IT Admin, HR, or Sales Admin dashboard |
| Reporting | Dashboard metrics exist, but scheduled weekly/monthly/quarterly reports do not |
| Notifications | Notifications are not automatically created for all relevant CRM events and are not real-time |
| AI | AI is deterministic; no next-best-action, deal-risk prediction, coaching, or external LLM controls |
| Security | No refresh-token rotation, rate limits, password reset, audit logs, security headers, or session management |
| Testing | Basic tests are present; API integration, browser E2E, role matrix, load, and penetration testing remain |

## 2. Product direction and USP

### Product statement

> An AI sales-coaching CRM that tells agents what to do next, protects their private working notes, and shows managers exactly where revenue is being lost.

The product should be more than a contact database. Its differentiators are:

1. **Customer relationship memory** — every call, meeting, objection, promise, and next step is recorded against the customer.
2. **Private working intelligence** — agents can keep personal notes while shared CRM data remains visible to the right team members.
3. **Management visibility** — leaders can see workload, follow-up discipline, pipeline movement, conversion quality, and revenue risk.
4. **Actionable AI** — AI recommends actions, prioritizes deals, identifies risk, and coaches sales behaviour.
5. **Business insight reports** — weekly, monthly, and quarterly reports explain not only what happened but what should improve next.

## 3. Privacy and access policy

The new requirements create a necessary distinction between **private notes** and **shared records**.

| Record type | Agent | Manager | Sales Admin | IT/HR Admin |
| --- | --- | --- | --- | --- |
| Customer profile, lead, contact, opportunity | Assigned records | Team records | All | Configurable read-only access |
| Shared activity / shared note | Assigned records | Team records | All | Configurable read-only access |
| Private note | Author only | Not visible by default | Not visible by default | Not visible by default |
| Break-glass private-note access | N/A | Only with policy | Only with policy | Only with reason and audit trail |
| User/role/team management | No | Limited team controls | Limited sales controls | Full access |

Private notes must never be displayed in manager dashboards, exports, AI prompts, or reports unless a documented policy permits elevated, audited access.

## 4. Consolidated implementation plan

### Phase A — Secure multi-user administration

**Goal:** Replace public onboarding with controlled, enterprise-ready access.

Deliverables:

- Disable public registration in production.
- IT Admin dashboard for user creation, invitation, activation, deactivation, and password reset.
- Invitation-token workflow and first-login password setup.
- User roles: IT Admin, HR Admin, Sales Admin, Sales Manager, Sales Agent, Viewer.
- Teams, managers, territories, departments, and reporting hierarchy.
- User assignment/reassignment for leads, contacts, activities, and opportunities.
- Account/session history and audit logs.

New entities:

- `teams`, `user_teams`, `territories`, `user_invites`, `user_sessions`, `audit_logs`.

Success criteria:

- An IT Admin can onboard, remove, and assign users without database access.
- A disabled user cannot authenticate.
- Every permission or record-ownership change has an audit record.

### Phase B — Customer timeline, notes, and collaboration

**Goal:** Make each customer record a reliable history of every relationship event.

Deliverables:

- A unified activity timeline on lead, contact, company, and opportunity pages.
- Call, meeting, email, WhatsApp, demo, task, follow-up, note, and attachment record types.
- Fields for outcome, pain points, objections, budget signal, decision maker, next action, and follow-up date.
- Explicit visibility selection: `private` or `shared`.
- Private notes visible only to the author by default.
- Shared notes visible to permitted team members.
- Attachment upload validation and secure storage.

Success criteria:

- Every completed customer interaction is recoverable from the customer timeline.
- Private note content is absent from unauthorized API responses and reports.

### Phase C — Notification, reminder, and workflow automation

**Goal:** Prevent leads and opportunities from becoming stale.

Deliverables:

- Automatically create notifications when a lead/client is added, assigned, reassigned, updated, or converted.
- Notify admins when a new client is added; notify assigned agent and manager where relevant.
- Shared reminder creation by agents, managers, and admins according to role.
- Due, overdue, and escalation rules for follow-ups.
- Notification preferences by event and channel.
- Real-time in-app updates using WebSockets.
- Daily and weekly digest notifications.

Suggested escalation policy:

| Trigger | Agent | Manager | Admin |
| --- | ---: | ---: | ---: |
| New client created | Yes | Optional | Yes |
| Lead assignment/reassignment | Yes | Yes | Optional |
| Follow-up due | Yes | Optional | Optional |
| Follow-up overdue | Yes | Yes | Optional |
| High-value deal stalled | Yes | Yes | Yes |
| Deal won/lost | Yes | Yes | Yes |

### Phase D — Professional role-specific dashboards

**Goal:** Give each user the correct information without exposing irrelevant or private data.

#### IT Admin dashboard

- User, role, team, and invitation management
- Active/deactivated users and security events
- Audit-log monitoring and failed-login trends

#### HR Admin dashboard

- Employee roster, hierarchy, onboarding/offboarding
- Agent workload and activity indicators
- No access to private customer notes by default

#### Sales Admin dashboard

- Pipeline, revenue, forecast, conversion funnel, team and territory performance
- New client notifications and high-risk deal alerts

#### Sales Manager dashboard

- Team workload, follow-up compliance, stalled deals, conversion funnel, coaching signals

#### Sales Agent dashboard

- Today’s priorities, my follow-ups, pipeline, personal goals, recent customers, AI next-best actions

UI requirements:

- Shared professional sidebar/topbar across all routes
- Role-based navigation
- Global search, saved filters, custom views, accessible forms, loading skeletons, and responsive mobile layouts
- Charts for revenue trend, funnel, source ROI, team performance, and forecast

### Phase E — Reporting and business intelligence

**Goal:** Deliver scheduled insights, not only operational dashboards.

#### Weekly reports

- Leads created/contacted, meetings completed, follow-ups completed/missed
- Pipeline movement, new opportunities, won/lost deals, revenue
- Agent activity leaderboard and immediate risks

#### Monthly reports

- Revenue versus target, conversion funnel, win rate, average deal size, sales-cycle duration
- Performance by agent, team, lead source, industry, and territory
- Lost-deal reasons and AI improvement recommendations

#### Quarterly reports

- Revenue growth, forecast accuracy, strategic customer and segment trends
- Team/territory performance, hiring/coaching needs, acquisition trends, major risks

Delivery methods:

- Dashboard view, scheduled email, CSV/XLSX export, PDF export, and report archive.

### Phase F — Business-growth AI

**Goal:** Use CRM data to increase conversion and improve sales execution.

#### Lead prioritization

- Weighted lead score using activity, source, industry, profile completeness, engagement, value, and aging.
- Hot/warm/cold classification plus explainable scoring reasons.

#### Next-best action

- Recommended action, channel, timing, follow-up date, and explanation for each lead/deal.
- Examples: call today, send proposal, request decision-maker meeting, re-engage inactive buyer.

#### Call and meeting intelligence

- Extract summary, requirements, pain points, objections, budget, sentiment, decision maker, competitor mentions, and actions.
- One-click conversion of actions into reminders/tasks.

#### Deal-risk prediction

- Flag stalled deals, missed follow-ups, passed close dates, declining engagement, unresolved objections, and missing decision makers.

#### Agent coaching

- Personal, private observations on response speed, follow-up consistency, proposal-to-win conversion, and source/segment strengths.

#### Admin insights

- Best sources by revenue, strongest industries, recurring lost-deal reasons, team coaching needs, forecast risk, and expansion opportunities.

AI safeguards required before external-model adoption:

- Consent and data-retention policy
- Ownership/role filtering before context construction
- Prompt-injection controls and structured output validation
- Human confirmation before any mutation
- AI request/output audit logging

### Phase G — Production security and reliability

**Goal:** Make the CRM safe for real business data.

Deliverables:

- Refresh-token rotation with secure `HttpOnly`, `Secure`, `SameSite` cookies
- Password reset, email verification, session/device management, login throttling, and account lockout rules
- Rate limiting, request IDs, structured logs, security headers, CSP, HTTPS enforcement
- Automated database backups, restore drills, monitoring, error tracking, and readiness checks
- File validation and malware scanning before attachments
- Expanded API, integration, browser E2E, role-matrix, load, and security test coverage

## 5. Recommended delivery order

| Priority | Scope | Why it comes first |
| --- | --- | --- |
| 1 | IT Admin onboarding, teams, user assignment, audit logs | Required for secure multi-user CRM operation |
| 2 | Shared/private notes and unified customer timeline | Core relationship-management value and privacy requirement |
| 3 | Notifications, reminders, escalation workflow | Prevents lead leakage and enables manager oversight |
| 4 | Role-specific dashboards and professional UI redesign | Makes the system useful for agents, managers, HR, and admins |
| 5 | Weekly/monthly/quarterly reporting | Converts operating data into measurable improvement |
| 6 | Next-best action and deal-risk AI | Creates the strongest business-growth USP |
| 7 | Call intelligence and agent coaching | Adds high-value sales enablement once quality data exists |
| 8 | Production hardening, monitoring, and scale tests | Required before broader deployment |

## 6. First major improvement release

The recommended next release is:

> **Admin-managed accounts, organisation hierarchy, private/shared notes, a complete customer timeline, reminder escalation, and manager dashboard.**

This release changes the current MVP from a capable individual CRM into a secure, multi-user sales operating system. It also creates the clean historical data needed for reliable AI coaching and business reporting.
