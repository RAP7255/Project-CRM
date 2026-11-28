"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";

import { apiBase, apiFetch, authToken, clearToken, formatDate, saveToken } from "@/lib/api";
import { authFormSchema, leadFormSchema, validateOrReport } from "@/lib/validation";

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
type User = { full_name: string; email: string; role: string; role_label?: string | null };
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
  const [user, setUser] = useState<User | null>(null);
  const [leads, setLeads] = useState<Lead[]>([]);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<Status | "all">("all");
  const [modal, setModal] = useState<"auth" | "lead" | null>(null);
  const [mode, setMode] = useState<"login" | "register">("login");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("Loading leads…");
  const [views, setViews] = useState<SavedView[]>([]);
  const [activeView, setActiveView] = useState("");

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
        setUser(await apiFetch<User>("/auth/me"));
        await fetchLeads();
      } catch {
        clearToken();
        setUser(null);
        setMessage("");
      }
    }
    void restore();
  }, [fetchLeads]);

  const shown = useMemo(
    () => leads.filter((lead) => (`${lead.first_name} ${lead.last_name} ${lead.email ?? ""}`).toLowerCase().includes(search.toLowerCase()) && (filter === "all" || lead.status === filter)),
    [leads, search, filter],
  );

  async function authenticate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    const form = new FormData(event.currentTarget);
    const check = validateOrReport(authFormSchema, {
      email: String(form.get("email") ?? ""),
      password: String(form.get("password") ?? ""),
    });
    if (!check.ok) {
      setError(check.error);
      return;
    }
    const body = {
      ...check.data,
      ...(mode === "register" ? { full_name: String(form.get("full_name") ?? "").trim() } : {}),
    };
    try {
      const response = await fetch(`${apiBase}/auth/${mode === "login" ? "login" : "register"}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const result = (await response.json()) as { detail?: string; access_token?: string; user?: User };
      if (!response.ok || !result.access_token || !result.user) throw new Error(result.detail ?? "Authentication failed");
      saveToken(result.access_token);
      setUser(result.user);
      setModal(null);
      await fetchLeads();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Authentication failed");
    }
  }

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
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create lead");
    }
  }

  async function updateLeadStatus(lead: Lead, nextStatus: Status) {
    if (nextStatus === lead.status) return;
    setError("");
    let statusReason: string | null = null;
    if (isStatusReversal(lead.status, nextStatus)) {
      if (!window.confirm(`Moving ${lead.first_name} ${lead.last_name} from ${names[lead.status]} back to ${names[nextStatus]} will alert the manager. Continue?`)) return;
      statusReason = window.prompt("Reason for reversing the status (required)");
      if (!statusReason?.trim()) {
        setError("A reason is required when reversing a lead status.");
        return;
      }
    }
    try {
      await apiFetch<Lead>(`/leads/${lead.id}`, { method: "PATCH", body: JSON.stringify({ status: nextStatus, ...(statusReason ? { status_reason: statusReason.trim() } : {}) }) });
      setLeads((current) => current.map((item) => item.id === lead.id ? { ...item, status: nextStatus } : item));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update lead");
    }
  }

  function openLead() {
    if (authToken()) {
      setError("");
      setModal("lead");
    } else {
      setMode("login");
      setModal("auth");
    }
  }

  function saveView() {
    const name = window.prompt("Name this view (for example: Hot referrals)");
    if (!name?.trim()) return;
    const next = [...views.filter((view) => view.name !== name.trim()), { name: name.trim(), search, filter }];
    setViews(next);
    setActiveView(name.trim());
    window.localStorage.setItem("crm-lead-views", JSON.stringify(next));
  }

  function applyView(name: string) {
    setActiveView(name);
    const view = views.find((item) => item.name === name);
    if (!view) return;
    setSearch(view.search);
    setFilter(view.filter);
  }

  function deleteView() {
    if (!activeView) return;
    const next = views.filter((view) => view.name !== activeView);
    setViews(next);
    setActiveView("");
    window.localStorage.setItem("crm-lead-views", JSON.stringify(next));
  }

  function signOut() {
    clearToken();
    setUser(null);
    setLeads([]);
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
          {user ? (
            <>
              <span className="hidden self-center text-sm text-slate-500 sm:block">{user.full_name} · {user.role_label ?? user.role}</span>
              <button onClick={signOut} className="soft-button">Sign out</button>
            </>
          ) : (
            <button onClick={() => { setMode("login"); setModal("auth"); }} className="soft-button">Sign in</button>
          )}
          <button onClick={openLead} className="primary-button">+ New lead</button>
        </div>
      </header>

      {!user && message === "" && (
        <p className="mb-6 rounded-xl border border-indigo-100 bg-indigo-50 px-4 py-3 text-sm text-indigo-900">
          Sign in or accept an invitation to manage live leads.
        </p>
      )}
      {error && <p className="mb-6 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}

      <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Metric label="All leads" value={leads.length} color="bg-indigo-500" />
        <Metric label="New" value={leads.filter((lead) => lead.status === "new").length} color="bg-sky-500" />
        <Metric label="Qualified" value={leads.filter((lead) => lead.status === "qualified").length} color="bg-emerald-500" />
        <Metric label="Converted" value={leads.filter((lead) => lead.status === "converted").length} color="bg-violet-500" />
      </div>

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
        <div className="flex flex-col justify-between gap-4 border-b border-slate-100 p-5 lg:flex-row lg:items-center">
          <div>
            <h2 className="font-semibold">Leads</h2>
            <p className="mt-1 text-sm text-slate-500">Move people from first touch to conversion.</p>
          </div>
          <div className="flex flex-col gap-3 sm:flex-row">
            <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search name or email" className="input" aria-label="Search leads" />
            <select value={filter} onChange={(event) => setFilter(event.target.value as Status | "all")} className="input bg-white" aria-label="Filter by status">
              <option value="all">All statuses</option>
              {statuses.map((item) => <option key={item} value={item}>{names[item]}</option>)}
            </select>
            <select value={activeView} onChange={(event) => applyView(event.target.value)} className="input bg-white" aria-label="Saved views">
              <option value="">Saved views</option>
              {views.map((view) => <option key={view.name} value={view.name}>{view.name}</option>)}
            </select>
            <button type="button" onClick={saveView} className="soft-button">Save view</button>
            {activeView && <button type="button" onClick={deleteView} className="soft-button text-rose-600" aria-label={`Delete ${activeView}`}>Delete</button>}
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
                        {user && (
                          <select
                            aria-label={`Update ${lead.first_name} ${lead.last_name}`}
                            value={lead.status}
                            onChange={(event) => void updateLeadStatus(lead, event.target.value as Status)}
                            className="rounded-lg border border-slate-200 bg-white p-1 text-xs"
                          >
                            {statuses.map((item) => <option key={item} value={item}>{names[item]}</option>)}
                          </select>
                        )}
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

      {modal && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/40 p-4">
          <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-2xl">
            <div className="mb-5 flex justify-between">
              <div>
                <p className="text-sm font-medium text-indigo-600">{modal === "auth" ? "Welcome to Clarity" : "Add to workspace"}</p>
                <h2 className="text-xl font-bold">{modal === "auth" ? (mode === "login" ? "Sign in" : "Create account") : "Create new lead"}</h2>
              </div>
              <button onClick={() => { setModal(null); setError(""); }} className="text-xl text-slate-400" aria-label="Close dialog">×</button>
            </div>
            {modal === "auth" ? (
              <form onSubmit={authenticate} className="space-y-3">
                {mode === "register" && <input name="full_name" className="input" placeholder="Full name" required />}
                <input name="email" type="email" className="input" placeholder="Email address" required />
                <input name="password" type="password" minLength={8} className="input" placeholder="Password (8+ characters)" required />
                <button className="primary-button w-full">{mode === "login" ? "Sign in" : "Create account"}</button>
                <button type="button" onClick={() => setMode(mode === "login" ? "register" : "login")} className="w-full text-sm text-indigo-600">
                  {mode === "login" ? "Need an account? Register" : "Already have an account? Sign in"}
                </button>
              </form>
            ) : (
              <form onSubmit={createLead} className="space-y-3">
                <div className="grid grid-cols-2 gap-3">
                  <input name="first_name" className="input" placeholder="First name" required />
                  <input name="last_name" className="input" placeholder="Last name" required />
                </div>
                <input name="email" type="email" className="input" placeholder="Email, e.g. ada@example.com" />
                <input name="phone" className="input" placeholder="Phone, e.g. +91 98765 43210" />
                <input name="source" className="input" placeholder="Source (e.g. Referral)" />
                <textarea name="notes" className="input min-h-24 resize-none" placeholder="Notes, e.g. Referred by existing customer" />
                <button className="primary-button w-full">Create lead</button>
              </form>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function Metric({ label, value, color }: { label: string; value: number; color: string }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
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
