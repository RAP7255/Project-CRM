"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";

import { apiFetch, authToken, formatDate } from "@/lib/api";
import { meetingSummarySchema, validateOrReport } from "@/lib/validation";

type Lead = { id: number; first_name: string; last_name: string; status: string };
type Opportunity = { id: number; name: string; stage: string };
type Task = { id: number; subject: string; due_at: string | null; link: string; created: boolean };
type Summary = {
  summary: string;
  key_points: string[];
  objections: string[];
  next_actions: string[];
  recommended_follow_up: string;
  tasks: Task[];
  lead_id: number | null;
  opportunity_id: number | null;
  source: string;
  provider?: string | null;
  model_version?: string | null;
  sentiment?: string | null;
};

export default function CallNotesPage() {
  const [leads, setLeads] = useState<Lead[]>([]);
  const [opportunities, setOpportunities] = useState<Opportunity[]>([]);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [message, setMessage] = useState("Loading your records…");
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);

  useEffect(() => {
    async function load() {
      if (!authToken()) {
        setMessage("Sign in to summarize call notes.");
        return;
      }
      try {
        const [leadItems, opportunityItems] = await Promise.all([
          apiFetch<Lead[]>("/leads"),
          apiFetch<Opportunity[]>("/opportunities"),
        ]);
        setLeads(leadItems);
        setOpportunities(opportunityItems);
        setMessage("");
      } catch (reason) {
        setMessage(reason instanceof Error ? reason.message : "Could not load leads and deals.");
      }
    }
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, []);

  async function summarize(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setWorking(true);
    const form = new FormData(event.currentTarget);
    const check = validateOrReport(meetingSummarySchema, {
      transcript: String(form.get("transcript") ?? ""),
      lead_id: String(form.get("lead_id") ?? ""),
      opportunity_id: String(form.get("opportunity_id") ?? ""),
      task_due_at: String(form.get("task_due_at") ?? ""),
      create_tasks: form.get("create_tasks") === "on",
    });
    if (!check.ok) {
      setError(check.error);
      setWorking(false);
      return;
    }
    const dueAt = check.data.task_due_at ? new Date(check.data.task_due_at).toISOString() : null;
    try {
      const result = await apiFetch<Summary>("/ai/meetings/summarize", {
        method: "POST",
        body: JSON.stringify({
          transcript: check.data.transcript,
          lead_id: check.data.lead_id ? Number(check.data.lead_id) : null,
          opportunity_id: check.data.opportunity_id ? Number(check.data.opportunity_id) : null,
          create_tasks: check.data.create_tasks,
          task_due_at: dueAt,
        }),
      });
      setSummary(result);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not summarize these notes.");
    } finally {
      setWorking(false);
    }
  }

  if (message) {
    return (
      <div className="p-5 md:p-8">
        <div className="rounded-2xl border border-slate-200 bg-surface p-10 text-center text-slate-500">{message}</div>
      </div>
    );
  }

  return (
    <div className="p-5 md:p-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-indigo-600">Clarity AI Assist</p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight">Call notes</h1>
          <p className="mt-2 max-w-2xl text-sm text-slate-500">
            Paste a call transcript or your own notes. Clarity pulls out the summary, objections, next actions, and the follow-up tasks worth keeping.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link href="/today" className="soft-button">Today</Link>
          <Link href="/" className="soft-button">Leads</Link>
          <Link href="/activities" className="soft-button">Activities</Link>
        </div>
      </header>

      <div className="grid gap-6 xl:grid-cols-[1.05fr_1fr]">
        <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm md:p-6">
          <div className="mb-5">
            <h2 className="text-xl font-semibold">Add call notes</h2>
            <p className="mt-1 text-sm text-slate-500">Link the notes to a lead or deal so any tasks land in the right place.</p>
          </div>
          {error && <p className="mb-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}
          <form onSubmit={summarize} className="space-y-4">
            <label className="field-label">
              Transcript or notes
              <textarea
                name="transcript"
                required
                minLength={20}
                maxLength={20000}
                rows={12}
                className="input min-h-52 resize-y"
                placeholder="Paste the call transcript or type the key notes. Example: Sarah said the pricing feels too expensive for this quarter. She will review a smaller package with finance and I will call her on Friday."
              />
            </label>

            <div className="grid gap-4 sm:grid-cols-2">
              <label className="field-label">
                Link to lead <span className="text-xs font-normal text-slate-400">(optional)</span>
                <select name="lead_id" className="input bg-surface" defaultValue="">
                  <option value="">No lead</option>
                  {leads.map((lead) => (
                    <option key={lead.id} value={lead.id}>{lead.first_name} {lead.last_name} · {lead.status}</option>
                  ))}
                </select>
              </label>
              <label className="field-label">
                Link to deal <span className="text-xs font-normal text-slate-400">(optional)</span>
                <select name="opportunity_id" className="input bg-surface" defaultValue="">
                  <option value="">No deal</option>
                  {opportunities.map((deal) => (
                    <option key={deal.id} value={deal.id}>{deal.name} · {deal.stage}</option>
                  ))}
                </select>
              </label>
            </div>

            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
              <label className="flex items-start gap-3">
                <input name="create_tasks" type="checkbox" defaultChecked className="mt-0.5 h-4 w-4 accent-indigo-600" />
                <span>
                  <span className="block text-sm font-medium text-slate-800">Create follow-up tasks</span>
                  <span className="mt-0.5 block text-xs text-slate-500">Each action becomes a task assigned to you, linked to the selected lead or deal. Existing open tasks are reused.</span>
                </span>
              </label>
              <label className="field-label mt-3">
                Task due date <span className="text-xs font-normal text-slate-400">(optional)</span>
                <input name="task_due_at" type="datetime-local" className="input bg-surface" />
              </label>
            </div>

            <button className="primary-button w-full sm:w-auto" disabled={working}>
              {working ? "Reading your notes…" : "Summarize call"}
            </button>
          </form>
        </section>

        <section className="space-y-6">
          {!summary ? (
            <article className="rounded-2xl border border-slate-200 bg-surface p-6 shadow-sm">
              <h2 className="text-lg font-semibold">What you will get</h2>
              <ul className="mt-3 space-y-3 text-sm text-slate-600">
                <li><span className="font-medium text-slate-800">A short summary</span> so the next person can catch up quickly.</li>
                <li><span className="font-medium text-slate-800">Customer objections</span> collected in one place instead of being buried in the call.</li>
                <li><span className="font-medium text-slate-800">Next actions</span> written as clear follow-ups.</li>
                <li><span className="font-medium text-slate-800">Follow-up tasks</span> that appear in Activities and the Today queue.</li>
              </ul>
              <p className="mt-5 rounded-xl bg-indigo-50 p-4 text-sm text-indigo-900">
                The local NLP pipeline works without an external model or API key: it extracts the summary, key points, objections, sentiment, and next actions on your server. When an external model is configured, it can improve the wording, but the notes are never changed automatically and no message is sent from the CRM.
              </p>
            </article>
          ) : (
            <>
              <article className="rounded-2xl border border-slate-200 bg-surface p-6 shadow-sm">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <h2 className="text-lg font-semibold">Summary</h2>
                    {summary.sentiment && (
                      <p className="mt-1 text-xs font-medium uppercase tracking-wide text-slate-500">
                        {summary.sentiment} sentiment
                      </p>
                    )}
                  </div>
                  <span
                    className="rounded-full border border-emerald-100 bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-800"
                    title={summary.provider ?? summary.source}
                  >
                    {summary.provider === "clarity-local-nlp"
                      ? `Local NLP${summary.model_version ? ` v${summary.model_version}` : ""}`
                      : summary.source === "rules+llm"
                        ? "AI-assisted"
                        : "Built-in rules"}
                  </span>
                </div>
                <p className="mt-3 text-sm leading-6 text-slate-700">{summary.summary}</p>
                {summary.key_points.length > 0 && (
                  <ul className="mt-4 space-y-2 text-sm text-slate-600">
                    {summary.key_points.map((point, index) => (
                      <li key={`${point}-${index}`} className="flex gap-2"><span className="text-indigo-500">•</span><span>{point}</span></li>
                    ))}
                  </ul>
                )}
              </article>

              <article className="rounded-2xl border border-amber-100 bg-amber-50/50 p-6 shadow-sm">
                <h2 className="text-lg font-semibold text-amber-950">Objections and risks</h2>
                {summary.objections.length > 0 ? (
                  <ul className="mt-3 space-y-2 text-sm text-amber-900">
                    {summary.objections.map((item, index) => <li key={`${item}-${index}`} className="flex gap-2"><span>•</span><span>{item}</span></li>)}
                  </ul>
                ) : (
                  <p className="mt-3 text-sm text-amber-900">No clear objection was detected. Confirm the customer’s concerns before the next call.</p>
                )}
              </article>

              <article className="rounded-2xl border border-slate-200 bg-surface p-6 shadow-sm">
                <h2 className="text-lg font-semibold">Next actions</h2>
                <ol className="mt-3 space-y-3">
                  {summary.next_actions.map((action, index) => (
                    <li key={`${action}-${index}`} className="flex gap-3 text-sm text-slate-700">
                      <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-indigo-50 text-xs font-semibold text-indigo-700">{index + 1}</span>
                      <span>{action}</span>
                    </li>
                  ))}
                </ol>
                <p className="mt-4 rounded-xl border border-indigo-100 bg-indigo-50 px-4 py-3 text-sm text-indigo-900">
                  <span className="font-semibold">Recommended follow-up:</span> {summary.recommended_follow_up}
                </p>
              </article>

              {summary.tasks.length > 0 && (
                <article className="rounded-2xl border border-emerald-100 bg-emerald-50/60 p-6 shadow-sm">
                  <h2 className="text-lg font-semibold text-emerald-950">Follow-up tasks</h2>
                  <div className="mt-3 space-y-2">
                    {summary.tasks.map((task) => (
                      <Link key={task.id} href={task.link} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-100 bg-surface px-4 py-3 text-sm">
                        <span className="font-medium text-slate-800">{task.subject}</span>
                        <span className="text-xs text-slate-500">
                          {task.created ? "Created" : "Already open"}{task.due_at ? ` · Due ${formatDate(task.due_at, true)}` : ""}
                        </span>
                      </Link>
                    ))}
                  </div>
                </article>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
