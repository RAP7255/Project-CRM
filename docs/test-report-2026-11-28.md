# Live API and Security Test Report

**Date:** 28 November 2026  
**Target:** local FastAPI server at `http://localhost:8000` and local PostgreSQL database  
**Test account:** `test1@gmail.com` (`test1`)

## Configuration issue fixed

The frontend registration requests were returning `404` because `frontend/.env.local` had:

```env
NEXT_PUBLIC_API_URL=http://localhost:8000
```

The backend routes are versioned under `/api/v1`, so it was corrected to:

```env
NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
```

Restart `npm run dev` after this change so Next.js reloads the environment variable.

## Results

| Area | Test | Result |
| --- | --- | --- |
| Service health | `GET /api/v1/health` | Pass (`healthy`) |
| Database | `GET /db-test` | Pass (`SELECT 1`) |
| Registration/login | `test1@gmail.com` registration and login | Pass |
| JWT authentication | `GET /auth/me` with test1 token | Pass |
| Companies | Create QA company | Pass |
| Contacts | Create QA contact linked to company | Pass |
| Leads | Create and move QA lead to `qualified` | Pass |
| Opportunities | Create QA deal and move it to `negotiation` | Pass |
| Activities | Create and complete QA follow-up | Pass |
| Dashboard | Read role-scoped dashboard summary | Pass |
| AI assist | Lead score, email draft, and conversation summary | Pass |
| Reminders | Read reminders endpoint | Pass |
| Authentication enforcement | No bearer token and invalid bearer token | Pass: both returned `401` |
| User isolation | Second sales representative requested test1’s protected lead | Pass: returned `404` |
| SQL injection | Login email payload containing `' OR 1=1 --` | Pass: returned `401` |
| CORS | Preflight from `https://evil.example` | Pass: returned `400`, origin not allowed |
| XSS rendering | Submitted script-tag payload; scanned React application | Pass: React renders text nodes safely and no `dangerouslySetInnerHTML` or `innerHTML` use was found |
| Backend regression tests | `pytest -q` | Pass: 2 tests passed |
| Frontend static checks | ESLint and TypeScript | Pass |

The live tests created clearly marked `QA` and `Security QA` records in the local database under test accounts. They are test data and can be archived through the CRM when no longer needed.

## Security assessment

The MVP has meaningful baseline controls:

- Passwords are hashed with `scrypt`.
- JWT-protected routes reject absent or invalid tokens.
- SQLAlchemy ORM query construction prevents the tested login SQL-injection payload from changing authentication behavior.
- CORS allows the configured local frontend origin rather than an arbitrary external origin.
- Ownership checks prevent one sales representative from reading another representative’s lead.
- The React UI does not use unsafe HTML rendering APIs, so script-tag text is escaped when rendered in the current frontend.

## Recommended improvements

### High priority before internet-facing deployment

1. Add rate limiting for login, registration, and all public endpoints to mitigate credential-stuffing and brute-force attacks.
2. Replace local-storage JWT persistence with short-lived access tokens plus secure, `HttpOnly`, `Secure`, `SameSite` refresh-token cookies.
3. Add refresh-token rotation, password-reset tokens, account lockout/throttling, and email verification.
4. Add secure HTTP headers through reverse-proxy configuration: CSP, HSTS, `X-Content-Type-Options`, `Referrer-Policy`, and clickjacking protection.
5. Enforce HTTPS in deployment and store `SECRET_KEY` and database credentials in the hosting provider’s secret manager.

### Important hardening work

1. Add an audit-log model for logins, role changes, record assignment, exports, and sensitive AI operations.
2. Add explicit input sanitization or validation rules for fields that may later be rendered in email, exports, rich text, or third-party integrations. React escaping protects the current UI, but API data can be consumed elsewhere.
3. Add file-upload scanning and strict allow-lists before enabling attachments.
4. Add pagination metadata, request IDs, structured logging, health/readiness checks, database backups, and monitoring.
5. Expand tests to include API integration coverage, browser end-to-end tests, role matrix tests, malformed JWTs, token expiration, security headers, and load tests.

### AI-specific safeguards before an external LLM integration

1. Require explicit user consent and document retention behavior before sending CRM data to an external provider.
2. Enforce role and record ownership checks before constructing any AI context.
3. Add prompt-injection defenses, structured tool/query validation, output audit logs, and human confirmation for any AI-triggered mutation.
