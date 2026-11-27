# Phase 8: AI Assistance Foundation

The current AI endpoints are deterministic and explainable, so they work without transmitting CRM data to a third-party model provider.

- `GET /api/v1/ai/leads/{id}/score` generates a transparent lead score and recommended action.
- `POST /api/v1/ai/email-draft` creates a professional follow-up draft.
- `POST /api/v1/ai/conversation-summary` extracts a concise summary and likely action items.

An external LLM provider can replace or augment these endpoints later after its data-retention, access-control, and audit requirements are configured.
