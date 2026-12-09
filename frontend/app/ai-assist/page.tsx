"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";

type Lead = { id: number; first_name: string; last_name: string; status: string };
type Score = { score: number; classification: string; reasons: string[]; recommendation: string };
type Draft = { subject: string; body: string };
type Summary = { summary: string; next_actions: string[] };
const api = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

export default function AiAssistPage() {
  const [leads, setLeads] = useState<Lead[]>([]);
  const [leadId, setLeadId] = useState("");
  const [score, setScore] = useState<Score | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [message, setMessage] = useState("Loading your lead list…");
  const [error, setError] = useState("");

  useEffect(() => {
    async function load() {
      const token = localStorage.getItem("ai-crm-token");
      if (!token) { setMessage("Sign in from the Leads workspace to access AI Assist."); return; }
      try {
        const response = await fetch(`${api}/leads`, { headers: { Authorization: `Bearer ${token}` } });
        if (!response.ok) throw new Error("Could not load leads");
        const items = await response.json() as Lead[];
        setLeads(items); if (items[0]) setLeadId(String(items[0].id)); setMessage("");
      } catch (reason) { setMessage(reason instanceof Error ? reason.message : "Could not load leads"); }
    }
    void load();
  }, []);

  async function scoreLead() {
    const token = localStorage.getItem("ai-crm-token"); if (!token || !leadId) return;
    setError("");
    try {
      const response = await fetch(`${api}/ai/leads/${leadId}/score`, { headers: { Authorization: `Bearer ${token}` } });
      const result = await response.json() as Score | { detail?: string };
      if (!response.ok) throw new Error("detail" in result ? result.detail : "Could not score lead");
      setScore(result as Score);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not score lead"); }
  }

  async function generateDraft(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const token = localStorage.getItem("ai-crm-token"); if (!token) return; setError("");
    const form = new FormData(event.currentTarget);
    const payload = { recipient_name: String(form.get("recipient_name")).trim(), purpose: String(form.get("purpose")).trim(), sender_name: String(form.get("sender_name")).trim() };
    try {
      const response = await fetch(`${api}/ai/email-draft`, { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify(payload) });
      const result = await response.json() as Draft | { detail?: string };
      if (!response.ok) throw new Error("detail" in result ? result.detail : "Could not generate email");
      setDraft(result as Draft);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not generate email"); }
  }

  async function summarize(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const token = localStorage.getItem("ai-crm-token"); if (!token) return; setError("");
    const transcript = String(new FormData(event.currentTarget).get("transcript")).trim();
    try {
      const response = await fetch(`${api}/ai/conversation-summary`, { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify({ transcript }) });
      const result = await response.json() as Summary | { detail?: string };
      if (!response.ok) throw new Error("detail" in result ? result.detail : "Could not summarize conversation");
      setSummary(result as Summary);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not summarize conversation"); }
  }

  return <main className="min-h-screen bg-app p-5 text-slate-900 md:p-8"><header className="mx-auto mb-8 flex max-w-7xl flex-wrap items-center justify-between gap-4"><div><p className="text-sm font-medium text-indigo-600">Clarity AI Assist</p><h1 className="mt-1 text-3xl font-bold">Work smarter with your CRM data</h1></div><nav className="flex gap-2"><Link href="/dashboard" className="soft-button">Dashboard</Link><Link href="/" className="soft-button">Leads</Link></nav></header><section className="mx-auto max-w-7xl">{error && <p className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}{message ? <div className="rounded-2xl border border-slate-200 bg-surface p-10 text-center text-slate-500">{message}</div> : <div className="grid gap-6 lg:grid-cols-2"><section className="rounded-2xl border border-slate-200 bg-surface p-6 shadow-sm"><p className="text-sm font-medium text-indigo-600">Prioritize outreach</p><h2 className="mt-1 text-xl font-bold">Lead score</h2><p className="mt-2 text-sm text-slate-500">See an explainable recommendation based on CRM data quality and stage.</p><div className="mt-5 flex gap-3"><select value={leadId} onChange={(event) => setLeadId(event.target.value)} className="input bg-surface" aria-label="Lead to score">{leads.map((lead) => <option key={lead.id} value={lead.id}>{lead.first_name} {lead.last_name} · {lead.status}</option>)}</select><button disabled={!leadId} onClick={() => void scoreLead()} className="primary-button whitespace-nowrap disabled:opacity-50">Score lead</button></div>{score && <div className="mt-5 rounded-xl bg-indigo-50 p-4"><div className="flex items-end justify-between"><div><p className="text-sm text-indigo-700">{score.classification.toUpperCase()} LEAD</p><p className="mt-1 text-sm text-slate-600">{score.recommendation}</p></div><p className="text-4xl font-bold text-indigo-700">{score.score}</p></div><ul className="mt-4 list-disc space-y-1 pl-5 text-sm text-slate-600">{score.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul></div>}</section><section className="rounded-2xl border border-slate-200 bg-surface p-6 shadow-sm"><p className="text-sm font-medium text-indigo-600">Move conversations forward</p><h2 className="mt-1 text-xl font-bold">Follow-up email</h2><form onSubmit={generateDraft} className="mt-5 space-y-3"><input className="input" name="recipient_name" placeholder="Recipient name" aria-label="Recipient name" required/><input className="input" name="purpose" placeholder="Purpose, e.g. the product proposal" aria-label="Purpose" required/><input className="input" name="sender_name" placeholder="Your name" aria-label="Your name" required/><button className="primary-button">Generate email</button></form>{draft && <div className="mt-5 rounded-xl bg-slate-50 p-4"><p className="font-semibold">{draft.subject}</p><p className="mt-3 whitespace-pre-line text-sm leading-6 text-slate-600">{draft.body}</p></div>}</section><section className="rounded-2xl border border-slate-200 bg-surface p-6 shadow-sm lg:col-span-2"><p className="text-sm font-medium text-indigo-600">Capture what matters</p><h2 className="mt-1 text-xl font-bold">Conversation summary</h2><form onSubmit={summarize} className="mt-5"><textarea className="input min-h-36 resize-y" name="transcript" aria-label="Call transcript" minLength={20} placeholder="Paste a call note or conversation transcript…" required/><button className="primary-button mt-3">Summarize conversation</button></form>{summary && <div className="mt-5 grid gap-5 rounded-xl bg-slate-50 p-5 md:grid-cols-2"><div><p className="text-sm font-semibold">Summary</p><p className="mt-2 text-sm leading-6 text-slate-600">{summary.summary}</p></div><div><p className="text-sm font-semibold">Next actions</p><ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-6 text-slate-600">{summary.next_actions.map((action) => <li key={action}>{action}</li>)}</ul></div></div>}</section></div>}</section></main>;
}
