# Phase 6: Activities and Follow-ups

`/api/v1/activities` supports calls, emails, meetings, notes, tasks, and follow-ups. Activities can attach to a lead, contact, or opportunity and carry a due date and completion state.

- `GET /api/v1/activities` lists accessible activity history. Filter with `lead_id`, `contact_id`, or `opportunity_id`.
- `POST /api/v1/activities` creates a timeline item or task.
- `PATCH /api/v1/activities/{id}` updates the item or marks it complete.
