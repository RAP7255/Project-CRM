<div align="center">

# Clarity AI CRM

**An AI-assisted customer relationship workspace for modern sales teams.**

Manage leads, contacts, companies, pipeline, activities, and coaching insights — all from one clean, role-aware workspace.

[![CI](https://github.com/RAP7255/Project-CRM/actions/workflows/ci.yml/badge.svg)](https://github.com/RAP7255/Project-CRM/actions/workflows/ci.yml)
[![Next.js](https://img.shields.io/badge/Next.js-16.3.5-black?logo=nextdotjs)](https://nextjs.org)
[![React](https://img.shields.io/badge/React-19.2-61DAFB?logo=react&logoColor=black)](https://react.dev)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.141-009688?logo=fastapi)](https://fastapi.tiangolo.com)
[![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](https://www.python.org)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-14%2B-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org)

[Live app](https://claritycrmai.vercel.app) · [API health](https://project-crm-6r3u.onrender.com/api/v1/health) · [Documentation](#documentation-index)

</div>

---

## Table of contents

- [Live workspace](#live-workspace)
- [What is Clarity?](#what-is-clarity)
- [Highlights](#highlights)
- [Tech stack](#tech-stack)
- [Architecture](#architecture)
- [Roles and permissions](#roles-and-permissions)
- [User manual](#user-manual)
  - [Sign-in and onboarding](#sign-in-and-onboarding)
  - [Leads](#leads)
  - [Contacts and companies](#contacts-and-companies)
  - [Pipeline and opportunities](#pipeline-and-opportunities)
  - [Activities and follow-ups](#activities-and-follow-ups)
  - [Today queue](#today-queue)
  - [Dashboard](#dashboard)
  - [Manager cockpit](#manager-cockpit)
  - [My performance](#my-performance)
  - [Reports](#reports)
  - [AI assistance](#ai-assistance)
  - [Call notes](#call-notes)
  - [Internal chat](#internal-chat)
  - [Notifications and email](#notifications-and-email)
  - [Settings and profile](#settings-and-profile)
  - [Superadmin console](#superadmin-console)
  - [Info and help](#info-and-help)
- [Getting started](#getting-started)
  - [Prerequisites](#prerequisites)
  - [Quick start with Docker](#quick-start-with-docker)
  - [Manual local setup](#manual-local-setup)
  - [Creating the first Superadmin](#creating-the-first-superadmin)
- [Configuration reference](#configuration-reference)
- [API reference](#api-reference)
- [Security model](#security-model)
- [Testing and quality](#testing-and-quality)
- [Deployment](#deployment)
  - [Branch model](#branch-model)
  - [Free-tier stack](#free-tier-stack)
  - [One-time platform setup](#one-time-platform-setup)
  - [CI/CD pipeline](#cicd-pipeline)
- [Troubleshooting and FAQ](#troubleshooting-and-faq)
- [Project structure](#project-structure)
- [Known limitations and roadmap](#known-limitations-and-roadmap)
- [Contributing](#contributing)
- [Documentation index](#documentation-index)

---

## Live workspace

The live deployment at [claritycrmai.vercel.app](https://claritycrmai.vercel.app/login) is populated with a software and technology solutions company workspace: two realistic sales teams, their territories, customers, leads, pipeline, activities, attachments, reports, and encrypted conversations, so every role and feature can be viewed.

| Team | Territory | Role | Name | Email | Password |
| --- | --- | --- | --- | --- | --- |
| All teams | Company-wide | Sales Director | Anish Sontakke | `anish.sontakke@clarity.com` | `Anish@1234` |
| Enterprise Solutions | West India Enterprise | Manager | Ritesh Deshpande | `ritesh.deshpande@clarity.com` | `Ritesh@1234` |
| Enterprise Solutions | West India Enterprise | Sales Agent | Prachi Kumbhar | `prachi.kumbhar@clarity.com` | `Prachi@1234` |
| Enterprise Solutions | West India Enterprise | Sales Agent | Aryan Nikam | `aryan.nikam@clarity.com` | `Aryan@1234` |
| Enterprise Solutions | West India Enterprise | Sales Agent | Purva Patil | `purva.patil@clarity.com` | `Purva@1234` |
| Enterprise Solutions | West India Enterprise | Sales Agent | Tanvi Patil | `tanvi.patil@clarity.com` | `Tanvi@1234` |
| Enterprise Solutions | West India Enterprise | Sales Agent | Soham Mane | `soham.mane@clarity.com` | `Soham@1234` |
| Digital Transformation | South India Digital | Manager | Karan Khabale | `karan.khabale@clarity.com` | `Karan@1234` |
| Digital Transformation | South India Digital | Sales Agent | Omkar Bagade | `omkar.bagade@clarity.com` | `Omkar@1234` |
| Digital Transformation | South India Digital | Sales Agent | Audumbar Sawant | `audumbar.sawant@clarity.com` | `Audumbar@1234` |
| Digital Transformation | South India Digital | Sales Agent | Saish Patil | `saish.patil@clarity.com` | `Saish@1234` |
| Digital Transformation | South India Digital | Sales Agent | Shivraj Patil | `shivraj.patil@clarity.com` | `Shivraj@1234` |
| Digital Transformation | South India Digital | Sales Agent | Omkar Jadhav | `omkar.jadhav@clarity.com` | `Omkar@1234` |

- Sign in as the **Sales Director** to explore company-wide analytics, team/manager/individual performance filters, filtered reports, and the oversight console for audit review, authorization visibility, and active session management. The sign-in box accepts a work email or an exact full name (for example, `Anish Sontakke`).
- Sign in as a **Manager** to explore team-wide records, the Manager cockpit, reports, reminders, notification preferences, and the team's direct and group chats.
- Sign in as a **Sales Agent** to see the same team's data narrowed to the agent's own records, activities, reports, and chats.
- Records are scoped per team. Switching between the two teams shows the role-based visibility boundary.

> **Viewing-only access:** These shared workspace credentials are published so the live deployment can be reviewed. Do not enter real customer data. Rotate or remove these accounts before using Clarity for private work.

**Encrypted chat in a new browser:** Every seeded account has an encrypted chat-key backup protected by the shared recovery passphrase `ClarityChat!2026`. On `/chat`, the page shows a **Restore key** prompt when the browser does not hold that account's key: click **Restore key**, enter the passphrase, and submit; the page reloads automatically to decrypt the seeded direct and group conversations.

---

## What is Clarity?

**Clarity** is a full-stack, AI-assisted CRM for sales teams. It keeps the everyday sales workflow in one place: capture a lead, qualify it with explainable scoring, work it through a pipeline, log calls and follow-ups, and get coaching hints — without needing an external model to function.

The product is built around three principles:

1. **Role-scoped by default.** The Sales Director sees company-wide business data for analysis and oversight; managers see their team; agents see their own records. Private notes and encrypted chat are always author-only.
2. **Rules-first AI.** Recommendations, scores, and risk flags work out of the box. An AI provider is optional and only improves the wording.
3. **Safe, self-hostable, deployable on free tiers.** JWT auth, rotating refresh tokens, encrypted chat, audited exports, and a hardened API-docs surface.

> Clarity is suitable for demos, pilots, and internal evaluation on free hosting. Review the [security model](#security-model) and [known limitations](#known-limitations-and-roadmap) before storing real customer data.

---

## Highlights

| Area | What you get |
| --- | --- |
| 🧭 **Workspace** | Leads, contacts, companies, opportunities, activities, reminders, and dashboards in one shell |
| 🤖 **Explainable AI** | Next-best-action, lead scoring (hot/warm/cold), deal-risk flags, duplicate detection, call summaries, email drafts |
| 🛡️ **Roles & RBAC** | Superadmin, Sales Director (company-wide analytics and oversight), Manager, and Sales Agent with strict data scoping |
| 📊 **Company oversight** | Centralized team/manager/individual performance, filtered reports, audit review, authorization view, and session revocation for the Sales Director |
| 🔐 **Auth** | JWT access tokens + rotating refresh tokens, lockout, rate limiting, session management |
| ✉️ **Email** | Modern Clarity-branded, admin-editable templates, HTTPS delivery (Brevo or Resend) with SMTP fallback, self-service password reset, invitations, per-user mailboxes, and a transactional notification outbox with retries |
| 💬 **Encrypted chat** | End-to-end encrypted direct and group conversations with key backup and recovery |
| 📊 **Reporting** | Role-scoped reports, Sales Director team/manager/individual filters, CSV export, and audit logging |
| 🧾 **Audit** | Login, read/write, export, admin, and oversight events recorded for review; retained for at least one year |
| 📚 **Protected API docs** | Branded docs login, signed HttpOnly session cookie, CSRF, throttling, configurable paths, fail-closed |
| 🚀 **Free-tier deploy** | Neon (Postgres) + Render (API) + Vercel (frontend) with a two-branch CI/CD model |

---

## Tech stack

| Layer | Technology |
| --- | --- |
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4, Zod |
| Backend | FastAPI, Starlette, Pydantic v2, Uvicorn |
| Database | PostgreSQL 14+ in production, SQLite for quick local runs |
| ORM & migrations | SQLAlchemy 2, Alembic |
| Auth & crypto | PyJWT, `hashlib.scrypt` password hashing, `cryptography` for encrypted secrets/chat |
| Email | HTTPS API (Brevo or Resend) with SMTP workspace relay and per-user mailbox fallback |
| Realtime | WebSockets (internal chat) |
| Testing | pytest (backend), ESLint + TypeScript + production build (frontend) |
| Containers | Docker + Docker Compose |
| CI/CD | GitHub Actions |

---

## Architecture

```mermaid
flowchart LR
    U[Browser] -->|HTTPS| F[Next.js frontend<br/>Vercel]
    F -->|REST / JWT| B[FastAPI backend<br/>Render]
    B -->|SQLAlchemy| D[(PostgreSQL<br/>Neon)]
    B -->|HTTPS or SMTP| M[Email provider]
    B -->|optional| A[External AI provider]
```

```text
Next.js + React frontend        http://localhost:3000
             │  REST API / JWT
             ▼
FastAPI backend                 http://localhost:8000
             │
             ▼
PostgreSQL + Alembic migrations
```

- The frontend is a statically built Next.js app that talks to the API over HTTPS using a bearer token.
- The backend is stateless apart from the database; background jobs (scheduler + email outbox) run inside the process, so **run a single instance** unless you move those workers out.
- Database schema changes are versioned with Alembic and applied before each production release.

---

## Roles and permissions

Clarity has four active roles: **Superadmin**, **Sales Director** (corporate role above Manager), **Manager**, and **Sales Agent**. Business data is never unrestricted.

| Capability | 🟣 Superadmin | 🟤 Sales Director | 🟢 Manager | 🔵 Sales Agent |
| --- | :---: | :---: | :---: | :---: |
| Manage accounts, invites, teams, territories | ✅ | — | — | — |
| View monitoring, health, security summary, sessions | ✅ | ✅ (oversight) | — | — |
| Review audit logs for reads, writes, exports, and sign-ins | ✅ | ✅ (oversight) | — | — |
| View **all** business teams' customer data | ❌ | ✅ | ❌ | ❌ |
| View own team's customer data | — | ✅ (via company scope) | ✅ | — |
| View only own customer data | — | — | — | ✅ |
| Create / edit leads, contacts, deals, activities | — | ✅ | ✅ | ✅ |
| Manage / reassign records across teams | — | ✅ | Own team | — |
| Generate reports filtered by team, manager, or individual | — | ✅ | — | — |
| Revoke active business-user sessions (Superadmin/Director protected) | — | ✅ | Own sessions only | Own sessions only |
| See private notes by other users | ❌ | ❌ | ❌ | ❌ |
| Access the Manager cockpit | — | ✅ (company-wide) | ✅ | — |
| Access personal performance | — | — | — | ✅ |

**Important:** A Superadmin is a *system* role. It administers the workspace but **cannot read customer records**. The **Sales Director** role (`sales_director`, employee ID prefix `DIR-YYYY-NNNNN`) reads and writes company-wide business data for reporting, coaching, and oversight, but never sees private notes or encrypted chat plaintext. Account administration, password resets, invitations, and team management stay with the Superadmin. This is deliberate separation of duties. Legacy roles (`hr_admin`, `viewer`) are inactive and exist only for data compatibility.

---

## User manual

A route-by-route guide to the product. The same navigation appears in the app shell after sign-in.

### Sign-in and onboarding

- **`/login`** — Dedicated sign-in page. There is **no public sign-up**; accounts are provisioned by the Superadmin. Sign in with your work email or your exact full name.
- **`/accept-invite`** — Accept a one-time invitation and set your first password.
- **`/forgot-password`** — Request a single-use reset link to your work email.
- **`/reset-password`** — Choose a new password from an emailed link.

Access tokens are short-lived and refreshed automatically. Refresh tokens rotate on every use, so a stolen token can be used at most once before the chain breaks.

### Leads

- **`/`** — The leads workspace: create, search, filter, and advance leads.
- **`/leads`** — Canonical alias that redirects to `/` and preserves query filters (bookmarks and integrations keep working).
- **`/leads/[id]`** — Lead detail: timeline, next best action, duplicate detection, and safe merge.

**What you can do**

- Create a lead, assign an owner (within your role scope), and track status.
- Search and filter by status, owner, and other attributes.
- See an explainable lead score (hot / warm / cold) with reasons.
- Open a lead timeline of calls, emails, meetings, notes, and tasks.
- Detect likely duplicates with an explained confidence score and merge without losing activity history.

### Contacts and companies

- **`/contacts`** — Manage contacts and company records, link contacts to companies, and view empty states, long lists, and related records.

There is no separate `/companies` page; companies are managed from the contacts workspace.

### Pipeline and opportunities

- **`/pipeline`** — Kanban board of opportunities with drag-and-drop stages.

Each deal carries value, probability, expected close date, and stage. At-risk deals are flagged on the board and in the work queue.

### Activities and follow-ups

- **`/activities`** — Tasks, notes, calls, meetings, and follow-ups.

Track due dates, completion state, and overdue reminders. Private notes stay author-only — no oversight role can read them.

### Today queue

- **`/today`** — A role-scoped work queue that surfaces:
  - overdue follow-ups,
  - work due soon,
  - leads that need contact,
  - at-risk deals.

Every item comes with a recommended next action, channel, priority, and due date.

### Dashboard

- **`/dashboard`** — Live KPIs: leads, pipeline value, won revenue, open opportunities, and follow-ups, plus reminders and notifications. For the Sales Director this becomes a company-wide dashboard with team, manager, and agent breakdowns and a link to Company oversight.

### Manager cockpit

- **`/cockpit`** — Team view of forecast, team workload, pipeline hygiene, coaching signals, and recent wins. For the Sales Director the cockpit spans every business team.

### Company oversight

- **`/oversight`** — Sales Director console with four sections:
  - **Performance overview** — centralized company, team, manager, and individual metrics with team, manager, or individual filters.
  - **Audit trail** — filterable read/write/export/sign-in/oversight events; request bodies are redacted and retained for at least one year.
  - **Security & sessions** — active and deactivated users, failed sign-ins, locked/stale accounts, active sessions with device and IP metadata, and audited session revocation.
  - **Authorization** — role capability matrix and per-account visible-owner/write/manage/read-all flags.

The Sales Director can revoke business users' sessions and inspect security posture, while Superadmin and other Sales Director sessions are protected from revocation and account creation, invitations, password resets, and role assignment remain Superadmin-only. Private notes and end-to-end encrypted chat content are always excluded.

### My performance

- **`/my-performance`** — A Sales Agent's personal metrics, momentum, and focus list.

### Reports

- **`/reports`** — Generate, review, and export role-scoped reports to CSV. Exports are audited with actor and scope. The Sales Director can additionally filter generation and display by team, manager, or individual; the filter is stored in the report title and payload and recorded in the audit log.

### AI assistance

- **`/ai-assist`** — Ask Clarity Copilot, permission-aware CRM search, explainable lead scoring, context-aware follow-up email drafts, and conversation summaries.
- **`/call-notes`** — Turn a call transcript into a summary, key points, objections, sentiment, next actions, and linked follow-up tasks.

AI assistance works **offline with no API key** through the **Clarity Local Intelligence Engine (CLIE)**. Phase 1 combines deterministic CRM rules, local TF-IDF search, extractive call summarisation, lexicon sentiment, and small local JSON models (Copilot intent classification and lead/deal risk scoring). Every response exposes its `source`, `provider`, and `model_version` so the UI can distinguish rules, local models, CRM context, and optional external models.

- **Real-data scoring models:** the CLIE lead-conversion model is trained on the public X Education lead dataset (9,240 real leads; 84.6% holdout accuracy, 0.87 ROC AUC), and the CLIE deal-risk model is trained on the SALVIRT B2B won/lost dataset (448 real opportunities, CC-BY-4.0; 74.6% 5-fold CV accuracy, 0.78 ROC AUC). The Copilot intent classifier uses curated Clarity intent utterances because the labels are product-specific. Artifacts record dataset, source, license, and validation metrics for `/ai/status`.
- Ask Clarity only retrieves records inside the caller's role/team scope. Private notes stay author-only, and end-to-end encrypted chat is never indexed or summarised server-side.
- Local models are trained ahead of time by `backend/scripts/train_local_models.py`; the script downloads public training data into a gitignored cache, evaluates holdout and cross-validation metrics, and writes JSON artifacts. The runtime never trains and safely falls back to rules if an artifact is missing or corrupt.
- Optional local ONNX sentence embeddings activate only when `AI_EMBEDDING_MODEL_DIR` points to a local model directory and the optional `numpy`, `onnxruntime`, and `tokenizers` packages are installed. Otherwise search uses the built-in TF-IDF ranker.
- Optional external wording help remains off by default (`AI_PROVIDER=none`). Set `AI_PROVIDER=openai` (any OpenAI-compatible endpoint) or `AI_PROVIDER=ollama` to let a model improve coaching notes, drafts, and summaries. If the provider fails, the CRM silently falls back to local rules and models.
- Phase 2 retraining and evaluation on real Clarity CRM outcomes stays in CI/CD; the free-tier runtime only loads versioned artifacts.

### Internal chat

- **`/chat`** — End-to-end encrypted direct and group conversations with attachments and delivery state.

Messages are encrypted in the browser. A password-wrapped key backup lets you recover chat history on a new browser or device. The server never sees plaintext message content.

### Notifications and email

- **`/notification-settings`** — Choose which events alert you and through which channel.

In-app alerts are queued transactionally; email delivery runs through a background **outbox** with retries and backoff, so a mail outage never fails the business action. Invitations and account mail try the sender's own mailbox first when one is configured, then fall back to the workspace provider. Password-reset mail always uses the workspace provider because the requester cannot sign in.

Set `EMAIL_PROVIDER=brevo` (or leave it on `auto`) with `BREVO_API_KEY` and `EMAIL_FROM` to deliver over HTTPS. `auto` prefers Brevo, then Resend, and falls back to `SMTP_*` only when neither HTTPS provider is configured. Brevo can verify a single sender address, so it works without owning a domain; Resend requires a verified domain to reach recipients other than the account owner.

> On Render Free, outbound SMTP ports 25/465/587 are blocked. Use the HTTPS provider there; SMTP only works on a host that permits outbound SMTP.

Welcome, invitation, password-reset, notification, and mail-account-test emails all use modern Clarity-branded HTML layouts with the Clarity logo, emerald brand colors, and the support footer `support:- pilankarrajvardhan@gmail.com , 9146405670 copyright reserved Rajvardhan Pilankar`. The workspace sender display name defaults to `Administrator - Clarity` (override with `EMAIL_FROM_NAME`/`SMTP_FROM_NAME`; a legacy `Clarity CRM` value is treated as unset so upgraded deployments pick up the new default), and the logo is served from `<FRONTEND_URL>/clarity-logo.png` (override with `EMAIL_LOGO_URL`). Every message also gets an automatically generated plain-text alternative, so links and reset/invitation tokens remain readable in text-only clients and existing deliveries.

Superadmins can customize each template from **Admin → Email templates**: edit the subject and HTML body using the listed `{{variables}}`, preview with realistic sample values, send a test email, or reset a template to its default. Customized templates are stored in the `email_templates` table while the defaults stay versioned in the application; previews render in a sandboxed frame. Template validation allows safe email markup (tables, inline styles, images, HTTPS links) and rejects scripts, event handlers, iframes, style/object/form tags, and `javascript:`/`data:` URLs. Template updates, resets, and test sends are audited, and only IT Admin/Superadmin accounts can access these controls.

### Settings and profile

- **`/settings`** — Profile, security, active sessions, mail account, and appearance.
- **`/profile`** — Redirects to the profile and session controls in Settings.

You can sign out other sessions, rotate your password, and store your own SMTP credentials (encrypted at rest and never returned by the API).

### Superadmin console

- **`/admin`** — Accounts, invitations, email templates (edit, preview, test, reset), teams, territories, monitoring, health, sessions, and audit logs with time-range and date filters.

Superadmins provision all accounts. Re-running the bootstrap resets that account's password and clears any lockout.

The Sales Director viewing account can be provisioned (or reset) directly in the database with `backend/scripts/bootstrap_sales_director.py`, which sets the `sales_director` role and a `DIR-YYYY-NNNNN` employee ID without loosening the standard production password policy:

```powershell
cd backend
$env:DIRECTOR_EMAIL="anish.sontakke@clarity.com"
$env:DIRECTOR_PASSWORD="Anish@1234"
$env:DIRECTOR_NAME="Anish Sontakke"
.\venv\Scripts\python.exe scripts\bootstrap_sales_director.py
```

### Info and help

- **`/info`** — Product guide and frequently asked questions.

---

## Getting started

### Prerequisites

- **Python 3.11+**
- **Node.js 22+** with npm
- **PostgreSQL 14+** (or use SQLite for a quick local run)
- **Git**
- **Docker Desktop** (optional, for the containerized stack)

### Quick start with Docker

Docker Compose starts PostgreSQL, FastAPI, and Next.js together.

```powershell
cd Project-CRM
Copy-Item .env.docker.example .env.docker
# Edit .env.docker and set strong POSTGRES_PASSWORD and SECRET_KEY values.

Get-Content .env.docker | ForEach-Object {
  $name, $value = $_ -split '=', 2
  Set-Item -Path "Env:$name" -Value $value
}

docker compose up --build
```

Then open:

- Frontend: `http://localhost:3000`
- Backend health: `http://localhost:8000/api/v1/health`

See [Docker deployment](docs/docker.md) for details.

### Manual local setup

#### 1. Create the database

Start PostgreSQL and create a database (skip if it already exists):

```powershell
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -h localhost -U postgres -c "CREATE DATABASE \"ai-crm\";"
```

#### 2. Configure the backend

```powershell
cd backend
Copy-Item .env.example .env
```

Edit `backend/.env` with your own values:

```env
DATABASE_URL=postgresql://postgres:YOUR_PASSWORD@localhost:5432/ai-crm
FRONTEND_URL=http://localhost:3000
ENVIRONMENT=development
SECRET_KEY=replace-with-a-long-random-secret-at-least-32-characters
ACCESS_TOKEN_EXPIRE_MINUTES=60
```

If your password contains URL-reserved characters (`#`, `@`, `:`, `/`, `%`), URL-encode them (for example, `#` becomes `%23`).

Create a virtual environment and install dependencies:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt -r requirements-crm.txt
```

#### 3. Apply database migrations

Fresh database:

```powershell
alembic upgrade head
```

Existing database that already has the CRM tables:

```powershell
alembic stamp head
```

See [Database migrations](docs/migrations.md).

#### 4. Start the backend

```powershell
uvicorn app.main:app --reload
```

- Health check: `http://localhost:8000/api/v1/health`
- Database check: `http://localhost:8000/db-test` (development only; `404` in production)

#### 5. Configure and start the frontend

In a second terminal:

```powershell
cd frontend
Set-Content .env.local "NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1"
npm install
npm run dev
```

Open `http://localhost:3000`. You are redirected to `/login`. There is no public sign-up — create the first account with the bootstrap script below.

#### 6. Configure email delivery (optional)

The recommended setup is an HTTPS provider, which works on Render Free:

**Brevo (no domain required).** Brevo can verify a single sender address, so you can send from an inbox you already own:

1. Create a [Brevo](https://www.brevo.com) account (free plan includes 300 emails/day).
2. Under **Senders, Domains & Dedicated IPs → Senders**, add the address you want to send from and click the confirmation link Brevo emails you.
3. Under **SMTP & API → API Keys**, create a v3 API key.
4. Set these values in `backend/.env` (and in Render's environment for production):

```env
EMAIL_PROVIDER=brevo
BREVO_API_KEY=xkeysib-your-api-key
EMAIL_FROM=you@example.com
EMAIL_FROM_NAME=Administrator - Clarity
```

**Resend (verified domain).** Create a [Resend](https://resend.com) account, verify the domain you want to send from, then create an API key:

```env
EMAIL_PROVIDER=resend
RESEND_API_KEY=re_your_api_key
EMAIL_FROM=notifications@your-verified-domain.com
EMAIL_FROM_NAME=Administrator - Clarity
```

Resend's `onboarding@resend.dev` sender can only deliver to the address that owns the Resend account, so it is only useful for a quick pipeline test. Leave `EMAIL_PROVIDER=auto` to use whichever HTTPS key is configured (Brevo first, then Resend).

> A verified single sender is enough to get invitations delivered, but free-mail senders (Gmail, Outlook) are more likely to land in spam because the domain's DMARC policy cannot align with the provider. Add a domain to Brevo and switch `EMAIL_FROM` to it when you have one.
>
> If Brevo rejects the key with an unrecognised IP address, disable **Security → IP access restriction** (or allowlist the server's IP). Render Free has no static outbound IP, so allowlisting it is not reliable in production. The admin console reports this as "Brevo blocked this server's IP address".

SMTP still works as a fallback on hosts that allow it: set `SMTP_HOST`, `SMTP_FROM_EMAIL`, and the related `SMTP_*` values, leaving `EMAIL_PROVIDER=auto` or setting it to `smtp`. A Superadmin can also add a personal mailbox in Settings; it is tried first and the workspace provider is used if it fails. If no provider is configured, invitations are still created, the admin console shows the delivery error, and the one-time invite link remains available to share securely. Failed pending invitations can be re-sent from the admin console, which rotates the link.

### Creating the first Superadmin

The app does **not** auto-create accounts. Provision the first Superadmin with the bootstrap script. Set the variables in your shell for that run only:

```powershell
cd backend

$env:DATABASE_URL='postgresql://USER:PASSWORD@HOST:5432/DB?sslmode=require'
$env:BOOTSTRAP_ADMIN_EMAIL='admin@example.com'
$env:BOOTSTRAP_ADMIN_PASSWORD='choose-a-strong-password'
$env:BOOTSTRAP_ADMIN_NAME='Workspace Admin'

.\venv\Scripts\python.exe scripts\bootstrap_it_admin.py
```

Expected output:

```text
IT Admin created: admin@example.com role=it_admin active=True locked=False db_host=... db=...
```

The script creates the account if missing, or promotes/resets an existing one. Re-running it also **clears failed-login lockouts**. Then sign in at `/login`.

> In CI/CD, the same step runs as a one-time GitHub Actions job (see [One-time platform setup](#one-time-platform-setup)).

---

## Configuration reference

All backend settings are environment variables (see `backend/.env.example`). Never commit real secrets.

### Core

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_NAME` | `AI CRM API` | Display name in API metadata |
| `ENVIRONMENT` | `development` | `development`, `testing`, or `production` |
| `DATABASE_URL` | `sqlite:///./ai_crm.db` | Runtime database connection |
| `DATABASE_URL_UNPOOLED` | *(empty)* | Direct URL used by Alembic migrations (Neon) |
| `FRONTEND_URL` | `http://localhost:3000` | Frontend origin for links and CORS |
| `CORS_ORIGINS` | *(empty)* | Extra comma-separated allowed origins |
| `SECRET_KEY` | dev placeholder | Token/session signing — **replace in production** |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | Access-token lifetime |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `30` | Refresh-token lifetime |
| `ALLOW_PUBLIC_REGISTRATION` | `false` | Keep false; accounts are admin-provisioned |
| `INVITE_EXPIRE_HOURS` | `72` | Invitation lifetime |

### Security and auth

| Variable | Default | Purpose |
| --- | --- | --- |
| `MAX_FAILED_LOGINS` | `5` | Failed attempts before lockout |
| `LOCKOUT_MINUTES` | `15` | Lockout duration |
| `RATE_LIMIT_PER_MINUTE` | `120` | General per-minute API limit |
| `AUTH_RATE_LIMIT_PER_MINUTE` | `10` | Auth endpoint limit |
| `RATE_LIMIT_WINDOW_SECONDS` | `60` | Rate-limit window |
| `TRUST_PROXY_HEADERS` | `false` | Trust `X-Forwarded-*` from a reverse proxy |
| `SECURITY_HEADERS_ENABLED` | `true` | Emit security headers |
| `HSTS_SECONDS` | `31536000` | HSTS max-age |
| `PASSWORD_MIN_LENGTH` | `8` | Minimum password length |
| `PASSWORD_REQUIRE_COMPLEXITY` | `false` | Enforce complexity classes |
| `PASSWORD_RESET_EXPIRE_MINUTES` | `60` | Reset-link expiry |
| `COOKIE_SECURE` | `false` | Secure cookie flag (true on HTTPS) |
| `COOKIE_DOMAIN` | *(empty)* | Cookie domain override |

### API documentation (Swagger / ReDoc / OpenAPI)

| Variable | Default | Purpose |
| --- | --- | --- |
| `DOCS_ENABLED` | off in production | Must be `true` (with credentials) to serve docs in production |
| `DOCS_USERNAME` | *(empty)* | Docs login username — docs disabled if unset |
| `DOCS_PASSWORD` | *(empty)* | Docs login password — docs disabled if unset |
| `DOCS_PATH` | `/docs` | Swagger UI path |
| `REDOC_PATH` | `/redoc` | ReDoc path |
| `OPENAPI_PATH` | `/openapi.json` | OpenAPI schema path |
| `DOCS_LOGIN_PATH` | `/docs-login` | Branded login page path |
| `DOCS_LOGOUT_PATH` | `/docs-logout` | Logout path |
| `DOCS_SESSION_MINUTES` | `480` | Docs session lifetime |
| `DOCS_LOGIN_RATE_LIMIT` | `5` | Login attempts per window |
| `DOCS_LOGIN_WINDOW_SECONDS` | `300` | Login throttle window |

Docs are **fail-closed**: if either credential is missing, the docs routes are not registered at all. See [Security model](#security-model).

### Database pool

| Variable | Default |
| --- | --- |
| `DB_POOL_SIZE` | `10` |
| `DB_MAX_OVERFLOW` | `20` |
| `DB_POOL_TIMEOUT` | `30` |
| `DB_POOL_RECYCLE` | `1800` |

### AI (offline local models + optional external provider)

| Variable | Default | Purpose |
| --- | --- | --- |
| `AI_PROVIDER` | `none` | `none` for offline rules/local models, or optional `openai` (OpenAI-compatible) / `ollama` wording help |
| `AI_MODEL` | *(empty)* | Optional external model name |
| `AI_API_KEY` | *(empty)* | Optional external provider API key |
| `AI_BASE_URL` | *(empty)* | Optional external endpoint override |
| `AI_TIMEOUT_SECONDS` | `20` | Optional external request timeout |
| `AI_EMBEDDING_MODEL_DIR` | *(empty)* | Optional local directory containing `tokenizer.json` and `model.onnx` for ONNX search embeddings; leave empty for TF-IDF |

### Email

| Variable | Default | Purpose |
| --- | --- | --- |
| `EMAIL_PROVIDER` | `auto` | `auto`, `brevo`, `resend`, `smtp`, or `none`; `auto` prefers Brevo, then Resend, then SMTP |
| `BREVO_API_KEY` | *(empty)* | Brevo API key for HTTPS delivery (works with a verified sender address, no domain) |
| `RESEND_API_KEY` | *(empty)* | Resend API key for HTTPS delivery (requires a verified domain) |
| `EMAIL_FROM` | *(empty)* | Verified sender address (falls back to `SMTP_FROM_EMAIL`) |
| `EMAIL_FROM_NAME` | `Administrator - Clarity` | Sender display name (falls back to `SMTP_FROM_NAME`) |
| `EMAIL_LOGO_URL` | `<FRONTEND_URL>/clarity-logo.png` | Public HTTPS logo URL used in branded email templates |
| `EMAIL_API_URL` | *(provider default)* | HTTPS provider endpoint override |
| `EMAIL_API_TIMEOUT_SECONDS` | `15` | HTTPS provider timeout |
| `SMTP_HOST` | *(empty)* | Leave empty to run without the workspace relay |
| `SMTP_PORT` | `587` | SMTP port |
| `SMTP_USERNAME` | *(empty)* | SMTP user |
| `SMTP_PASSWORD` | *(empty)* | SMTP password |
| `SMTP_FROM_EMAIL` | *(empty)* | From address |
| `SMTP_FROM_NAME` | `Administrator - Clarity` | From name |
| `SMTP_USE_TLS` | `true` | STARTTLS (typically port 587) |
| `SMTP_USE_SSL` | `false` | Implicit TLS (typically port 465) |
| `SMTP_TIMEOUT_SECONDS` | `15` | SMTP timeout |

### Background jobs and other

| Variable | Default | Purpose |
| --- | --- | --- |
| `ENABLE_SCHEDULER` | `true` (off in testing) | Reminder/notification scheduler and audit retention pruning |
| `ENABLE_EMAIL_WORKER` | `true` (off in testing) | Email outbox worker |
| `EMAIL_OUTBOX_INTERVAL_SECONDS` | `30` | Outbox poll interval |
| `AUDIT_LOG_RETENTION_DAYS` | `365` | Audit retention; values below 365 are clamped to 365 |
| `ATTACHMENT_DIR` | `./uploads` | Attachment storage path |
| `ATTACHMENT_MAX_MB` | `10` | Max attachment size |
| `MONTHLY_REVENUE_TARGET` | `1000000` | Report target |

---

## API reference

All application routes are prefixed with `/api/v1`. Interactive docs are available only through the protected docs login.

| Module | Base endpoint | Notes |
| --- | --- | --- |
| Authentication | `/auth` | Login, refresh, logout, forgot/reset password |
| Leads | `/leads` | Includes `/{id}/duplicates` and `/{id}/merge` |
| Contacts | `/contacts` | Contact records |
| Companies | `/companies` | Company records |
| Opportunities | `/opportunities` | Pipeline deals |
| Activities | `/activities` | Tasks, notes, calls, meetings |
| Dashboard | `/dashboard/summary`, `/dashboard/workspace` | KPIs and workspace data (company-wide for the Sales Director) |
| My performance | `/dashboard/my-performance` | Agent metrics |
| Manager cockpit | `/cockpit` | Team forecast and coaching (company-wide for the Sales Director) |
| Reports | `/reports` | Role-scoped reports, CSV export, and Sales Director team/manager/individual filters |
| Company oversight | `/oversight` | Sales Director filters, centralized performance, audit logs, security summary, sessions, authorization |
| Notifications | `/notifications` | In-app alerts and preferences |
| AI assistance | `/ai` | Scoring, drafts, summaries |
| Chat | `/chat` | Encrypted conversations (WebSocket) |
| Administration | `/admin` | Users, invites, email templates, teams, territories, audit, health, sessions |
| System | `/health` | `GET /api/v1/health` and root `GET /health` |

**Authentication:** send `Authorization: Bearer <access_token>` on protected calls. Obtain tokens from `POST /auth/login` (accepts a work email or an exact full name, case-insensitive and trimmed); rotate them with `POST /auth/refresh`.

**Interactive docs:** `/docs`, `/redoc`, and the OpenAPI JSON are behind a branded login at `/docs-login`. A successful sign-in creates a signed, `HttpOnly`, `SameSite=Strict` session cookie. There is no Basic-auth prompt and no anonymous access. Paths and session lifetime are configurable (see the docs settings above).

---

## Security model

| Control | Implementation |
| --- | --- |
| Password storage | `scrypt` with per-password salt |
| Tokens | JWT access tokens + rotating refresh tokens |
| Sessions | Server-side device sessions, revocable per user; the Sales Director can revoke business users' sessions with an audit record (Superadmin and other Director sessions are protected) |
| Lockout | After `MAX_FAILED_LOGINS`, account locks for `LOCKOUT_MINUTES` |
| Rate limiting | Per-IP and per-account limits on auth and general traffic |
| RBAC | Superadmin (system), Sales Director (company-wide customer data + oversight), Manager (team), Sales Agent (own data) |
| Data scoping | The Sales Director reads and writes all business records without private notes; Managers are team-scoped and Agents are own-scoped; private notes are author-only |
| Chat | End-to-end encryption; server never sees plaintext; key backup/recovery |
| Secrets at rest | SMTP credentials encrypted; reset tokens stored as SHA-256 hashes |
| Email reset | Single-use links, expiry, revoke other sessions on use |
| API docs | Branded login, signed HttpOnly cookie, CSRF, throttling, configurable paths, fail-closed |
| Headers | CSP-restricted docs pages, `no-store`, `noindex`, frame-deny, HSTS |
| Audit | Logins, reads/writes, exports, admin, and oversight actions recorded and retained for at least one year; reviewable by the Superadmin and Sales Director |
| Registration | Disabled by default; accounts provisioned by Superadmin |

**Hardening checklist for production**

- Set a long random `SECRET_KEY`.
- Set `ENVIRONMENT=production`, `COOKIE_SECURE=true`, `PASSWORD_REQUIRE_COMPLEXITY=true`.
- Set `FRONTEND_URL` and `CORS_ORIGINS` to your exact frontend origin.
- Keep `ALLOW_PUBLIC_REGISTRATION=false`.
- Keep docs disabled unless needed; if enabled, set strong docs credentials and non-obvious paths.
- Use `TRUST_PROXY_HEADERS=true` only behind a trusted proxy (Render/Vercel).
- Back up the database and test restoration before storing real data.

---

## Testing and quality

**Backend**

```powershell
cd backend
pytest -q
alembic current
```

The backend suite covers authentication, RBAC, leads, duplicates, pipeline, activities, dashboards, cockpit, reports, notifications, email outbox, email templates, chat, chat-key backup, password reset, export audits, rate limits, security headers, docs auth, and the bootstrap script.

**Frontend**

```powershell
cd frontend
npm run lint
npm run typecheck
npm run build
```

`npm run typecheck` runs `next typegen && tsc --noEmit`, so Next.js route types (`PageProps`, `LayoutProps`) are generated before type-checking.

CI runs the same checks on every push and pull request to both `main` and `production`.

---

## Deployment

### Branch model

| Branch | Purpose | What runs on push / PR |
| --- | --- | --- |
| `main` | Integration and feature work | Backend `pytest`; frontend lint, type-check, build. **No deploy.** |
| `production` | Release branch | Same tests, then migrations, Render deploy, API health check, and Vercel deploy. |

Promote tested work from `main` to `production` with a fast-forward merge so history stays linear:

```powershell
git checkout main
git pull origin main
git checkout production
git pull origin production
git merge --ff-only main
git push origin production
```

Protect both branches: require CI checks, block force-pushes and deletions, and optionally require a pull request into `production`.

### Free-tier stack

| Service | Role | Notes |
| --- | --- | --- |
| **Neon Free** | Managed PostgreSQL | Use the **pooled** URL at runtime and the **direct** URL for migrations |
| **Render Free** | FastAPI container | Spins down when idle; no persistent disk; **SMTP ports 25/465/587 blocked** |
| **Vercel Hobby** | Next.js frontend | `NEXT_PUBLIC_API_URL` is baked in at build time |
| **GitHub Actions** | CI/CD | Tests on `main`; tests + deploy on `production` |

> Free tiers are for preview/demo, not an availability promise. Render Free has no persistent disk — do not rely on the local filesystem for attachments. Keep a single backend instance because the scheduler, email worker, and limiter are in-process.

### One-time platform setup

1. **GitHub** — Push the repo and confirm both `main` and `production` exist.
2. **Neon** — Create a project. Copy the **pooled** URL (runtime) and **direct** URL (migrations). Enable `sslmode=require`.
3. **Render** — Create a **Web Service** from `backend/` with Docker. Set the health check path to `/api/v1/health`. Copy the deploy hook URL and public service URL.
4. **Render environment** — Set at least:
   ```env
   DATABASE_URL=<Neon pooled URL>
   SECRET_KEY=<long random secret>
   ENVIRONMENT=production
   FRONTEND_URL=<Vercel production origin>
   CORS_ORIGINS=<same Vercel origin>
   COOKIE_SECURE=true
   PASSWORD_REQUIRE_COMPLEXITY=true
   DB_POOL_SIZE=2
   DB_MAX_OVERFLOW=3
   ENABLE_SCHEDULER=true
   TRUST_PROXY_HEADERS=true
   ```
   Keep `AI_PROVIDER=none` unless you deliberately configure a provider. Add `EMAIL_PROVIDER=brevo`, `BREVO_API_KEY`, and `EMAIL_FROM` for email (or Resend with a verified domain); do not rely on SMTP on Render Free.
5. **Vercel** — Create a project rooted at `frontend`. Set `NEXT_PUBLIC_API_URL=https://<your-render-service>.onrender.com/api/v1`. If GitHub Actions is the single deploy path, turn off Vercel's Git auto-deploy.
6. **GitHub secrets** (Settings → Secrets and variables → Actions → **Secrets**):
   - `DATABASE_URL` — Neon pooled URL (one-time Superadmin bootstrap).
   - `DATABASE_URL_UNPOOLED` — Neon direct URL (migrations).
   - `RENDER_DEPLOY_HOOK` — Render deploy hook URL.
   - `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID` — Vercel CLI credentials/IDs.
   - `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD` — initial Superadmin (first setup only).
7. **GitHub variables** (same screen → **Variables**):
   - `RENDER_API_URL` — Render origin, no trailing slash (e.g. `https://your-service.onrender.com`).
   - `BOOTSTRAP_ADMIN_NAME` — optional display name.
8. **First deploy** — Run **Actions → CRM CI → Run workflow**, select `production`, and enable the one-time `bootstrap_admin` option. This applies migrations, creates/promotes the Superadmin, and deploys. Later runs should leave it unchecked.

### CI/CD pipeline

```text
main push / PR        → backend pytest + frontend lint/typecheck/build (no deploy)
production push       → same checks
                      → alembic upgrade head (direct URL)
                      → [optional] bootstrap Superadmin
                      → trigger Render deploy
                      → poll /api/v1/health (up to 10 min)
                      → deploy frontend to Vercel
```

A failed check, migration, deploy, or health check fails the workflow. Only one production release runs at a time. See [branch model and free deployment](docs/coverage-and-free-deployment.md#branch-model).

---

## Troubleshooting and FAQ

<details>
<summary><strong>Login says "Invalid email or password" but the credentials are correct</strong></summary>

- Confirm the API and the bootstrap use the **same** database. A common cause is two different Neon databases (one in `.env`, one in Render's environment).
- Check that `DATABASE_URL` on Render points at the database that actually contains your account.
- Verify the email is lowercase and has no trailing spaces.
- Re-run the bootstrap against the correct database: it resets the password and clears lockouts.
</details>

<details>
<summary><strong>"Account is temporarily locked"</strong></summary>

After `MAX_FAILED_LOGINS` failed attempts, the account locks for `LOCKOUT_MINUTES` (default 15). Re-running the bootstrap clears the lock immediately.
</details>

<details>
<summary><strong>CORS error in the browser</strong></summary>

Set `FRONTEND_URL` and `CORS_ORIGINS` on the API to the exact frontend origin (no trailing slash), then redeploy/restart the API. `NEXT_PUBLIC_API_URL` on Vercel must include `/api/v1` and requires a **rebuild** after changes.
</details>

<details>
<summary><strong>API docs return 404</strong></summary>

Docs are fail-closed. Set both `DOCS_USERNAME` and `DOCS_PASSWORD`; in production also set `DOCS_ENABLED=true`. If you changed `DOCS_PATH`/`OPENAPI_PATH`, use those paths. There is no Basic-auth prompt — sign in at the docs login page.
</details>

<details>
<summary><strong>Vercel deploy fails with a nested "frontend/frontend" path</strong></summary>

The Vercel project already sets Root Directory to `frontend`, so the CI deploy step must run from the **repository root**, not from `frontend/`.
</details>

<details>
<summary><strong>TypeScript errors: cannot find <code>PageProps</code>/<code>LayoutProps</code></strong></summary>

Run `npm run typecheck` (which runs `next typegen` first) instead of calling `tsc` directly. Those helpers are generated by Next.js.
</details>

<details>
<summary><strong>Emails are not delivered on Render</strong></summary>

Render Free blocks SMTP ports 25/465/587. Configure an HTTPS provider instead. Brevo works without a domain: verify a sender address under **Senders, Domains & Dedicated IPs → Senders**, then set `EMAIL_PROVIDER=brevo`, `BREVO_API_KEY`, and `EMAIL_FROM` to that address. Resend is the alternative, but `EMAIL_FROM` must use a verified domain. Check **Admin → Monitoring → health** for the active `email_provider`, then confirm the sender is verified with that provider. If delivery still fails, use **Resend email** on the pending invitation; the admin console keeps a copyable one-time link even when email is unavailable.
</details>

<details>
<summary><strong>Chat history is missing on a new device</strong></summary>

Chat is end-to-end encrypted with a browser-local key. Use the key backup/recovery flow in the chat settings to restore access on a new browser or device.
</details>

---

## Project structure

```text
Project-CRM/
├── backend/
│   ├── app/
│   │   ├── api/            # FastAPI routers (auth, leads, contacts, pipeline, ...)
│   │   ├── core/           # config, database, security, access, docs auth, rate limit
│   │   ├── models/         # SQLAlchemy models
│   │   ├── schemas/        # Pydantic schemas
│   │   ├── services/       # business logic (AI, email, reports, ...)
│   │   └── main.py         # app factory, middleware, routes
│   ├── migrations/         # Alembic migrations
│   ├── scripts/            # operational scripts (Superadmin and Sales Director bootstrap)
│   ├── tests/              # pytest suite
│   ├── Dockerfile
│   └── .env.example
├── frontend/
│   ├── app/                # Next.js App Router pages
│   ├── components/         # UI shell, dialogs, feedback, theme
│   ├── lib/                # API client, helpers
│   ├── public/
│   └── package.json
├── docs/                   # migrations, Docker, deployment, roadmap, status
├── docker-compose.yml
├── .env.docker.example
└── .github/workflows/ci.yml
```

---

## Known limitations and roadmap

Clarity is actively evolving. Notable items before a real customer pilot:

- **MFA / SSO** are not yet implemented. Add MFA at least for Superadmins.
- **Audit export** is not yet available. Retention is enforced: logs are kept for at least 365 days (`AUDIT_LOG_RETENTION_DAYS`), and older rows are pruned by the scheduler.
- **Attachments** need durable object storage in production (Render Free has no persistent disk).
- **Free-tier hosting** is for demo/pilot use, not an uptime or data-residency guarantee.
- Some historical QA reports are snapshots; re-verify against the current UI.

See [implementation status](docs/implementation-status.md), [coverage and free deployment](docs/coverage-and-free-deployment.md), and the [consolidated roadmap](docs/consolidated-product-roadmap.md) for the full picture.

---

## Contributing

1. Create a feature branch from `main`.
2. Add a reviewed Alembic migration for every schema change.
3. Run backend tests and frontend lint, type-check, and build.
4. Open a pull request into `main`; CI runs the full suite (no deploy).
5. Merge into `main`, then promote to `production` via a fast-forward merge.

Keep commits focused and migrations backward-compatible — the pipeline applies migrations before replacing the running API.

---

## Documentation index

- [Database migrations](docs/migrations.md)
- [Docker deployment](docs/docker.md)
- [Coverage and free-tier deployment](docs/coverage-and-free-deployment.md)
- [Implementation status](docs/implementation-status.md)
- [Consolidated product roadmap](docs/consolidated-product-roadmap.md)
- [Prioritized change plan](docs/prioritized-change-plan.md)
- [AI phases](docs/phase-8-ai.md)
- [Missing features and gaps](MISSING_FEATURES.md)
- [Security audit](SECURITY_AUDIT.md)

---

<div align="center">

**Clarity AI CRM** — start with what matters today, not a wall of numbers.

</div>
