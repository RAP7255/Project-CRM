# Phase 8: AI Assistance Foundation

The CRM works without any external model. Recommendations are computed from CRM rules and stay explainable; an optional model can improve the wording of coaching notes, email drafts, and conversation summaries.

## Built-in endpoints

- `GET /api/v1/ai/today` returns a role-scoped work queue: overdue follow-ups, work due soon, leads needing contact, and at-risk deals.
- `GET /api/v1/ai/leads/{id}/next-action` returns one recommended action with reasons, channel, priority, and due date.
- `GET /api/v1/ai/leads/{id}/score` generates a transparent lead score and recommended action.
- `GET /api/v1/ai/deal-risks` lists open deals ranked by risk; `GET /api/v1/ai/opportunities/{id}/risk` explains a single deal.
- `POST /api/v1/ai/email-draft` creates a follow-up draft.
- `POST /api/v1/ai/conversation-summary` extracts a concise summary and likely action items.

## Optional external models

Set these environment variables to enable a provider:

```env
AI_PROVIDER=openai      # or ollama; leave none for rules only
AI_MODEL=gpt-4.1-mini   # any model name the endpoint accepts
AI_API_KEY=...
AI_BASE_URL=https://api.openai.com/v1
AI_TIMEOUT_SECONDS=20
```

`AI_PROVIDER=openai` works with OpenAI, Azure-compatible gateways, OpenRouter, vLLM, and LM Studio. `AI_PROVIDER=ollama` uses a local Ollama server at `AI_BASE_URL`.

Only the wording of coaching notes and drafts uses the model. The action itself, the risk score, and every recommendation reason come from deterministic CRM rules. If the provider is missing, slow, or returns malformed output, the request falls back to the rules and the user sees no error.

## Safety rules

- Context is built after role scoping. Agents see their own records; managers see their team; private notes are excluded from manager-facing insights.
- Model output is treated as text, never as a command. No CRM record is changed without an explicit user action.
- Prompts and responses are not stored in the CRM; only the existing request audit records that an AI endpoint was called.
