<div align="center">

# Clarity

### The AI-assisted CRM workspace for modern sales teams

Capture leads, qualify smarter, close faster, and keep every customer conversation in one clean, secure workspace.

[![Live App](https://img.shields.io/badge/Live_App-claritycrmai.vercel.app-047857?style=for-the-badge&logo=vercel&logoColor=white)](https://claritycrmai.vercel.app/login)
[![CI](https://github.com/RAP7255/Project-CRM/actions/workflows/ci.yml/badge.svg)](https://github.com/RAP7255/Project-CRM/actions/workflows/ci.yml)
[![Next.js](https://img.shields.io/badge/Next.js-16-black?style=for-the-badge&logo=nextdotjs)](https://nextjs.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.141-009688?style=for-the-badge&logo=fastapi)](https://fastapi.tiangolo.com)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-14%2B-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://www.postgresql.org)

[**Open Live Workspace →**](https://claritycrmai.vercel.app/login) &nbsp;·&nbsp; [API Health](https://project-crm-6r3u.onrender.com/api/v1/health)

</div>

---

## Experience Clarity Live

The live workspace is populated with a realistic B2B sales dataset. Sign in with one of these two accounts to explore the product:

| Role | Name | Work Email | Password | What You Can Explore |
| --- | --- | --- | --- | --- |
| **Manager** | Ritesh Deshpande | `ritesh.deshpande@clarity.com` | `Ritesh@1234` | Enterprise Solutions team, manager cockpit, pipeline, reports, reminders, and team chats |
| **Sales Agent** |Audumbar Sawant | `audumbar.sawant@clarity.com` | `Audumbar@1234` | Own leads, opportunities, activities, Today queue, performance, reports, and chats |

> **Viewing-only workspace.** No real customer data is stored. Sign in with the work email or full name.

---

## Feature Highlights

| | |
| --- | --- |
| 🎯 **360° Sales Workspace** | Leads, contacts, companies, opportunities, activities, attachments, reminders, and dashboards in one place. |
| 🧠 **Explainable AI** | Lead scoring, next-best actions, deal-risk flags, duplicate detection, call summaries, and email drafts. |
| 📈 **Pipeline & Forecasting** | Visual opportunity stages, deal values, close dates, win/loss insights, and revenue forecasting. |
| 🧭 **Manager Cockpit** | Team performance, pipeline health, follow-up visibility, and coaching context at a glance. |
| 🔐 **Role-Aware Access** | Managers see their team; agents see their own work. Private notes stay author-only. |
| 💬 **Encrypted Chat** | Direct and group conversations with end-to-end encrypted messages. |
| ✉️ **Modern Email** | Branded, admin-editable templates for invitations, welcome, password reset, notifications, and mail checks. |
| 📊 **Reports & Audit Trails** | Role-scoped reports, CSV exports, and auditable activity history. |
| ⚡ **Today Queue** | Prioritized tasks, follow-ups, stale deals, and reminders so the next action is always clear. |
| 🛠️ **Admin Console** | Accounts, invitations, teams, territories, email templates, monitoring, sessions, and audit logs. |

---

## How It Works

1. **Capture** — Add leads, contacts, and companies with built-in duplicate checks.
2. **Qualify** — Score leads and surface next-best actions with explainable, rules-first AI.
3. **Convert** — Turn qualified leads into opportunities and move them through your pipeline.
4. **Execute** — Log calls, tasks, meetings, notes, and follow-ups from one workspace.
5. **Collaborate** — Share context through encrypted chat and branded email notifications.
6. **Improve** — Review dashboards, manager insights, performance filters, and reports.

> Clarity's AI works offline out of the box. An external AI provider is optional and only enriches wording.

---

## Flow Diagram

### Sales Workflow

```mermaid
flowchart LR
    A["Lead captured"] --> B["AI scoring and duplicate check"]
    B --> C{"Qualified?"}
    C -->|"Nurture"| D["Follow-up queue"]
    D --> B
    C -->|"Yes"| E["Opportunity created"]
    E --> F["Calls, tasks, notes and meetings"]
    F --> G["Pipeline review and forecast"]
    G --> H["Close won or lost"]
    F --> I["In-app and email notifications"]
    E --> J["Encrypted team chat"]
```

### Platform Flow

```mermaid
flowchart LR
    U["Web browser"] -->|HTTPS| FE["Next.js frontend"]
    FE -->|REST API| BE["FastAPI backend"]
    BE --> DB[("PostgreSQL")]
    BE --> AI["Explainable AI engine"]
    BE --> EM["Email delivery"]
    BE --> CH["Encrypted chat"]
```

---

## Tech Stack

| Layer | Technology | Purpose |
| --- | --- | --- |
| **Frontend** | Next.js 16, React 19, TypeScript, Tailwind CSS 4, Zod | Fast, responsive role-aware workspace |
| **Backend** | FastAPI, Python 3.11, Pydantic, SQLAlchemy, Alembic | REST API, business logic, validation, and migrations |
| **Database** | PostgreSQL (production), SQLite (local development) | Reliable relational persistence |
| **AI** | Rules-first explainable engine, local insights, optional external LLM | Scoring, recommendations, risk flags, summaries |
| **Realtime** | WebSockets | Encrypted direct and group chat |
| **Email** | HTTPS transactional email with SMTP fallback | Invitations, resets, notifications, and branded templates |
| **Quality** | pytest, ESLint, TypeScript, production build | Automated backend and frontend verification |
| **DevOps** | Docker, GitHub Actions, Vercel, Render, Neon | Containerized development and automated cloud delivery |

---

## Project Structure

```text
backend/    FastAPI API, AI services, reports, email, chat, migrations, tests
frontend/   Next.js app, UI components, API client, and styling
docs/       Product notes and architecture references
```

---

## Quality & Delivery

- Automated backend tests plus frontend lint, type-check, and production build.
- GitHub Actions validates every change on `main` and `production`.
- Production releases deploy the API and web app after checks pass.

<div align="center">

**Clarity — clearer pipeline, faster follow-ups, better decisions.**

[Open the live workspace](https://claritycrmai.vercel.app/login)

</div>
