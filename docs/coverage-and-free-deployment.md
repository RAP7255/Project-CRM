# Page coverage and free-tier deployment

This guide reflects the 20 user-facing routes and code in the current working tree. The QA and gap reports dated 5 December 2026 are historical evidence, not a live re-check of this newer UI. Treat their open/closed labels as needing confirmation against the current app.

## Branch model

| Branch | Purpose | What runs on push / PR |
| --- | --- | --- |
| `main` | Integration and ongoing feature work | Backend `pytest`; frontend ESLint, TypeScript check, and production build. No deployment. |
| `production` | Production release branch | The identical test suite, then migrations, the Render deploy, an API health check, and the Vercel deploy. |

Promote tested work from `main` to `production` with a fast-forward merge so the release history stays linear:

```powershell
git checkout main
git pull origin main
git checkout production
git pull origin production
git merge --ff-only main
git push origin production
```

Protect both branches: require the CI checks on `main` and `production`, and block force-pushes and deletions. Optionally require a pull request on `production` for a release review; if you do, promote through that pull request instead of pushing directly. Optionally add required reviewers under **Settings → Environments → production**; the workflow already targets that environment.

## Current page map

| Area | Route(s) | Coverage in the implementation | Review focus |
| --- | --- | --- | --- |
| Sign-in and onboarding | `/login`, `/accept-invite` | Password sign-in, invitation validation and acceptance; no public signup flow | Expired/revoked invite, bad credentials, keyboard and small-screen layout |
| Leads | `/`, `/leads`, `/leads/[id]` | Search/filter/create, canonical `/leads` redirect, lead detail, timeline, scoring, duplicate review/merge | Short viewport create modal |
| Sales workspaces | `/dashboard`, `/today`, `/cockpit`, `/my-performance` | Dashboard, role-scoped queue, manager cockpit and personal metrics | Test each page as agent, manager and Superadmin; confirm unauthorized routes recover cleanly |
| Contacts and companies | `/contacts` | Contact and company lists, create/edit, linking | Empty states, long lists and narrow layout; there is no separate `/companies` page |
| Pipeline and activities | `/pipeline`, `/activities`, `/call-notes` | Opportunity stages/deals, work items and call summaries with follow-up tasks | Drag/drop keyboard alternative, overdue states, attachment failures |
| Collaboration | `/chat` | Internal encrypted chat, conversations, attachments and delivery state | Conversation selection on mobile; key recovery on a new browser/device; WebSocket reconnect |
| Reporting and assistance | `/reports`, `/ai-assist` | Role-scoped reports/CSV, lead scoring, drafting and summaries | Export audit trail, empty/error states, large reports; model/provider failure fallback |
| Account and preferences | `/settings`, `/notification-settings`, `/profile` | Profile, password, active sessions, mail account and notification preferences; `/profile` redirects to Settings security | Validate session revocation and encrypted SMTP credential storage; email event delivery is not the same as mail-account setup |
| Administration and help | `/admin`, `/info` | Superadmin account/security administration and product guidance | Superadmin cannot access customer routes; verify invitation and audit flows |
| App recovery | `not-found`, `error`, `global-error` | Not-found and runtime recovery pages | Trigger a bad URL and recoverable page error; verify recovery links |

## Gaps to close before inviting a pilot group

1. **Chat key portability (P0 in the earlier QA).** A browser-local key has no recovery path today. Design a password-wrapped backup or trusted-device pairing flow before users depend on chat history.
2. **Verify the mobile fixes in a browser.** The current chat code has a conversation drawer below the desktop breakpoint, and the lead modal now has a viewport height cap and scrolling. Recheck at 565×564 and below 768 px; also review create/edit dialogs on contacts, deals and activities.
3. **Canonical Leads link.** Add `/leads` as a redirect to `/` (or make it the canonical list route) so bookmarks and shared links work.
4. **Fresh accessibility pass.** Check keyboard focus, Escape, focus return, accessible names, contrast, zoom, and screen-reader dialog announcements across every modal. Shared feedback dialogs manage focus; page-level dialogs still need a control-by-control pass.
5. **Audit exports.** Add audit events to report CSV and lead data exports, including actor and export scope/row count.
6. **Notification email delivery.** SMTP account configuration and invite/welcome mail exist in the current tree. Verify which notification events actually send email; preference controls and transport configuration alone do not deliver every notification. Add retries/outbox and delivery logs if email alerts are required.
7. **Privileged login.** Self-service password reset is implemented; MFA and SSO are still pending. Define the recovery policy and add MFA at least for Superadmins before production use.
8. **Operations.** Define audit retention, backups/restore tests, attachment persistence, and error/uptime alerts. Free hosting is suitable for preview/demo, not customer data or an availability promise.

The D-01 and D-02 findings appear addressed in the current source: the lead modal is scrollable and chat has a mobile conversation drawer. D-03 and D-09 are also stale: the shell skips notification polling for `it_admin`, and `/profile` now redirects to Settings where profile and session controls exist. Lead detail now uses owner names and human-readable event titles for the examples cited in D-04/D-05. Re-run these checks before marking the historical reports closed. The UI itself was not browser-tested as part of this repository review.

## Free preview stack

Use GitHub Actions for CI/CD, Render Free for the FastAPI container, Neon Free for managed PostgreSQL, and Vercel Hobby for Next.js. These services are free under their current plans, subject to quotas and plan terms. This combination is for a personal preview/demo, not a production CRM: Render Free services spin down when idle, may restart, and have no persistent disk; Neon has monthly compute/storage/transfer limits; Vercel Hobby has usage limits and is restricted by its plan terms. Render also blocks outbound SMTP ports 25, 465 and 587. Do not store customer attachments on the Render filesystem; they will not persist across restarts. See [Render free service limitations](https://render.com/docs/free), [Neon free quotas](https://neon.com/docs/introduction/plans), and [Vercel Hobby plan](https://vercel.com/docs/plans/hobby).

### One-time platform setup

1. Push this repository to GitHub and confirm both `main` and `production` exist. Production deployments run only for pushes to `production` or a manual `workflow_dispatch` on `production`; `main` runs the same tests without deploying.
2. Create a Neon PostgreSQL project. Use its **pooled** connection URL for the running API and its **direct** URL for migrations. Enable SSL (`sslmode=require`) and allow GitHub Actions to connect for migrations. Create no production accounts until the migration and sign-in flow are verified.
3. Create a Render **Web Service** from the `backend` directory with Docker. Set its health check path to `/api/v1/health`; copy its deploy hook URL and public service URL.
4. Set Render environment values: `DATABASE_URL` (Neon pooled URL), a unique random `SECRET_KEY`, `ENVIRONMENT=production`, `FRONTEND_URL` (Vercel production origin), `CORS_ORIGINS` (that same exact origin), `COOKIE_SECURE=true`, `PASSWORD_REQUIRE_COMPLEXITY=true`, `DB_POOL_SIZE=2`, `DB_MAX_OVERFLOW=3`, and `ENABLE_SCHEDULER=true`. Set `TRUST_PROXY_HEADERS=true` only because Render is the trusted reverse proxy. Keep `AI_PROVIDER=none` unless a separate provider is deliberately configured. Do not set SMTP on Render Free; outbound SMTP is blocked there.
5. Create a Vercel project rooted at `frontend`. Set its production environment variable `NEXT_PUBLIC_API_URL` to `https://<render-service>.onrender.com/api/v1`. Turn off Vercel's Git auto-deploy if GitHub Actions is to be the single production deploy path.
6. In GitHub repository **Settings → Secrets and variables → Actions**, create these repository secrets:

   - `DATABASE_URL` — Neon pooled URL with SSL enabled, used by the one-time Superadmin bootstrap step.
   - `DATABASE_URL_UNPOOLED` — Neon direct URL with SSL enabled, used only by the migration step.
   - `RENDER_DEPLOY_HOOK` — Render service deploy hook URL.
   - `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID` — Vercel CLI credentials/IDs for the target production project.
   - `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD` — initial Superadmin credentials, needed only for first setup.

   Create the repository variables `RENDER_API_URL` (Render service origin, without a trailing slash) and optionally `BOOTSTRAP_ADMIN_NAME`. The `NEXT_PUBLIC_API_URL` value must also be set in Vercel's production project environment before the first deploy.

7. For the first deployment, create and push the `production` branch, switch to it in GitHub, then use **Actions → CRM CI → Run workflow**, select `production`, and enable the one-time `bootstrap_admin` option. This applies migrations, creates/promotes the initial Superadmin using the two bootstrap secrets, and deploys the services. Running this option again resets that account's password. Later deployments should leave it unchecked; the application has no public account signup.
8. Protect `main` and `production` with required CI checks and blocked force-pushes/deletions. Optionally require a pull request into `production` for release review. Ensure the migrations in this project are backward-compatible before deploying: the pipeline applies migrations before replacing the API container.

### Pipeline behavior

Every push and pull request to `main` or `production` runs backend `pytest`, frontend ESLint, TypeScript checking and a production build. A push to `production` (or manually dispatched run on `production`) waits for those checks, applies Alembic migrations using the direct Neon URL, optionally bootstraps the initial Superadmin when explicitly selected, triggers Render, polls the API health endpoint for up to ten minutes, and only then deploys the frontend to Vercel. A failed check, migration, API deployment/health check or frontend deployment fails the workflow. Only one production release runs at a time.

The workflow requires the secrets above before the first production run. It does not provision accounts, domains, backups or file storage. Back up the database independently and test restoration before storing any real records.
