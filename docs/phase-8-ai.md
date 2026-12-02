# Phase 8: AI Assistance Foundation

The CRM works without any external model. Recommendations are computed from CRM rules and stay explainable; an optional model can improve the wording of coaching notes, email drafts, and conversation summaries.

## Built-in endpoints

- `GET /api/v1/ai/today` returns a role-scoped work queue: overdue follow-ups, work due soon, leads needing contact, and at-risk deals.
- `GET /api/v1/ai/leads/{id}/next-action` returns one recommended action with reasons, channel, priority, and due date.
- `GET /api/v1/ai/leads/{id}/score` generates a transparent lead score and recommended action.
- `GET /api/v1/ai/deal-risks` lists open deals ranked by risk; `GET /api/v1/ai/opportunities/{id}/risk` explains a single deal.
- `POST /api/v1/ai/email-draft` creates a follow-up draft.
- `POST /api/v1/ai/conversation-summary` extracts a concise summary and likely action items.
- `POST /api/v1/ai/meetings/summarize` extracts a summary, key points, objections, next actions, and optional linked follow-up tasks.
- `GET /api/v1/cockpit` returns the manager-only forecast, workload, pipeline hygiene, coaching signals, and recent wins.

## Manager cockpit

The cockpit is built from the same role-scoped queries as the rest of the CRM. A manager sees their own records, direct reports, and same-team members. It never reads private notes.

- Forecast groups open pipeline into commit, probable, and early buckets by confidence.
- Team workload shows open deals, pipeline value, overdue follow-ups, lead count, win rate, and the last customer interaction.
- Pipeline hygiene reuses the deal-risk rules and links back to the deal.
- Coaching signals are conversation starters, not automatic actions.

## Call notes

`/call-notes` helps an agent turn a transcript into a useful record:

- The summary, key points, objections, and next actions come from simple rules first.
- The user chooses whether to create follow-up tasks. Each task is assigned to the current user and linked to the selected lead or deal.
- Repeating the same summary reuses an existing open task instead of creating duplicates.
- The raw transcript is not stored in the CRM. Only the tasks the user approves are saved.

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

Only text extraction and wording use the model. The action itself, the risk score, and every recommendation reason come from deterministic CRM rules. If the provider is missing, slow, or returns malformed output, the request falls back to the rules and the user sees no error. Follow-up tasks are created only when the user explicitly asks for them.

## Safety rules

- Context is built after role scoping. Agents see their own records; managers see their team; private notes are excluded from manager-facing insights.
- Model output is treated as text, never as a command. No CRM record is changed without an explicit user action.
- Prompts and responses are not stored in the CRM; only the existing request audit records that an AI endpoint was called.
