"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";

import { apiFetch, authToken, formatDate } from "@/lib/api";
import { useFeedback } from "@/components/ui/feedback";
import Icon from "@/components/ui/icons";
import { activityFormSchema, validateOrReport } from "@/lib/validation";

type Lead = {
  id: number;
  first_name: string;
  last_name: string;
  email: string | null;
  phone: string | null;
  source: string | null;
  status: string;
  notes: string | null;
  owner_id: number | null;
  owner_name: string | null;
  created_at: string;
};
type TimelineEvent = {
  kind: string;
  type: string;
  title: string;
  description: string | null;
  occurred_at: string;
  visibility: string;
  owner_id: number | null;
  owner_name: string | null;
  activity_id: number | null;
  attachment_count: number;
  metadata: Record<string, unknown>;
};
type Timeline = { entity_type: string; entity_id: number; events: TimelineEvent[] };
type Activity = {
  id: number;
  type: string;
  subject: string;
  description: string | null;
  visibility: string;
  is_completed: boolean;
  owner_id: number;
  due_at: string | null;
  follow_up_at: string | null;
  outcome: string | null;
  pain_points: string | null;
  objections: string | null;
  budget_signal: string | null;
  decision_maker: string | null;
  next_action: string | null;
  created_at: string;
};
type Attachment = { id: number; activity_id: number; original_name: string; content_type: string | null; size_bytes: number; created_at: string };
type DuplicateLead = {
  id: number;
  first_name: string;
  last_name: string;
  email: string | null;
  phone: string | null;
  status: string;
  owner_name: string | null;
  score: number;
  confidence: string;
  reasons: string[];
};
type NextAction = {
  lead_id: number;
  lead_name: string;
  action: string;
  channel: string;
  priority: string;
  reason: string;
  reasons: string[];
  suggested_due_at: string | null;
  days_since_activity: number | null;
  source: string;
  ai_note: string | null;
};

const TYPES = ["call", "email", "meeting", "whatsapp", "demo", "task", "follow_up", "note"];
type Status = "new" | "contacted" | "qualified" | "lost" | "converted";
const statusOrder: Record<Status, number> = { new: 0, contacted: 1, qualified: 2, converted: 3, lost: -1 };

function isStatusReversal(previous: Status, next: Status): boolean {
  if (previous === next) return false;
  if (next === "lost") return previous !== "new";
  if (previous === "converted") return true;
  return statusOrder[next] < statusOrder[previous];
}

export default function LeadDetailPage() {
  const params = useParams<{ id: string }>();
  const { confirm, prompt, toast } = useFeedback();
  const leadId = Number(params.id);
  const [lead, setLead] = useState<Lead | null>(null);
  const [timeline, setTimeline] = useState<Timeline | null>(null);
  const [activities, setActivities] = useState<Activity[]>([]);
  const [attachments, setAttachments] = useState<Record<number, Attachment[]>>({});
  const [nextAction, setNextAction] = useState<NextAction | null>(null);
  const [duplicates, setDuplicates] = useState<DuplicateLead[]>([]);
  const [selectedDuplicates, setSelectedDuplicates] = useState<number[]>([]);
  const [merging, setMerging] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("Loading customer timeline…");
  const [showComposer, setShowComposer] = useState(false);
  const [showConvert, setShowConvert] = useState(false);
  const [converting, setConverting] = useState(false);
  const [convertedDealId, setConvertedDealId] = useState<number | null>(null);

  const load = useCallback(async () => {
    if (!Number.isFinite(leadId)) {
      setMessage("Invalid lead.");
      return;
    }
    try {
      const [leadResult, timelineResult, activityResult] = await Promise.all([
        apiFetch<Lead>(`/leads/${leadId}`),
        apiFetch<Timeline>(`/timeline/lead/${leadId}`),
        apiFetch<Activity[]>(`/activities?lead_id=${leadId}&limit=100`),
      ]);
      setLead(leadResult);
      setTimeline(timelineResult);
      setActivities(activityResult);
      setMessage("");
      try {
        setNextAction(await apiFetch<NextAction>(`/ai/leads/${leadId}/next-action`));
      } catch {
        setNextAction(null);
      }
      try {
        const duplicateResult = await apiFetch<{ items: DuplicateLead[] }>(`/leads/${leadId}/duplicates`);
        setDuplicates(duplicateResult.items);
        setSelectedDuplicates((current) => current.filter((id) => duplicateResult.items.some((item) => item.id === id)));
      } catch {
        setDuplicates([]);
        setSelectedDuplicates([]);
      }
      const attachmentEntries = await Promise.all(
        activityResult.map(async (activity) => [activity.id, await apiFetch<Attachment[]>(`/activities/${activity.id}/attachments`)] as const),
      );
      setAttachments(Object.fromEntries(attachmentEntries));
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not load this customer.");
    }
  }, [leadId]);

  useEffect(() => { const timer = window.setTimeout(() => void load(), 0); return () => window.clearTimeout(timer); }, [load]);

  async function addEntry(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const values = Object.fromEntries(
      ["type", "visibility", "subject", "description", "outcome", "pain_points", "objections", "budget_signal", "decision_maker", "next_action", "follow_up_at"]
        .map((key) => [key, String(form.get(key) ?? "")]),
    );
    const check = validateOrReport(activityFormSchema, values);
    if (!check.ok) {
      setError(check.error);
      return;
    }
    const followUp = check.data.follow_up_at ?? "";
    const payload = {
      ...check.data,
      description: check.data.description || null,
      outcome: check.data.outcome || null,
      pain_points: check.data.pain_points || null,
      objections: check.data.objections || null,
      budget_signal: check.data.budget_signal || null,
      decision_maker: check.data.decision_maker || null,
      next_action: check.data.next_action || null,
      follow_up_at: followUp ? new Date(followUp).toISOString() : null,
      lead_id: leadId,
    };
    try {
      await apiFetch<Activity>("/activities", { method: "POST", body: JSON.stringify(payload) });
      formElement.reset();
      setShowComposer(false);
      await load();
      toast({ title: "Interaction logged", description: "The customer timeline has been updated.", tone: "success" });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save this interaction.");
    }
  }

  async function completeActivity(activity: Activity) {
    try {
      await apiFetch<Activity>(`/activities/${activity.id}`, { method: "PATCH", body: JSON.stringify({ is_completed: !activity.is_completed }) });
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update the activity.");
    }
  }

  async function upload(activityId: number, file: File) {
    setError("");
    const body = new FormData();
    body.append("file", file);
    try {
      await apiFetch<Attachment>(`/activities/${activityId}/attachments`, { method: "POST", body });
      await load();
      toast({ title: "File attached", description: file.name, tone: "success" });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not upload the attachment.");
    }
  }

  async function download(attachment: Attachment) {
    try {
      const token = authToken();
      const response = await fetch(`${process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1"}/activities/attachments/${attachment.id}/download`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!response.ok) throw new Error("Download failed");
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = attachment.original_name;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not download the attachment.");
    }
  }

  async function updateStatus(status: string) {
    if (!lead || status === lead.status) return;
    let statusReason: string | null = null;
    if (isStatusReversal(lead.status as Status, status as Status)) {
      const reason = await prompt({
        title: "Reverse this lead status?",
        description: `Moving this lead from ${lead.status} back to ${status} will alert the manager. Add a short reason for the audit trail.`,
        label: "Reason for reversing the status",
        placeholder: "e.g. Customer asked us to pause outreach",
        required: true,
        minLength: 3,
        confirmLabel: "Reverse status",
      });
      if (reason === null) return;
      statusReason = reason;
    }
    try {
      await apiFetch<Lead>(`/leads/${lead.id}`, { method: "PATCH", body: JSON.stringify({ status, ...(statusReason ? { status_reason: statusReason.trim() } : {}) }) });
      setLead({ ...lead, status });
      toast({ title: "Lead updated", description: `Status is now ${status}.`, tone: "success" });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update the lead.");
    }
  }

  function toggleDuplicate(id: number) {
    setSelectedDuplicates((current) => current.includes(id) ? current.filter((item) => item !== id) : [...current, id]);
  }

  async function convertToDeal(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!lead) return;
    const form = new FormData(event.currentTarget);
    const text = (key: string) => String(form.get(key) ?? "").trim();
    const number = (key: string) => (text(key) ? Number(text(key)) : null);
    const iso = (key: string) => (text(key) ? new Date(`${text(key)}T00:00:00`).toISOString() : null);
    const payload = {
      name: text("name") || `${lead.first_name} ${lead.last_name} solution deal`,
      amount: number("amount"),
      stage: text("stage") || "qualification",
      probability: number("probability") ?? 20,
      solution_type: text("solution_type") || null,
      oem_vendor: text("oem_vendor") || null,
      sku_reference: text("sku_reference") || null,
      license_seats: number("license_seats"),
      contract_term_months: number("contract_term_months"),
      renewal_date: iso("renewal_date"),
      tender_due_date: iso("tender_due_date"),
      quote_reference: text("quote_reference") || null,
      gross_margin_percent: number("gross_margin_percent"),
    };
    setConverting(true);
    setError("");
    try {
      const result = await apiFetch<{ opportunity: { id: number } }>(`/leads/${lead.id}/convert`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setConvertedDealId(result.opportunity.id);
      setLead({ ...lead, status: "converted" });
      setShowConvert(false);
      await load();
      toast({ title: "Lead converted", description: "A linked solution deal was created.", tone: "success" });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not convert this lead.");
    } finally {
      setConverting(false);
    }
  }

  async function mergeSelectedDuplicates() {
    if (!lead || selectedDuplicates.length === 0) return;
    const names = duplicates
      .filter((item) => selectedDuplicates.includes(item.id))
      .map((item) => `${item.first_name} ${item.last_name}`)
      .join(", ");
    const approved = await confirm({
      title: "Merge these leads?",
      description: `Merge ${names} into ${lead.first_name} ${lead.last_name}? Their activities and attachments will move to this lead, and the duplicate records will be archived.`,
      confirmLabel: "Merge leads",
      tone: "danger",
    });
    if (!approved) return;
    setMerging(true);
    setError("");
    try {
      await apiFetch(`/leads/${lead.id}/merge`, {
        method: "POST",
        body: JSON.stringify({ duplicate_ids: selectedDuplicates }),
      });
      setSelectedDuplicates([]);
      await load();
      toast({ title: "Leads merged", description: "Activities and attachments moved safely. Duplicates were archived.", tone: "success" });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not merge these leads.");
    } finally {
      setMerging(false);
    }
  }

  if (message) {
    return <div className="p-5 md:p-8"><div className="rounded-2xl border border-slate-200 bg-surface p-10 text-center text-slate-500">{message}</div></div>;
  }
  if (!lead) return null;

  return (
    <div className="p-5 md:p-8">
      <header className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link href="/" className="inline-flex items-center gap-1.5 text-sm font-medium text-indigo-600"><Icon name="arrow-left" className="h-4 w-4" /> Back to leads</Link>
          <h1 className="mt-2 text-3xl font-bold tracking-tight">{lead.first_name} {lead.last_name}</h1>
          <p className="mt-1 text-sm text-slate-500">{lead.email ?? "No email"} · {lead.phone ?? "No phone"} · Source: {lead.source ?? "—"}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select value={lead.status} onChange={(event) => void updateStatus(event.target.value)} className="input max-w-40 bg-surface" aria-label="Lead status">
            {["new", "contacted", "qualified", "lost", "converted"].map((status) => <option key={status} value={status}>{status}</option>)}
          </select>
          {lead.status !== "converted" && <button onClick={() => setShowConvert(true)} className="soft-button">Convert to solution deal</button>}
          <button onClick={() => setShowComposer((open) => !open)} className="primary-button">+ Log interaction</button>
        </div>
      </header>

      {convertedDealId !== null && (
        <p className="mb-5 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          Lead converted. <Link href={`/pipeline?deal=${convertedDealId}`} className="font-semibold underline">Open the solution deal</Link> to add SKUs, renewal dates, and margin.
        </p>
      )}

      {nextAction && (
        <section className="mb-6 overflow-hidden rounded-2xl border border-indigo-100 bg-surface shadow-sm">
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-indigo-100/70 bg-indigo-50/60 p-5">
            <div className="min-w-0">
              <p className="text-xs font-semibold uppercase tracking-wide text-indigo-600">Next best action</p>
              <h2 className="mt-1 text-xl font-bold text-slate-900">{nextAction.action}</h2>
              <p className="mt-1 text-sm text-slate-600">{nextAction.reason}</p>
            </div>
            <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${nextAction.priority === "high" ? "bg-rose-100 text-rose-700" : nextAction.priority === "medium" ? "bg-amber-100 text-amber-700" : "bg-slate-100 text-slate-600"}`}>
              {nextAction.priority} priority
            </span>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 p-5">
            <div className="space-y-1 text-sm text-slate-500">
              <p>
                {nextAction.channel === "none" ? "No channel needed" : `Suggested channel: ${nextAction.channel}`}
                {nextAction.suggested_due_at ? ` · Due ${formatDate(nextAction.suggested_due_at, true)}` : ""}
              </p>
              {nextAction.ai_note && <p className="text-slate-600">{nextAction.ai_note}</p>}
              {nextAction.days_since_activity !== null && <p className="text-xs text-slate-400">Last interaction {nextAction.days_since_activity} day(s) ago.</p>}
            </div>
            {nextAction.channel !== "none" && (
              <button onClick={() => setShowComposer(true)} className="soft-button">Log follow-up</button>
            )}
          </div>
        </section>
      )}

      {error && <p className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}

      {duplicates.length > 0 && (
        <section className="mb-6 overflow-hidden rounded-2xl border border-amber-200 bg-surface shadow-sm">
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-amber-100 bg-amber-50/70 p-5">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-amber-700">Possible duplicates</p>
              <h2 className="mt-1 text-lg font-bold text-slate-900">
                {duplicates.length} lead{duplicates.length === 1 ? "" : "s"} may be the same person
              </h2>
              <p className="mt-1 text-sm text-slate-600">
                Pick the records to merge into this lead. Their activities move here and the duplicate records are archived, never deleted.
              </p>
            </div>
            <button onClick={() => void mergeSelectedDuplicates()} className="primary-button" disabled={merging || selectedDuplicates.length === 0}>
              {merging ? "Merging…" : `Merge selected${selectedDuplicates.length ? ` (${selectedDuplicates.length})` : ""}`}
            </button>
          </div>
          <ul className="divide-y divide-slate-100">
            {duplicates.map((candidate) => (
              <li key={candidate.id} className="flex flex-wrap items-start gap-3 p-4">
                <input
                  type="checkbox"
                  id={`duplicate-${candidate.id}`}
                  checked={selectedDuplicates.includes(candidate.id)}
                  onChange={() => toggleDuplicate(candidate.id)}
                  className="mt-1 h-4 w-4 accent-indigo-600"
                />
                <label htmlFor={`duplicate-${candidate.id}`} className="min-w-0 flex-1 cursor-pointer">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="font-medium text-slate-900">{candidate.first_name} {candidate.last_name}</span>
                    <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${candidate.confidence === "high" ? "bg-rose-100 text-rose-700" : candidate.confidence === "medium" ? "bg-amber-100 text-amber-700" : "bg-slate-100 text-slate-600"}`}>
                      {candidate.confidence} match · {candidate.score}
                    </span>
                    <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-slate-600">{candidate.status}</span>
                  </span>
                  <span className="mt-1 block text-sm text-slate-500">
                    {candidate.email ?? "No email"} · {candidate.phone ?? "No phone"}{candidate.owner_name ? ` · Owner: ${candidate.owner_name}` : ""}
                  </span>
                  <span className="mt-1 block text-xs text-slate-500">{candidate.reasons.join(" · ")}</span>
                </label>
                <Link href={`/leads/${candidate.id}`} className="soft-button">Open</Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="grid gap-6 xl:grid-cols-[1fr_380px]">
        <section className="space-y-4">
          <div className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
            <div className="flex items-center justify-between">
              <h2 className="font-semibold">Customer timeline</h2>
              <span className="text-xs text-slate-500">{timeline?.events.length ?? 0} events</span>
            </div>
            <div className="mt-5 space-y-4">
              {timeline?.events.map((event, index) => (
                <article key={`${event.kind}-${event.activity_id ?? index}`} className="relative border-l-2 border-slate-100 pl-5">
                  <span className="absolute -left-1.5 top-1 h-3 w-3 rounded-full bg-indigo-500" />
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-slate-600">{(event.type.split(".").pop() ?? event.type).replaceAll("_", " ").toLowerCase()}</span>
                    {event.visibility === "private" && <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-700">Private · author only</span>}
                    <span className="text-xs text-slate-400">{formatDate(event.occurred_at, true)}</span>
                  </div>
                  <h3 className="mt-1 font-medium">{event.title}</h3>
                  {event.description && <p className="mt-1 whitespace-pre-line text-sm text-slate-600">{event.description}</p>}
                  <dl className="mt-2 grid gap-1 text-xs text-slate-500 sm:grid-cols-2">
                    {Object.entries(event.metadata)
                      .filter(([, value]) => value !== null && value !== undefined && value !== "" && value !== false)
                      .map(([key, value]) => (
                        <div key={key}>
                          <dt className="inline font-medium capitalize text-slate-600">{key.replaceAll("_", " ")}: </dt>
                          <dd className="inline">{typeof value === "object" ? JSON.stringify(value) : String(value)}</dd>
                        </div>
                      ))}
                  </dl>
                  {event.owner_name && <p className="mt-2 text-xs text-slate-400">By {event.owner_name}</p>}
                  {event.attachment_count > 0 && <p className="mt-1 text-xs text-indigo-600">{event.attachment_count} attachment{event.attachment_count === 1 ? "" : "s"}</p>}
                </article>
              ))}
              {timeline?.events.length === 0 && <p className="py-8 text-center text-sm text-slate-500">No interactions yet. Log the first call, email, or note.</p>}
            </div>
          </div>
        </section>

        <aside className="space-y-4">
          {showComposer && (
            <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
              <h2 className="font-semibold">Log interaction</h2>
              <form onSubmit={addEntry} className="mt-3 space-y-2.5">
                <div className="grid grid-cols-2 gap-2">
                  <label className="field-label">Interaction type
                    <select name="type" className="input bg-surface" defaultValue="call">
                      {TYPES.map((type) => <option key={type} value={type}>{type.replaceAll("_", " ")}</option>)}
                    </select>
                  </label>
                  <label className="field-label">Visibility
                    <select name="visibility" className="input bg-surface" defaultValue="shared">
                      <option value="shared">Shared</option>
                      <option value="private">Private (author only)</option>
                    </select>
                  </label>
                </div>
                <label className="field-label">Subject
                  <input name="subject" className="input" placeholder="Subject, e.g. Discovery call with Ada" required />
                </label>
                <label className="field-label">Description
                  <textarea name="description" className="input min-h-20 resize-none" placeholder="What happened? e.g. Discussed rollout timeline and budget" />
                </label>
                <label className="field-label">Outcome
                  <input name="outcome" className="input" placeholder="Outcome, e.g. Interested" />
                </label>
                <label className="field-label">Pain points
                  <input name="pain_points" className="input" placeholder="Pain points, e.g. Manual reporting" />
                </label>
                <label className="field-label">Objections
                  <input name="objections" className="input" placeholder="Objections, e.g. Budget for this quarter" />
                </label>
                <label className="field-label">Budget signal
                  <input name="budget_signal" className="input" placeholder="Budget signal, e.g. ₹25 lakh" />
                </label>
                <label className="field-label">Decision maker
                  <input name="decision_maker" className="input" placeholder="Decision maker, e.g. CFO" />
                </label>
                <label className="field-label">Next action
                  <input name="next_action" className="input" placeholder="Next action, e.g. Send proposal" />
                </label>
                <label className="field-label">Follow-up date
                  <input name="follow_up_at" type="datetime-local" className="input" />
                </label>
                <button className="primary-button w-full">Save interaction</button>
              </form>
            </section>
          )}

          <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
            <h2 className="font-semibold">Activities & files</h2>
            <p className="mt-1 text-xs text-slate-500">Attach proposals, contracts, or notes (10 MB limit).</p>
            <div className="mt-4 space-y-3">
              {activities.map((activity) => (
                <div key={activity.id} className="rounded-xl border border-slate-200 p-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="text-sm font-medium">{activity.subject}</p>
                      <p className="text-xs capitalize text-slate-500">{activity.type.replaceAll("_", " ")} · {activity.visibility}</p>
                    </div>
                    <button onClick={() => void completeActivity(activity)} className={`text-xs font-medium ${activity.is_completed ? "text-slate-400" : "text-emerald-600"}`}>
                      {activity.is_completed ? "Reopen" : "Complete"}
                    </button>
                  </div>
                  {(attachments[activity.id] ?? []).map((attachment) => (
                    <button key={attachment.id} onClick={() => void download(attachment)} className="mt-2 flex w-full items-center justify-between rounded-lg bg-slate-50 px-2 py-1.5 text-left text-xs hover:bg-slate-100">
                      <span className="truncate">{attachment.original_name}</span>
                      <span className="text-slate-400">{Math.max(1, Math.round(attachment.size_bytes / 1024))} KB</span>
                    </button>
                  ))}
                  <label className="mt-2 block cursor-pointer text-xs font-medium text-indigo-600">
                    + Attach file
                    <input type="file" className="hidden" onChange={(event) => { const file = event.target.files?.[0]; if (file) void upload(activity.id, file); event.target.value = ""; }} />
                  </label>
                </div>
              ))}
              {activities.length === 0 && <p className="text-sm text-slate-500">No activities yet.</p>}
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
            <h2 className="font-semibold">Lead summary</h2>
            <dl className="mt-3 space-y-2 text-sm">
              <div className="flex justify-between"><dt className="text-slate-500">Status</dt><dd className="font-medium capitalize">{lead.status}</dd></div>
              <div className="flex justify-between"><dt className="text-slate-500">Created</dt><dd>{formatDate(lead.created_at, true)}</dd></div>
              <div className="flex justify-between"><dt className="text-slate-500">Owner</dt><dd>{lead.owner_name ?? (lead.owner_id ? `User #${lead.owner_id}` : "Unassigned")}</dd></div>
            </dl>
            {lead.notes && <p className="mt-4 rounded-xl bg-slate-50 p-3 text-sm text-slate-600">{lead.notes}</p>}
          </section>
        </aside>
      </div>

      {showConvert && (
        <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/40 p-4">
          <form onSubmit={convertToDeal} className="mx-auto my-8 max-w-3xl rounded-2xl bg-surface p-6 shadow-xl">
            <div className="mb-5 flex items-start justify-between gap-4">
              <div>
                <p className="text-sm font-medium text-indigo-600">Convert qualified lead</p>
                <h2 className="text-xl font-bold">Create solution deal</h2>
                <p className="mt-1 text-sm text-slate-500">The lead is marked converted and a linked opportunity is created for the same owner.</p>
              </div>
              <button type="button" onClick={() => setShowConvert(false)} className="soft-button">Cancel</button>
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="field-label sm:col-span-2">Deal name
                <input name="name" className="input" defaultValue={`${lead.first_name} ${lead.last_name} solution deal`} />
              </label>
              <label className="field-label">Solution type
                <select name="solution_type" className="input bg-surface" defaultValue="software_licensing">
                  <option value="hardware">Hardware & devices</option>
                  <option value="software_licensing">Software licensing</option>
                  <option value="cloud">Cloud services</option>
                  <option value="cybersecurity">Cybersecurity</option>
                  <option value="managed_services">Managed services</option>
                  <option value="amc_support">AMC & support</option>
                  <option value="tender">Tender / RFP</option>
                  <option value="professional_services">Professional services</option>
                </select>
              </label>
              <label className="field-label">OEM / vendor
                <input name="oem_vendor" className="input" placeholder="Microsoft, Dell, Cisco…" />
              </label>
              <label className="field-label">Deal value (INR)
                <input name="amount" type="number" min="0" step="0.01" className="input" />
              </label>
              <label className="field-label">Probability
                <input name="probability" type="number" min="0" max="100" defaultValue={30} className="input" />
              </label>
              <label className="field-label">Stage
                <select name="stage" className="input bg-surface" defaultValue="qualification">
                  <option value="qualification">Qualified</option>
                  <option value="proposal">Proposal</option>
                  <option value="negotiation">Negotiation</option>
                </select>
              </label>
              <label className="field-label">SKU / product bundle
                <input name="sku_reference" className="input" placeholder="SKU or bundle" />
              </label>
              <label className="field-label">Quote reference
                <input name="quote_reference" className="input" placeholder="QT-2026-…" />
              </label>
              <label className="field-label">Licence / device seats
                <input name="license_seats" type="number" min="1" className="input" />
              </label>
              <label className="field-label">Contract term (months)
                <input name="contract_term_months" type="number" min="1" max="120" className="input" />
              </label>
              <label className="field-label">Renewal date
                <input name="renewal_date" type="date" className="input" />
              </label>
              <label className="field-label">Tender deadline
                <input name="tender_due_date" type="date" className="input" />
              </label>
              <label className="field-label">Gross margin %
                <input name="gross_margin_percent" type="number" min="0" max="100" step="0.01" className="input" />
              </label>
            </div>
            <button className="primary-button mt-6" type="submit" disabled={converting}>{converting ? "Converting…" : "Convert to solution deal"}</button>
          </form>
        </div>
      )}
    </div>
  );
}
