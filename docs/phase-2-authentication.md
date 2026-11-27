# Phase 2: Authentication and RBAC

## Implemented API

- `POST /api/v1/auth/register` creates a sales representative account and returns a bearer token.
- `POST /api/v1/auth/login` returns a bearer token for valid credentials.
- `GET /api/v1/auth/me` returns the authenticated user.

Passwords are hashed with `scrypt`; access tokens are signed JWTs. The initial roles are `admin`, `sales_manager`, `sales_representative`, and `viewer`. Registration always creates a sales representative, preventing public admin account creation.

## Migration note

The local PostgreSQL service configured in `.env` is currently unavailable. No automatic table creation happens at application start. Add and run Alembic migrations once the database server is reachable; this protects deployed CRM data from unsafe schema changes.
