# Phase 8: AI Assistance Foundation

Clarity works offline without any external model or API key. The offline layer is branded the **Clarity Local Intelligence Engine (CLIE)**. Every recommendation is computed from deterministic CRM rules first, blended with small local models trained on public real-world datasets where useful, and remains explainable. An optional external provider can only improve wording.

## Built-in endpoints

- `GET /api/v1/ai/status` reports which local models are loaded, their versions, and whether an optional external provider is configured.
- `POST /api/v1/ai/copilot` answers permission-scoped CRM questions with intent classification, citations, suggested questions, and provenance.
- `GET /api/v1/ai/search` searches accessible leads, contacts, companies, opportunities, and visible activities using local TF-IDF ranking and optional ONNX embeddings.
- `GET /api/v1/ai/today` returns a role-scoped work queue: overdue follow-ups, work due soon, leads needing contact, and at-risk deals.
- `GET /api/v1/ai/leads/{id}/next-action` returns one recommended action with reasons, channel, priority, and due date.
- `GET /api/v1/ai/leads/{id}/score` blends transparent CRM rules with the local lead-score model and reports its probability and version.
- `GET /api/v1/ai/deal-risks` lists open deals ranked by risk; `GET /api/v1/ai/opportunities/{id}/risk` explains a single deal using rules plus the local deal-risk model.
- `POST /api/v1/ai/email-draft` creates a follow-up draft, optionally grounded in an accessible lead and/or opportunity.
- `POST /api/v1/ai/conversation-summary` extracts a summary, key points, objections, sentiment, and likely action items with local NLP.
- `POST /api/v1/ai/meetings/summarize` extracts a summary, key points, objections, sentiment, next actions, and optional linked follow-up tasks.
- `GET /api/v1/cockpit` returns the manager-only forecast, workload, pipeline hygiene, coaching signals, and recent wins.

Every AI response exposes `source`, `provider`, and `model_version` (where applicable) so callers can distinguish deterministic rules, local models, CRM context, and optional external wording help. Missing or corrupt artifacts return `None` from the loader and callers fall back to rules.

## Clarity Local Intelligence Engine (CLIE) - Phase 1

The runtime is dependency-light and never downloads or trains anything:

- `backend/app/services/local_text.py` provides deterministic tokenisation, extractive summarisation, keyword extraction, and lexicon sentiment.
- `backend/app/services/local_models.py` loads versioned JSON artifacts from `backend/app/ai_artifacts/` and runs pure-Python Naive Bayes intent classification and logistic scoring.
- `backend/app/services/local_embeddings.py` optionally uses local ONNX sentence embeddings when `AI_EMBEDDING_MODEL_DIR` points to a local `tokenizer.json` + `model.onnx` directory and the optional `numpy`, `onnxruntime`, and `tokenizers` packages are installed. Any failure falls back to TF-IDF search.
- `backend/app/services/ai_search.py` ranks accessible records with TF-IDF cosine similarity, substring/title boosts, and optional semantic blending.
- `backend/app/services/ai_copilot.py` maps questions to intents and composes answers, citations, and follow-up suggestions only from records the caller can read.
- `backend/scripts/train_local_models.py` regenerates the committed artifacts, downloads public datasets into the gitignored `backend/scripts/.public_cache/` directory, evaluates an 80/20 holdout split plus 5-fold cross-validation, and writes the JSON models. Run it from `backend/` when model definitions change; retraining never happens at request time.

### Phase 1 artifacts

| Engine | Type | Training data | Validation |
| --- | --- | --- | --- |
| `clarity-copilot-intent` | Multinomial Naive Bayes | 152 curated Clarity Copilot intent utterances | 96.05% train accuracy |
| `clarity-lead-score` | Logistic regression | 9,240 real leads from the public X Education lead-scoring dataset | 84.58% holdout accuracy, 0.8745 ROC AUC, 0.1260 Brier; 5-fold CV 84.03% accuracy / 0.8734 ROC AUC |
| `clarity-deal-risk` | Logistic regression | 448 real won/lost opportunities from the SALVIRT B2B Sales ML dataset (CC-BY-4.0) | 80.0% holdout accuracy, 0.7879 ROC AUC, 0.1766 Brier; 5-fold CV 74.56% accuracy / 0.7798 ROC AUC |

The scoring artifacts record their dataset, source URL, license notes, positive rate, and validation metrics under `training`, so `GET /api/v1/ai/status` can expose provenance and performance.

### Scoring feature mapping

- **Lead conversion score.** X Education fields map to six CRM-observable signals: `has_email` (email contactable), `is_contacted` (recent human/automated contact activity), `is_qualified` (lead-quality/tag signal), `recent_activity` (non-`Modified` latest activity), `has_activity` (website visits > 0), and `activity_depth` (capped visit depth). Runtime computes the same signals from `Lead` fields and visible `Activity` rows.
- **Deal risk.** SALVIRT columns map to eight observable signals: `budget_unknown` (budget allocation unknown / deal amount missing), `formal_tender` (formal tender or RFP), `source_relationship` (existing/joint/partner relationship), `source_marketing` (inbound/media/direct-marketing source), `source_unknown` (unknown source), `deal_type_solution` (cloud/software solution), `deal_type_maintenance` (managed/maintenance service), and `existing_client` (an accessible won deal already exists for the same company). These features contribute 20% of the blended score; deterministic CRM rules remain the 80% base and provide the explanations.

The lead and deal models are trained on public real-world data, not Clarity customer outcomes. Phase 2 retraining and evaluation on real Clarity CRM outcomes belongs in CI/CD with evaluation gates; free-tier production only loads versioned artifacts.

## Privacy and scoping

- Copilot, search, scoring, drafts, and insights reuse the same owner/team scope as the rest of the CRM. Agents see their own records; managers see their team.
- Private notes remain author-only and are excluded from other users' search results, insights, drafts, and summaries.
- End-to-end encrypted chat messages are never indexed, searched, or summarised server-side.
- No AI action mutates business records; follow-up tasks are created only when the user explicitly requests them.

## Manager cockpit

The cockpit is built from the same role-scoped queries as the rest of the CRM. A manager sees their own records, direct reports, and same-team members. It never reads private notes.

- Forecast groups open pipeline into commit, probable, and early buckets by confidence.
- Team workload shows open deals, pipeline value, overdue follow-ups, lead count, win rate, and the last customer interaction.
- Pipeline hygiene reuses the deal-risk rules and links back to the deal.
- Coaching signals are conversation starters, not automatic actions.

## Call notes

`/call-notes` helps an agent turn a transcript into a useful record:

- The summary, key points, objections, sentiment, and next actions come from the local NLP pipeline first.
- The user chooses whether to create follow-up tasks. Each task is assigned to the current user and linked to the selected lead or deal.
- Repeating the same summary reuses an existing open task instead of creating duplicates.
- The raw transcript is not stored in the CRM. Only the tasks the user approves are saved.

## Optional external models

Set these environment variables to enable a provider:

```env
AI_PROVIDER=openai      # or ollama; leave none for offline rules + local models
AI_MODEL=gpt-4.1-mini   # any model name the endpoint accepts
AI_API_KEY=...
AI_BASE_URL=https://api.openai.com/v1
AI_TIMEOUT_SECONDS=20
```

`AI_PROVIDER=openai` works with OpenAI, Azure-compatible gateways, OpenRouter, vLLM, and LM Studio. `AI_PROVIDER=ollama` uses a local Ollama server at `AI_BASE_URL`.

Only wording uses the external model. The action, scoring base, risk reasons, and citations come from CRM rules and local models. If the provider is missing, slow, or returns malformed output, the request falls back to the local pipeline and the user sees no error.
