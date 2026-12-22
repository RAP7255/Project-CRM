"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";

import { apiFetch, authToken } from "@/lib/api";

type Lead = { id: number; first_name: string; last_name: string; status: string };
type Opportunity = { id: number; name: string; stage: string };
type Score = {
  score: number;
  classification: string;
  reasons: string[];
  recommendation: string;
  source: string;
  provider?: string | null;
  model_version?: string | null;
  model_probability?: number | null;
};
type Draft = {
  subject: string;
  body: string;
  source: string;
  provider?: string | null;
  model_version?: string | null;
  context_used: string[];
};
type Summary = {
  summary: string;
  next_actions: string[];
  key_points: string[];
  objections: string[];
  sentiment?: string | null;
  source: string;
  provider?: string | null;
  model_version?: string | null;
};
type Citation = {
  kind: string;
  id: number | null;
  label: string;
  link?: string | null;
  detail?: string | null;
};
type Copilot = {
  answer: string;
  intent: string;
  confidence: number;
  citations: Citation[];
  suggested_questions: string[];
  source: string;
  provider?: string | null;
  model_version?: string | null;
  engines: string[];
};
type SearchResult = {
  kind: string;
  id: number;
  title: string;
  subtitle?: string | null;
  snippet: string;
  link: string;
  score: number;
};
type SearchResponse = {
  query: string;
  results: SearchResult[];
  source: string;
  provider?: string | null;
  model_version?: string | null;
};
type ModelStatus = {
  name: string;
  version: string;
  kind: string;
  engine: string;
  available: boolean;
  samples?: number | null;
  metrics?: Record<string, unknown> | null;
  dataset?: string | null;
  source?: string | null;
  license?: string | null;
};
type AiStatus = {
  external_provider_configured: boolean;
  fallback: string;
  models: ModelStatus[];
};

const MODEL_LABELS: Record<string, string> = {
  "clarity-copilot-intent": "CLIE Copilot intent",
  "clarity-lead-score": "CLIE Lead Conversion",
  "clarity-deal-risk": "CLIE Deal Risk",
  "clarity-local-search": "CLIE Semantic Search",
  "clarity-onnx-embeddings": "CLIE ONNX Embeddings",
};

function sourceLabel(source?: string | null, provider?: string | null): string {
  if (provider === "clarity-local-search") return "Local search";
  if (provider === "clarity-onnx-embeddings") return "Local embeddings";
  if (provider === "clarity-local-nlp") return "Local NLP";
  if (provider === "clarity-context-draft") return "Local draft";
  if (provider === "clarity-copilot-intent") return "Local model";
  if (provider === "clarity-lead-score" || provider === "clarity-deal-risk") return "Rules + local model";
  if (source === "rules+llm") return "Rules + external LLM";
  if (source === "rules+model") return "Rules + local model";
  if (source === "rules+context") return "Rules + CRM context";
  if (source === "rules") return "Built-in rules";
  return "AI assist";
}

function SourceBadge({
  source,
  provider,
  modelVersion,
}: {
  source?: string | null;
  provider?: string | null;
  modelVersion?: string | null;
}) {
  const engine = provider ? `${provider}${modelVersion ? `@${modelVersion}` : ""}` : null;
  return (
    <span
      className="inline-flex items-center rounded-full border border-emerald-100 bg-emerald-50 px-2.5 py-1 text-[11px] font-medium text-emerald-800"
      title={engine ?? source ?? "Built-in rules"}
    >
      {sourceLabel(source, provider)}
      {modelVersion && <span className="ml-1 text-emerald-700/70">v{modelVersion}</span>}
    </span>
  );
}

function errorMessage(reason: unknown, fallback: string): string {
  return reason instanceof Error ? reason.message : fallback;
}

export default function AiAssistPage() {
  const [leads, setLeads] = useState<Lead[]>([]);
  const [opportunities, setOpportunities] = useState<Opportunity[]>([]);
  const [status, setStatus] = useState<AiStatus | null>(null);
  const [leadId, setLeadId] = useState("");
  const [score, setScore] = useState<Score | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [question, setQuestion] = useState("");
  const [copilot, setCopilot] = useState<Copilot | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<SearchResponse | null>(null);
  const [message, setMessage] = useState("Loading your workspace…");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<"copilot" | "search" | "score" | "draft" | "summary" | null>(null);

  useEffect(() => {
    async function load() {
      if (!authToken()) {
        setMessage("Sign in to use Clarity AI Assist.");
        return;
      }
      try {
        const [leadItems, opportunityItems, statusResult] = await Promise.all([
          apiFetch<Lead[]>("/leads"),
          apiFetch<Opportunity[]>("/opportunities"),
          apiFetch<AiStatus>("/ai/status").catch(() => null),
        ]);
        setLeads(leadItems);
        setOpportunities(opportunityItems);
        setStatus(statusResult);
        if (leadItems[0]) setLeadId(String(leadItems[0].id));
        setMessage("");
      } catch (reason) {
        setMessage(errorMessage(reason, "Could not load your workspace."));
      }
    }
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, []);

  async function askCopilot(questionText: string) {
    const trimmed = questionText.trim();
    if (!trimmed) return;
    setError("");
    setBusy("copilot");
    try {
      const result = await apiFetch<Copilot>("/ai/copilot", {
        method: "POST",
        body: JSON.stringify({ question: trimmed }),
      });
      setCopilot(result);
    } catch (reason) {
      setError(errorMessage(reason, "Could not reach Copilot."));
    } finally {
      setBusy(null);
    }
  }

  function submitCopilot(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void askCopilot(question);
  }

  async function runSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const query = searchQuery.trim();
    if (query.length < 2) {
      setError("Enter at least two characters to search.");
      return;
    }
    setError("");
    setBusy("search");
    try {
      const result = await apiFetch<SearchResponse>(
        `/ai/search?q=${encodeURIComponent(query)}&limit=8`,
      );
      setSearchResults(result);
    } catch (reason) {
      setError(errorMessage(reason, "Could not search your CRM."));
    } finally {
      setBusy(null);
    }
  }

  async function scoreLead() {
    if (!leadId) return;
    setError("");
    setBusy("score");
    try {
      const result = await apiFetch<Score>(`/ai/leads/${leadId}/score`);
      setScore(result);
    } catch (reason) {
      setError(errorMessage(reason, "Could not score the lead."));
    } finally {
      setBusy(null);
    }
  }

  async function generateDraft(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setBusy("draft");
    const form = new FormData(event.currentTarget);
    const payload = {
      recipient_name: String(form.get("recipient_name") ?? "").trim(),
      purpose: String(form.get("purpose") ?? "").trim(),
      sender_name: String(form.get("sender_name") ?? "").trim(),
      intent: String(form.get("intent") ?? "follow_up"),
      lead_id: form.get("lead_id") ? Number(form.get("lead_id")) : null,
      opportunity_id: form.get("opportunity_id") ? Number(form.get("opportunity_id")) : null,
    };
    try {
      const result = await apiFetch<Draft>("/ai/email-draft", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setDraft(result);
    } catch (reason) {
      setError(errorMessage(reason, "Could not generate the email draft."));
    } finally {
      setBusy(null);
    }
  }

  async function summarizeConversation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setBusy("summary");
    const transcript = String(new FormData(event.currentTarget).get("transcript") ?? "").trim();
    try {
      const result = await apiFetch<Summary>("/ai/conversation-summary", {
        method: "POST",
        body: JSON.stringify({ transcript }),
      });
      setSummary(result);
    } catch (reason) {
      setError(errorMessage(reason, "Could not summarize the conversation."));
    } finally {
      setBusy(null);
    }
  }

  if (message) {
    return (
      <div className="p-5 md:p-8">
        <div className="rounded-2xl border border-slate-200 bg-surface p-10 text-center text-slate-500">
          {message}
        </div>
      </div>
    );
  }

  return (
    <div className="p-5 md:p-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-indigo-600">Clarity AI Assist</p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight">Work smarter with your CRM data</h1>
          <p className="mt-2 max-w-3xl text-sm text-slate-500">
            Clarity Local Intelligence Engine (CLIE) runs offline with local real-data-trained models, permission-aware retrieval, and deterministic CRM rules. No external API key is required, and responses always show their source and model version.
          </p>
        </div>
        <nav className="flex flex-wrap gap-2">
          <Link href="/dashboard" className="soft-button">Dashboard</Link>
          <Link href="/call-notes" className="soft-button">Call notes</Link>
          <Link href="/" className="soft-button">Leads</Link>
        </nav>
      </header>

      {status && (
        <section className="mb-6 flex flex-wrap items-center gap-2 rounded-2xl border border-slate-200 bg-surface p-4 shadow-sm" aria-label="Local AI model status">
          <span className="mr-1 text-xs font-semibold uppercase tracking-wide text-slate-500">CLIE runtime</span>
          {status.models.map((model) => (
            <span
              key={model.name}
              title={[
                `${model.engine} · ${model.kind}`,
                model.dataset ? `Data: ${model.dataset}` : null,
                model.samples ? `${model.samples.toLocaleString()} samples` : null,
                model.metrics?.accuracy != null ? `Holdout accuracy: ${model.metrics.accuracy}` : null,
                model.license ? `License: ${model.license}` : null,
              ]
                .filter(Boolean)
                .join(" | ")}
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium ${
                model.available
                  ? "border-emerald-100 bg-emerald-50 text-emerald-800"
                  : "border-slate-200 bg-slate-50 text-slate-500"
              }`}
            >
              <span className={`h-1.5 w-1.5 rounded-full ${model.available ? "bg-emerald-500" : "bg-slate-400"}`} />
              {MODEL_LABELS[model.name] ?? model.name}
              {model.available ? ` · v${model.version}` : " · off"}
            </span>
          ))}
          <span className="ml-auto text-xs text-slate-500">
            {status.external_provider_configured ? "External LLM configured as optional enhancer" : `Fallback: ${status.fallback}`}
          </span>
        </section>
      )}

      {error && (
        <p className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-2xl border border-slate-200 bg-surface p-6 shadow-sm lg:col-span-2">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-sm font-medium text-indigo-600">Ask Clarity</p>
              <h2 className="mt-1 text-xl font-bold">Permission-aware Copilot</h2>
              <p className="mt-1 text-sm text-slate-500">
                Ask about your pipeline, risky deals, follow-ups, top leads, renewals, or search and summarize a record. Copilot only reads records your role can see.
              </p>
            </div>
            {copilot && <SourceBadge source={copilot.source} provider={copilot.provider} modelVersion={copilot.model_version} />}
          </div>
          <form onSubmit={submitCopilot} className="mt-5 flex flex-col gap-3 sm:flex-row">
            <input
              className="input flex-1"
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              placeholder="e.g. Which deals are at risk this quarter?"
              aria-label="Ask Clarity question"
              minLength={2}
              maxLength={500}
              required
            />
            <button className="primary-button whitespace-nowrap" disabled={busy === "copilot"}>
              {busy === "copilot" ? "Thinking locally…" : "Ask Clarity"}
            </button>
          </form>
          {copilot && (
            <div className="mt-5 rounded-xl bg-slate-50 p-5">
              <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
                <span className="rounded-full bg-indigo-50 px-2.5 py-1 font-medium text-indigo-700">
                  {copilot.intent.replaceAll("_", " ")}
                </span>
                <span>{Math.round(copilot.confidence * 100)}% intent confidence</span>
                {copilot.engines.length > 0 && <span>· {copilot.engines.join(" + ")}</span>}
              </div>
              <p className="mt-4 whitespace-pre-line text-sm leading-6 text-slate-700">{copilot.answer}</p>
              {copilot.citations.length > 0 && (
                <div className="mt-4">
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Sources</p>
                  <div className="mt-2 grid gap-2 sm:grid-cols-2">
                    {copilot.citations.map((citation) => (
                      <Link
                        key={`${citation.kind}-${citation.id}-${citation.label}`}
                        href={citation.link ?? "#"}
                        className="rounded-xl border border-slate-200 bg-surface px-3 py-2 text-sm transition hover:border-emerald-200"
                      >
                        <span className="font-medium text-slate-800">{citation.label}</span>
                        <span className="ml-2 text-xs uppercase tracking-wide text-slate-400">{citation.kind}</span>
                        {citation.detail && <span className="mt-0.5 block text-xs text-slate-500">{citation.detail}</span>}
                      </Link>
                    ))}
                  </div>
                </div>
              )}
              {copilot.suggested_questions.length > 0 && (
                <div className="mt-4 flex flex-wrap gap-2">
                  {copilot.suggested_questions.map((suggestion) => (
                    <button
                      key={suggestion}
                      type="button"
                      onClick={() => {
                        setQuestion(suggestion);
                        void askCopilot(suggestion);
                      }}
                      className="rounded-full border border-slate-200 bg-surface px-3 py-1.5 text-xs text-slate-600 transition hover:border-emerald-300 hover:text-emerald-800"
                    >
                      {suggestion}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </section>

        <section className="rounded-2xl border border-slate-200 bg-surface p-6 shadow-sm lg:col-span-2">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-sm font-medium text-indigo-600">Find anything</p>
              <h2 className="mt-1 text-xl font-bold">Semantic CRM search</h2>
              <p className="mt-1 text-sm text-slate-500">
                Local TF-IDF ranking with optional ONNX embeddings. Results respect team scope and hide private notes you cannot read.
              </p>
            </div>
            {searchResults && (
              <SourceBadge
                source={searchResults.source}
                provider={searchResults.provider}
                modelVersion={searchResults.model_version}
              />
            )}
          </div>
          <form onSubmit={runSearch} className="mt-5 flex flex-col gap-3 sm:flex-row">
            <input
              className="input flex-1"
              value={searchQuery}
              onChange={(event) => setSearchQuery(event.target.value)}
              placeholder="Search leads, contacts, companies, deals, or visible activities"
              aria-label="Search CRM records"
              minLength={2}
              maxLength={200}
              required
            />
            <button className="primary-button whitespace-nowrap" disabled={busy === "search"}>
              {busy === "search" ? "Searching locally…" : "Search CRM"}
            </button>
          </form>
          {searchResults && (
            <div className="mt-5 space-y-2">
              {searchResults.results.length === 0 ? (
                <p className="rounded-xl bg-slate-50 p-4 text-sm text-slate-500">
                  No accessible records matched “{searchResults.query}”.
                </p>
              ) : (
                searchResults.results.map((result) => (
                  <Link
                    key={`${result.kind}-${result.id}`}
                    href={result.link}
                    className="block rounded-xl border border-slate-200 bg-slate-50 p-4 transition hover:border-emerald-200 hover:bg-surface"
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-slate-800">{result.title}</span>
                      <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-indigo-700">
                        {result.kind}
                      </span>
                      {result.subtitle && <span className="text-xs text-slate-500">{result.subtitle}</span>}
                    </div>
                    {result.snippet && <p className="mt-2 text-sm text-slate-600">{result.snippet}</p>}
                  </Link>
                ))
              )}
            </div>
          )}
        </section>

        <section className="rounded-2xl border border-slate-200 bg-surface p-6 shadow-sm">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p className="text-sm font-medium text-indigo-600">Prioritize outreach</p>
              <h2 className="mt-1 text-xl font-bold">Lead score</h2>
              <p className="mt-2 text-sm text-slate-500">See an explainable score combining CRM rules with the local lead model.</p>
            </div>
            {score && <SourceBadge source={score.source} provider={score.provider} modelVersion={score.model_version} />}
          </div>
          <div className="mt-5 flex gap-3">
            <select
              value={leadId}
              onChange={(event) => setLeadId(event.target.value)}
              className="input bg-surface"
              aria-label="Lead to score"
            >
              {leads.map((lead) => (
                <option key={lead.id} value={lead.id}>
                  {lead.first_name} {lead.last_name} · {lead.status}
                </option>
              ))}
            </select>
            <button
              disabled={!leadId || busy === "score"}
              onClick={() => void scoreLead()}
              className="primary-button whitespace-nowrap disabled:opacity-50"
            >
              {busy === "score" ? "Scoring…" : "Score lead"}
            </button>
          </div>
          {score && (
            <div className="mt-5 rounded-xl bg-indigo-50 p-4">
              <div className="flex items-end justify-between gap-4">
                <div>
                  <p className="text-sm text-indigo-700">{score.classification.toUpperCase()} LEAD</p>
                  <p className="mt-1 text-sm text-slate-600">{score.recommendation}</p>
                  {typeof score.model_probability === "number" && (
                    <p className="mt-1 text-xs text-slate-500">
                      Local model likelihood: {Math.round(score.model_probability * 100)}%
                    </p>
                  )}
                </div>
                <p className="text-4xl font-bold text-indigo-700">{score.score}</p>
              </div>
              <ul className="mt-4 list-disc space-y-1 pl-5 text-sm text-slate-600">
                {score.reasons.map((reason) => <li key={reason}>{reason}</li>)}
              </ul>
            </div>
          )}
        </section>

        <section className="rounded-2xl border border-slate-200 bg-surface p-6 shadow-sm">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p className="text-sm font-medium text-indigo-600">Move conversations forward</p>
              <h2 className="mt-1 text-xl font-bold">Context-aware email draft</h2>
              <p className="mt-2 text-sm text-slate-500">Draft from CRM context without inventing customer facts.</p>
            </div>
            {draft && <SourceBadge source={draft.source} provider={draft.provider} modelVersion={draft.model_version} />}
          </div>
          <form onSubmit={generateDraft} className="mt-5 space-y-3">
            <input className="input" name="recipient_name" placeholder="Recipient name" aria-label="Recipient name" required />
            <input className="input" name="purpose" placeholder="Purpose, e.g. the product proposal" aria-label="Purpose" required />
            <input className="input" name="sender_name" placeholder="Your name" aria-label="Your name" required />
            <div className="grid gap-3 sm:grid-cols-3">
              <select name="intent" className="input bg-surface" defaultValue="follow_up" aria-label="Email intent">
                <option value="follow_up">Follow up</option>
                <option value="proposal">Proposal</option>
                <option value="meeting">Meeting follow-up</option>
                <option value="reminder">Reminder</option>
                <option value="thank_you">Thank you</option>
              </select>
              <select name="lead_id" className="input bg-surface" defaultValue="" aria-label="Link a lead">
                <option value="">No lead context</option>
                {leads.map((lead) => (
                  <option key={lead.id} value={lead.id}>{lead.first_name} {lead.last_name}</option>
                ))}
              </select>
              <select name="opportunity_id" className="input bg-surface" defaultValue="" aria-label="Link a deal">
                <option value="">No deal context</option>
                {opportunities.map((deal) => (
                  <option key={deal.id} value={deal.id}>{deal.name}</option>
                ))}
              </select>
            </div>
            <button className="primary-button" disabled={busy === "draft"}>
              {busy === "draft" ? "Drafting locally…" : "Generate email"}
            </button>
          </form>
          {draft && (
            <div className="mt-5 rounded-xl bg-slate-50 p-4">
              <p className="font-semibold">{draft.subject}</p>
              <p className="mt-3 whitespace-pre-line text-sm leading-6 text-slate-600">{draft.body}</p>
              {draft.context_used.length > 0 && (
                <p className="mt-3 text-xs text-slate-500">Context used: {draft.context_used.join(", ")}</p>
              )}
            </div>
          )}
        </section>

        <section className="rounded-2xl border border-slate-200 bg-surface p-6 shadow-sm lg:col-span-2">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p className="text-sm font-medium text-indigo-600">Capture what matters</p>
              <h2 className="mt-1 text-xl font-bold">Conversation summary</h2>
              <p className="mt-2 text-sm text-slate-500">Extractive local NLP with objections, key points, sentiment, and next actions.</p>
            </div>
            {summary && <SourceBadge source={summary.source} provider={summary.provider} modelVersion={summary.model_version} />}
          </div>
          <form onSubmit={summarizeConversation} className="mt-5">
            <textarea
              className="input min-h-36 resize-y"
              name="transcript"
              aria-label="Call transcript"
              minLength={20}
              placeholder="Paste a call note or conversation transcript…"
              required
            />
            <button className="primary-button mt-3" disabled={busy === "summary"}>
              {busy === "summary" ? "Summarizing locally…" : "Summarize conversation"}
            </button>
          </form>
          {summary && (
            <div className="mt-5 grid gap-5 rounded-xl bg-slate-50 p-5 md:grid-cols-2">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-sm font-semibold">Summary</p>
                  {summary.sentiment && (
                    <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-indigo-700">
                      {summary.sentiment}
                    </span>
                  )}
                </div>
                <p className="mt-2 text-sm leading-6 text-slate-600">{summary.summary}</p>
                {summary.key_points.length > 0 && (
                  <div className="mt-4">
                    <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Key points</p>
                    <ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-6 text-slate-600">
                      {summary.key_points.map((point) => <li key={point}>{point}</li>)}
                    </ul>
                  </div>
                )}
              </div>
              <div className="space-y-4">
                {summary.objections.length > 0 && (
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wide text-amber-700">Objections</p>
                    <ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-6 text-amber-900">
                      {summary.objections.map((objection) => <li key={objection}>{objection}</li>)}
                    </ul>
                  </div>
                )}
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Next actions</p>
                  <ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-6 text-slate-600">
                    {summary.next_actions.map((action) => <li key={action}>{action}</li>)}
                  </ul>
                </div>
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
