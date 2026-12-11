"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";

import { apiDownload, apiFetch, authToken, clearToken, formatDate } from "@/lib/api";
import { useFeedback } from "@/components/ui/feedback";
import { leadFormSchema, validateOrReport } from "@/lib/validation";

type Status = "new" | "contacted" | "qualified" | "lost" | "converted";
type Lead = {
  id: number;
  first_name: string;
  last_name: string;
  email: string | null;
  phone: string | null;
  source: string | null;
  status: Status;
  created_at: string;
};
type SavedView = { name: string; search: string; filter: Status | "all" };

const statuses: Status[] = ["new", "contacted", "qualified", "lost", "converted"];
const statusOrder: Record<Status, number> = { new: 0, contacted: 1, qualified: 2, converted: 3, lost: -1 };

function isStatusReversal(previous: Status, next: Status): boolean {
  if (previous === next) return false;
  if (next === "lost") return previous !== "new";
  if (previous === "converted") return true;
  return statusOrder[next] < statusOrder[previous];
}
const names: Record<Status, string> = { new: "New", contacted: "Contacted", qualified: "Qualified", lost: "Lost", converted: "Converted" };

export default function Home() {
  const { confirm, prompt, toast } = useFeedback();
  const [leads, setLeads] = useState<Lead[]>([]);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<Status | "all">("all");
  const [modal, setModal] = useState<"lead" | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("Loading leads…");
  const [views, setViews] = useState<SavedView[]>([]);
  const [activeView, setActiveView] = useState("");
  const [exporting, setExporting] = useState(false);

  const fetchLeads = useCallback(async () => {
    try {
      setLeads(await apiFetch<Lead[]>("/leads"));
      setMessage("");
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not load leads");
    }
  }, []);

  useEffect(() => {
    async function restore() {
      const savedViews = window.localStorage.getItem("crm-lead-views");
      if (savedViews) {
        try { setViews(JSON.parse(savedViews) as SavedView[]); } catch { /* ignore corrupt saved views */ }
      }
      if (!authToken()) {
        setMessage("");
        return;
      }
      try {
        await fetchLeads();
      } catch {
        clearToken();
        setMessage("");
      }
    }
    void restore();
  }, [fetchLeads]);

  const shown = useMemo(
    () => leads.filter((lead) => (`${lead.first_name} ${lead.last_name} ${lead.email ?? ""}`).toLowerCase().includes(search.toLowerCase()) && (filter === "all" || lead.status === filter)),
    [leads, search, filter],
  );

  async function createLead(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!authToken()) return;
    setError("");
    const form = new FormData(event.currentTarget);
    const check = validateOrReport(leadFormSchema, Object.fromEntries(
      ["first_name", "last_name", "email", "phone", "source", "notes"].map((key) => [key, String(form.get(key) ?? "")]),
    ));
    if (!check.ok) {
      setError(check.error);
      return;
    }
    const payload = Object.fromEntries(
      Object.entries(check.data).map(([key, value]) => [key, value || null]),
    );
    try {
      const lead = await apiFetch<Lead>("/leads", { method: "POST", body: JSON.stringify(payload) });
      setLeads((current) => [lead, ...current]);
      setModal(null);
      toast({ title: "Lead created", description: `${lead.first_name} ${lead.last_name} was added to your workspace.`, tone: "success" });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create lead");
    }
  }

  async function updateLeadStatus(lead: Lead, nextStatus: Status) {
    if (nextStatus === lead.status) return;
    setError("");
    let statusReason: string | null = null;
    if (isStatusReversal(lead.status, nextStatus)) {
      const reason = await prompt({
        title: "Reverse this lead status?",
        description: `Moving ${lead.first_name} ${lead.last_name} from ${names[lead.status]} back to ${names[nextStatus]} will alert the manager. Add a short reason for the audit trail.`,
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
      await apiFetch<Lead>(`/leads/${lead.id}`, { method: "PATCH", body: JSON.stringify({ status: nextStatus, ...(statusReason ? { status_reason: statusReason.trim() } : {}) }) });
      setLeads((current) => current.map((item) => item.id === lead.id ? { ...item, status: nextStatus } : item));
      toast({ title: "Lead updated", description: `${lead.first_name} ${lead.last_name} is now ${names[nextStatus]}.`, tone: "success" });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update lead");
    }
  }

  function openLead() {
    if (!authToken()) return;
    setError("");
    setModal("lead");
  }

  async function saveView() {
    const name = await prompt({
      title: "Save this in view",
      description: "Views are stored on this device so you can return to the same search and status filter.",
      label: "View name",
      placeholder: "e.g. Hot referrals",
      required: true,
      minLength: 2,
      confirmLabel: "Save view",
    });
    if (!name) return;
    const next = [...views.filter((view) => view.name !== name), { name, search, filter }];
    setViews(next);
    setActiveView(name);
    window.localStorage.setItem("crm-lead-views", JSON.stringify(next));
    toast({ title: "View saved", description: name, tone: "success" });
  }

  function applyView(name: string) {
    setActiveView(name);
    const view = views.find((item) => item.name === name);
    if (!view) return;
    setSearch(view.search);
    setFilter(view.filter);
  }

  async function deleteView() {
    if (!activeView) return;
    const approved = await confirm({
      title: `Delete “${activeView}”?`,
      description: "This only removes the saved view from this device. Your leads are not affected.",
      confirmLabel: "Delete view",
      tone: "danger",
    });
    if (!approved) return;
    const next = views.filter((view) => view.name !== activeView);
    setViews(next);
    setActiveView("");
    window.localStorage.setItem("crm-lead-views", JSON.stringify(next));
    toast({ title: "View deleted", tone: "info" });
  }

  function exportLeads() {
    if (shown.length === 0) {
      setError("There are no leads in the current view to export.");
      return;
    }
    void downloadExport();
  }

  async function downloadExport() {
    setError("");
    setExporting(true);
    const params = new URLSearchParams();
    if (filter !== "all") params.set("status", filter);
    if (search.trim()) params.set("search", search.trim());
    try {
      const { blob, filename, rows, truncated } = await apiDownload(`/leads/export?${params.toString()}`);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename ?? `clarity-leads-${new Date().toISOString().slice(0, 10)}.csv`;
      anchor.click();
      URL.revokeObjectURL(url);
      const count = rows ?? shown.length;
      toast({
        title: "Export ready",
        description: `${count} lead${count === 1 ? "" : "s"} downloaded as CSV${truncated ? " (first 5,000 rows)" : ""}. The export was recorded in the audit log.`,
        tone: "success",
      });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not export leads.");
    } finally {
      setExporting(false);
    }
  }

  return (
    <div className="p-5 md:p-8">
      <header className="mb-7 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-indigo-600">Sales workspace</p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight">Lead management</h1>
          <p className="mt-2 text-sm text-slate-500">Capture, qualify, and convert every opportunity.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button onClick={exportLeads} className="soft-button" disabled={exporting}>
            {exporting ? "Exporting…" : "Export CSV"}
          </button>
          <button onClick={openLead} className="primary-button">+ New lead</button>
        </div>
      </header>

      {message === "Loading leads…" && (
        <p className="mb-6 rounded-xl border border-indigo-100 bg-indigo-50 px-4 py-3 text-sm text-indigo-900">
          Use the account menu in the top-right corner to sign in.
        </p>
      )}
      {error && <p className="mb-6 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}

      <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Metric label="All leads" value={leads.length} color="bg-indigo-500" />
        <Metric label="New" value={leads.filter((lead) => lead.status === "new").length} color="bg-sky-500" />
        <Metric label="Qualified" value={leads.filter((lead) => lead.status === "qualified").length} color="bg-emerald-500" />
        <Metric label="Converted" value={leads.filter((lead) => lead.status === "converted").length} color="bg-violet-500" />
      </div>

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
        <div className="flex flex-col justify-between gap-4 border-b border-slate-100 p-5 lg:flex-row lg:items-center">
          <div>
            <h2 className="font-semibold">Leads</h2>
            <p className="mt-1 text-sm text-slate-500">Move people from first touch to conversion.</p>
          </div>
          <div className="flex flex-col gap-3 sm:flex-row">
            <label className="field-label">Search leads
              <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search name or email" className="input" />
            </label>
            <label className="field-label">Status filter
              <select value={filter} onChange={(event) => setFilter(event.target.value as Status | "all")} className="input bg-surface">
                <option value="all">All statuses</option>
                {statuses.map((item) => <option key={item} value={item}>{names[item]}</option>)}
              </select>
            </label>
            <label className="field-label">Saved views
              <select value={activeView} onChange={(event) => applyView(event.target.value)} className="input bg-surface">
                <option value="">Saved views</option>
                {views.map((view) => <option key={view.name} value={view.name}>{view.name}</option>)}
              </select>
            </label>
            <button type="button" onClick={() => void saveView()} className="soft-button">Save view</button>
            {activeView && <button type="button" onClick={() => void deleteView()} className="soft-button text-rose-600" aria-label={`Delete ${activeView}`}>Delete</button>}
          </div>
        </div>
        {message ? (
          <p className="p-10 text-center text-slate-500">{message}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400">
                <tr>
                  <th className="px-5 py-4">Lead</th>
                  <th className="px-5 py-4">Contact</th>
                  <th className="px-5 py-4">Source</th>
                  <th className="px-5 py-4">Status</th>
                  <th className="px-5 py-4">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {shown.map((lead) => (
                  <tr key={lead.id} className="hover:bg-slate-50/60">
                    <td className="px-5 py-4">
                      <Link href={`/leads/${lead.id}`} className="flex items-center gap-3">
                        <span className="grid h-9 w-9 place-items-center rounded-full bg-indigo-100 text-xs font-bold text-indigo-700">{lead.first_name[0]}{lead.last_name[0]}</span>
                        <span className="font-medium text-slate-900 hover:text-indigo-700">{lead.first_name} {lead.last_name}</span>
                      </Link>
                    </td>
                    <td className="px-5 py-4 text-slate-500">{lead.email ?? lead.phone ?? "—"}</td>
                    <td className="px-5 py-4 text-slate-500">{lead.source ?? "—"}</td>
                    <td className="px-5 py-4">
                      <div className="flex items-center gap-2">
                        <Badge status={lead.status} />
                        <select
                          aria-label={`Update ${lead.first_name} ${lead.last_name}`}
                          value={lead.status}
                          onChange={(event) => void updateLeadStatus(lead, event.target.value as Status)}
                          className="rounded-lg border border-slate-200 bg-surface p-1 text-xs"
                        >
                          {statuses.map((item) => <option key={item} value={item}>{names[item]}</option>)}
                        </select>
                      </div>
                    </td>
                    <td className="px-5 py-4 text-slate-500">{formatDate(lead.created_at)}</td>
                  </tr>
                ))}
                {shown.length === 0 && (
                  <tr><td colSpan={5} className="px-5 py-12 text-center text-slate-500">No leads match this view yet.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {modal === "lead" && (
        <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 grid place-items-center bg-slate-950/40 p-4">
          <div className="max-h-[calc(100vh-2rem)] w-full max-w-md overflow-y-auto rounded-2xl bg-surface p-6 shadow-2xl">
            <div className="mb-5 flex justify-between">
              <div>
                <p className="text-sm font-medium text-indigo-600">Add to workspace</p>
                <h2 className="text-xl font-bold">Create new lead</h2>
              </div>
              <button onClick={() => { setModal(null); setError(""); }} className="text-xl text-slate-400" aria-label="Close dialog">×</button>
            </div>
            <form onSubmit={createLead} className="space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <label className="field-label">First name
                  <input name="first_name" className="input" placeholder="First name" required />
                </label>
                <label className="field-label">Last name
                  <input name="last_name" className="input" placeholder="Last name" required />
                </label>
              </div>
              <label className="field-label">Email
                <input name="email" type="email" className="input" placeholder="Email, e.g. ada@example.com" />
              </label>
              <label className="field-label">Phone
                <input name="phone" className="input" placeholder="Phone, e.g. +91 98765 43210" />
              </label>
              <label className="field-label">Source
                <input name="source" className="input" placeholder="Source (e.g. Referral)" />
              </label>
              <label className="field-label">Notes
                <textarea name="notes" className="input min-h-24 resize-none" placeholder="Notes, e.g. Referred by existing customer" />
              </label>
              <button className="primary-button w-full">Create lead</button>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

function Metric({ label, value, color }: { label: string; value: number; color: string }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
      <div className={`mb-4 h-1.5 w-10 rounded-full ${color}`} />
      <p className="text-sm text-slate-500">{label}</p>
      <p className="mt-1 text-3xl font-bold">{value}</p>
    </div>
  );
}

function Badge({ status }: { status: Status }) {
  const shades: Record<Status, string> = {
    new: "bg-sky-50 text-sky-700",
    contacted: "bg-amber-50 text-amber-700",
    qualified: "bg-emerald-50 text-emerald-700",
    lost: "bg-rose-50 text-rose-700",
    converted: "bg-violet-50 text-violet-700",
  };
  return <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${shades[status]}`}>{names[status]}</span>;
}
