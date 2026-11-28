"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";

import { apiFetch, authToken, formatDate } from "@/lib/api";
import { emailFieldSchema, validateOrReport } from "@/lib/validation";

type Message = {
  id: number;
  recipient_email: string;
  cc: string | null;
  bcc: string | null;
  subject: string;
  body: string;
  status: string;
  error: string | null;
  lead_id: number | null;
  created_at: string;
  sent_at: string | null;
};
type Lead = { id: number; first_name: string; last_name: string; email: string | null };

const TONE: Record<string, string> = {
  sent: "bg-emerald-50 text-emerald-700",
  failed: "bg-rose-50 text-rose-700",
  queued: "bg-amber-50 text-amber-700",
};

export default function MailPage() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [recipient, setRecipient] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [leadId, setLeadId] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("Loading your email history…");

  const load = useCallback(async () => {
    try {
      const result = await apiFetch<{ items: Message[] }>("/mail/messages?limit=50");
      setMessages(result.items);
      setMessage("");
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not load emails.");
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (!authToken()) {
        setMessage("Sign in from the top-right corner to email clients.");
        return;
      }
      void load();
      const params = new URLSearchParams(window.location.search);
      const lead = params.get("lead");
      if (lead) {
        setLeadId(lead);
        apiFetch<Lead>(`/leads/${lead}`)
          .then((found) => setRecipient(found.email ?? ""))
          .catch(() => { /* keep the composer usable */ });
      }
    }, 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    const check = validateOrReport(emailFieldSchema, { email: recipient });
    if (!check.ok) {
      setError(check.error);
      return;
    }
    setBusy(true);
    try {
      await apiFetch("/mail/send", {
        method: "POST",
        body: JSON.stringify({
          recipient_email: recipient.trim(),
          subject: subject.trim(),
          body: body.trim(),
          lead_id: leadId ? Number(leadId) : null,
        }),
      });
      setSubject("");
      setBody("");
      setLeadId("");
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not send the email.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="p-5 md:p-8">
      <header className="mb-6">
        <p className="text-sm font-medium text-indigo-600">Client communication</p>
        <h1 className="mt-1 text-3xl font-bold tracking-tight">Email from the portal</h1>
        <p className="mt-2 text-sm text-slate-500">Send proposals and follow-ups without leaving Clarity CRM. WhatsApp is coming later.</p>
      </header>

      {message && <p className="mb-5 rounded-xl border border-indigo-100 bg-indigo-50 px-4 py-3 text-sm text-indigo-900">{message}</p>}
      {error && <p className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}

      <div className="grid gap-6 xl:grid-cols-[420px_1fr]">
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="font-semibold">Compose</h2>
          <form onSubmit={send} className="mt-4 space-y-3">
            <label className="field-label">Client email
              <input value={recipient} onChange={(event) => setRecipient(event.target.value)} type="email" className="input" placeholder="Client email, e.g. ada@example.com" required />
            </label>
            <label className="field-label">Subject
              <input value={subject} onChange={(event) => setSubject(event.target.value)} className="input" placeholder="Subject, e.g. Proposal for the rollout" required />
            </label>
            <label className="field-label">Lead ID (optional)
              <input value={leadId} onChange={(event) => setLeadId(event.target.value)} className="input" placeholder="Lead ID (optional), e.g. 12" />
            </label>
            <label className="field-label">Message body
              <textarea value={body} onChange={(event) => setBody(event.target.value)} className="input min-h-40 resize-none" placeholder="Write your message…" required />
            </label>
            <button className="primary-button w-full" disabled={busy}>{busy ? "Sending…" : "Send email"}</button>
          </form>
          <button disabled className="mt-3 w-full cursor-not-allowed rounded-xl border border-slate-200 px-3 py-2 text-sm text-slate-400">WhatsApp · coming soon</button>
        </section>

        <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
          <div className="border-b border-slate-100 p-5">
            <h2 className="font-semibold">Sent mail</h2>
            <p className="mt-1 text-sm text-slate-500">Only your own messages, or your team&apos;s messages if you are a manager.</p>
          </div>
          <div className="divide-y divide-slate-100">
            {messages.map((item) => (
              <article key={item.id} className="p-5">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <h3 className="font-medium">{item.subject}</h3>
                    <p className="mt-1 text-xs text-slate-500">To {item.recipient_email} · {formatDate(item.sent_at ?? item.created_at, true)}</p>
                  </div>
                  <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${TONE[item.status] ?? "bg-slate-100 text-slate-500"}`}>{item.status}</span>
                </div>
                <p className="mt-2 whitespace-pre-wrap text-sm text-slate-600">{item.body}</p>
                {item.error && <p className="mt-2 text-xs text-rose-600">{item.error}</p>}
              </article>
            ))}
            {messages.length === 0 && <p className="p-8 text-center text-sm text-slate-500">No emails sent yet.</p>}
          </div>
        </section>
      </div>
    </div>
  );
}
