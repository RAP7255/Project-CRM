# Clarity AI CRM

Clarity is a full-stack, AI-assisted customer relationship management application. It helps sales teams manage leads, contacts, companies, opportunities, activities, reminders, and sales insights from one workspace.

The project uses a Next.js frontend, FastAPI backend, PostgreSQL database, SQLAlchemy, Alembic migrations, and Docker support.

## Features

### CRM workspace

- JWT sign-in, sign-out, dedicated `/login`, and protected API access; accounts are provisioned by the Superadmin
- Self-service password reset by emailed single-use link, plus admin-initiated resets
- Exactly three roles: Superadmin (accounts, logs, monitoring), Manager (team data), and Sales Agent (own data)
- Lead creation, search, filtering, status updates, and archiving
- Contact and company management with contact-to-company linking
- Opportunity pipeline with deal value, probability, expected close date, and drag-and-drop stages
- Activities for calls, emails, meetings, notes, tasks, and follow-ups
- Due-date tracking, completion state, notifications, and overdue reminders
- Dashboard metrics for leads, pipeline value, won revenue, opportunities, and follow-ups

### AI assistance

- A role-scoped **Today** queue: overdue follow-ups, work due soon, leads needing contact, and at-risk deals
- Explainable next-best-action for every lead, with reasons, channel, priority, and due date
- Deal-risk flags on the pipeline and in the work queue
- **Team cockpit** for managers: forecast, team workload, pipeline hygiene, coaching signals, and recent wins
- **Call notes** that turn a transcript into a summary, objections, next actions, and follow-up tasks
- **Duplicate lead detection** with an explained confidence score and a safe merge that keeps activity history
- Explainable lead scoring with hot/warm/cold classification
- Follow-up email drafting
- Conversation summaries and suggested next actions

Recommendations are rules-first and work without an external model. Set `AI_PROVIDER=openai` (any OpenAI-compatible endpoint) or `AI_PROVIDER=ollama` to let a model improve coaching notes, drafts, and summaries. If the provider fails, the CRM silently uses the built-in rules.

## Architecture

```text
Next.js + React frontend       http://localhost:3000
             │ REST API / JWT
             ▼
FastAPI backend                http://localhost:8000
             │
             ▼
PostgreSQL + Alembic migrations
```

## Repository layout

```text
Project-CRM/
├── frontend/                 # Next.js CRM interface
├── backend/
│   ├── app/                  # FastAPI routes, models, schemas, security
│   ├── migrations/           # Alembic migrations
│   └── tests/                # Backend regression tests
├── docs/                     # Module, Docker, and migration notes
├── docker-compose.yml        # Full containerized stack
└── .github/workflows/ci.yml  # GitHub Actions checks
```

## Prerequisites

- Python 3.11 or newer
- Node.js 22 or newer with npm
- PostgreSQL 14 or newer
- Git
- Docker Desktop (optional)

## Run locally

### 1. Create the PostgreSQL database

Start PostgreSQL, then create a database named `ai-crm`:

```powershell
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -h localhost -U postgres -c "CREATE DATABASE \"ai-crm\";"
```

Skip this command if it already exists.

### 2. Configure the backend

```powershell
cd E:\Project-CRM\Project-CRM\backend
Copy-Item .env.example .env
```

Edit `backend/.env`:

```env
DATABASE_URL=postgresql://postgres:YOUR_PASSWORD@localhost:5432/ai-crm
FRONTEND_URL=http://localhost:3000
ENVIRONMENT=development
SECRET_KEY=replace-with-a-long-random-secret-at-least-32-characters
ACCESS_TOKEN_EXPIRE_MINUTES=60
```

If your password includes URL-reserved characters such as `#`, `@`, `:`, `/`, or `%`, URL-encode it. For example, `#` becomes `%23`.

Create a virtual environment and install dependencies:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt -r requirements-crm.txt
```

### 3. Apply database migrations

For a fresh database:

```powershell
alembic upgrade head
```

For an existing database that already has the CRM tables from an earlier setup, register it without recreating tables:

```powershell
alembic stamp head
```

### 4. Start the backend

From `backend/` with the virtual environment active:

```powershell
uvicorn app.main:app --reload
```

Useful URLs:

- API documentation: `http://localhost:8000/docs` (branded sign-in at `/docs-login`; set `DOCS_USERNAME` and `DOCS_PASSWORD`; move the paths with `DOCS_PATH`/`OPENAPI_PATH`)
- Health check: `http://localhost:8000/api/v1/health`
- Database check: `http://localhost:8000/db-test` (development only; returns 404 in production)

### 5. Configure and start the frontend

Open a second terminal:

```powershell
cd E:\Project-CRM\Project-CRM\frontend
Set-Content .env.local "NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1"
npm install
npm run dev
```

Open `http://localhost:3000`. You are redirected to the dedicated `/login` page; there is no public sign-up. Accounts are created by the Superadmin through the admin console or a one-time invitation link. For local development, the frontend stores the session token in local storage.

### 6. Configure email delivery (optional)

Invitations and account emails are sent through the signed-in Superadmin's mailbox. Each user can add their own SMTP account under **Settings → Email**. Passwords are encrypted at rest and never returned by the API.

To use one shared relay instead, set the `SMTP_*` values in `backend/.env` (see `backend/.env.example`). If neither is configured, invitations are still created, the admin console shows the delivery error, and the one-time invite link remains available to share securely.

Notification alerts are emailed only for the events a user enables under **Settings → Notifications**. Each email is queued in the `email_outbox` table inside the transaction that creates the in-app alert, then delivered by a background worker with retries and backoff, so a mail outage never fails the business action. Delivery uses the workspace relay when configured and otherwise the recipient's own mailbox. Turn the worker off with `ENABLE_EMAIL_WORKER=false` when an external process handles the queue; tune the poll interval with `EMAIL_OUTBOX_INTERVAL_SECONDS`.

Password reset emails always use the workspace relay (`SMTP_*`), because the person requesting a reset cannot sign in and therefore cannot rely on their own mailbox settings. Reset links are stored only as SHA-256 hashes, expire after `PASSWORD_RESET_EXPIRE_MINUTES` (default 60), work once, and revoke the account's other sessions when used. Without a configured relay, users see the generic "check your inbox" message but no mail is sent; Superadmins can still reset passwords from `/admin`.

## Frontend routes

| Route | Purpose |
| --- | --- |
| `/login` | Dedicated sign-in page; no public registration |
| `/forgot-password` | Request a single-use password reset link by work email |
| `/reset-password` | Choose a new password from an emailed reset link |
| `/accept-invite` | One-time invitation acceptance and first password setup |
| `/` | Leads: create, search, filter, and advance leads |
| `/leads` | Canonical alias for the leads workspace; redirects to `/` and keeps query filters |
| `/leads/[id]` | Lead detail: timeline, next best action, duplicate detection and merge |
| `/dashboard` | Live sales KPIs, reminders, and notifications |
| `/cockpit` | Manager view of forecast, team workload, hygiene, and coaching |
| `/today` | Role-scoped work queue with next actions and deal risks |
| `/my-performance` | Sales Agent personal performance, momentum, and focus list |
| `/contacts` | Contacts and company records |
| `/pipeline` | Opportunity Kanban board and deal creation |
| `/activities` | Tasks, notes, calls, meetings, and follow-ups |
| `/chat` | Encrypted internal direct and group conversations |
| `/reports` | Generate, review, and export role-scoped sales reports |
| `/ai-assist` | Lead scoring, email drafts, and conversation summaries |
| `/call-notes` | Summarize a call and create linked follow-up tasks |
| `/settings` | Profile, security, sessions, mail account, and appearance settings |
| `/notification-settings` | Event and channel notification preferences |
| `/profile` | Redirects to profile and session controls in Settings |
| `/info` | Product guide and frequently asked questions |
| `/admin` | Superadmin console: accounts, monitoring, health, sessions, and audit logs |

The leads workspace is served at `/`; `/leads` is a supported alias that redirects there and forwards query filters, so bookmarks and integrations keep working. See [page coverage, open gaps, and free deployment setup](docs/coverage-and-free-deployment.md) before a pilot deployment.

## API modules

All application API routes are prefixed with `/api/v1`.

| Module | Base endpoint |
| --- | --- |
| Authentication | `/auth` |
| Leads | `/leads` (including `/{id}/duplicates` and `/{id}/merge`) |
| Contacts | `/contacts` |
| Companies | `/companies` |
| Opportunities | `/opportunities` |
| Activities | `/activities` |
| Dashboard | `/dashboard/summary` and `/dashboard/workspace` |
| My performance | `/dashboard/my-performance` |
| Manager cockpit | `/cockpit` |
| Administration | `/admin` (users, invites, teams, territories, audit, health, sessions) |
| Notifications | `/notifications` |
| AI assistance | `/ai` |

Use `http://localhost:8000/docs` for full request, response, and bearer-token authorization details. Swagger UI and the OpenAPI JSON are protected by a branded sign-in page at `/docs-login`; there is no Basic-auth prompt and no anonymous access. A successful sign-in creates a signed, HttpOnly session cookie that expires after `DOCS_SESSION_MINUTES` (default 480) and is invalidated automatically if `DOCS_USERNAME` or `DOCS_PASSWORD` changes. Login attempts are throttled per IP. If either credential is unset, the docs routes are not registered at all. The routes are configurable with `DOCS_PATH`, `REDOC_PATH`, `OPENAPI_PATH`, `DOCS_LOGIN_PATH`, and `DOCS_LOGOUT_PATH`.

## Verification

Backend:

```powershell
cd backend
pytest -q
alembic current
```

Frontend:

```powershell
cd frontend
npm run lint
npm run typecheck
npm run build
```

## Docker

Docker Compose starts PostgreSQL, FastAPI, and Next.js together.

```powershell
cd E:\Project-CRM\Project-CRM
Copy-Item .env.docker.example .env.docker
# Edit .env.docker with strong POSTGRES_PASSWORD and SECRET_KEY values.
Get-Content .env.docker | ForEach-Object {
  $name, $value = $_ -split '=', 2
  Set-Item -Path "Env:$name" -Value $value
}
docker compose up --build
```

After startup:

- Frontend: `http://localhost:3000`
- Backend API docs: `http://localhost:8000/docs` (sign in at `/docs-login`; set `DOCS_USERNAME` and `DOCS_PASSWORD`)

For production, keep PostgreSQL private, put the frontend and backend behind HTTPS, provide secrets through the deployment platform, and configure PostgreSQL backups. Swagger stays disabled in production unless `DOCS_ENABLED=true` is set together with `DOCS_USERNAME` and `DOCS_PASSWORD`. When enabled, it is protected by the docs login page and signed session cookie; no unauthenticated request reaches `/docs`, `/redoc`, or the OpenAPI JSON. Set `DOCS_PATH`/`OPENAPI_PATH` to non-obvious values if you also want to keep it off the default `/docs` path.

## Development workflow

1. Create a feature branch from `main`.
2. Add a reviewed Alembic migration for every database schema change.
3. Run backend tests, frontend linting, type-checking, and production build.
4. Commit and open a pull request into `main`.
5. Merge into `main`; GitHub Actions runs the full test suite but does not deploy.
6. Promote the tested commit to production with a fast-forward merge:

```powershell
git checkout production
git pull origin production
git merge --ff-only main
git push origin production
```

The same backend and frontend checks run on both branches. Only a push to `production` (or a manual run on that branch) applies migrations and deploys the API and frontend. See [branch model and free deployment](docs/coverage-and-free-deployment.md#branch-model).

## Additional documentation

- [Database migrations](docs/migrations.md)
- [Docker deployment](docs/docker.md)
- [CRM implementation phases](docs/)
