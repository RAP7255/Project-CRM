# Phase 1: Foundation

This release establishes the AI CRM's technical base.

## Included

- Next.js frontend and FastAPI backend structure
- CORS configuration between local services
- PostgreSQL-compatible SQLAlchemy model layer (SQLite works locally by default)
- Initial CRM entities: users, companies, contacts, leads, and opportunities
- Versioned API namespace: `/api/v1`
- Health endpoint: `GET /api/v1/health`

## Local setup

1. In `backend`, create a virtual environment and install `pip install -r requirements.txt -r requirements-crm.txt`.
2. Copy `.env.example` to `.env`; use a PostgreSQL URL when ready for shared development.
3. Run `uvicorn app.main:app --reload` from `backend`.
4. In `frontend`, run `npm install`, set `NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1` in `.env.local`, then run `npm run dev`.

## Next deliverable

Phase 2 implements migrations and the authentication/RBAC flow. API CRUD routes follow once authenticated ownership and permissions are in place.
