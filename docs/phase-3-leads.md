# Phase 3: Lead Management

## API

- `GET /api/v1/leads` lists accessible active leads. Supports `status`, `search`, `limit`, and `offset`.
- `POST /api/v1/leads` creates a lead owned by the authenticated sales user.
- `GET /api/v1/leads/{id}` reads an accessible lead.
- `PATCH /api/v1/leads/{id}` updates an accessible lead.
- `DELETE /api/v1/leads/{id}` archives rather than permanently deletes the lead.

Sales representatives can only access their own leads. Sales managers and admins can access all leads. Viewers have read-only access.
