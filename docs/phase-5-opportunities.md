# Phase 5: Opportunity Pipeline

The opportunity API supports sales deals from qualification through close.

- `GET /api/v1/opportunities` lists the current user's deals, or all deals for managers and admins. Filter by `stage`.
- `POST /api/v1/opportunities` creates a deal.
- `GET /api/v1/opportunities/{id}` retrieves a deal.
- `PATCH /api/v1/opportunities/{id}` updates a deal, including its pipeline stage.

Available stages: `qualification`, `proposal`, `negotiation`, `won`, and `lost`.
