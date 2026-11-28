"use client";

import Link from "next/link";
import { FormEvent, useEffect, useMemo, useState } from "react";

type Status = "new" | "contacted" | "qualified" | "lost" | "converted";
type Lead = { id: number; first_name: string; last_name: string; email: string | null; phone: string | null; source: string | null; status: Status; created_at: string };
type User = { full_name: string; email: string; role: string };

const api = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";
const statuses: Status[] = ["new", "contacted", "qualified", "lost", "converted"];
const names: Record<Status, string> = { new: "New", contacted: "Contacted", qualified: "Qualified", lost: "Lost", converted: "Converted" };

export default function Home() {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [leads, setLeads] = useState<Lead[]>([]);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<Status | "all">("all");
  const [modal, setModal] = useState<"auth" | "lead" | null>(null);
  const [mode, setMode] = useState<"login" | "register">("login");
  const [error, setError] = useState("");
  const [status, setStatus] = useState("Checking API");

  async function fetchLeads(accessToken: string) {
    const response = await fetch(`${api}/leads`, { headers: { Authorization: `Bearer ${accessToken}` } });
    if (!response.ok) throw new Error("Could not load leads");
    setLeads(await response.json() as Lead[]);
  }

  useEffect(() => {
    async function restore() {
      try { const health = await fetch(`${api}/health`); setStatus(health.ok ? "API online" : "API needs attention"); } catch { setStatus("API offline"); }
      const saved = localStorage.getItem("ai-crm-token");
      if (!saved) return;
      try {
        const response = await fetch(`${api}/auth/me`, { headers: { Authorization: `Bearer ${saved}` } });
        if (!response.ok) throw new Error();
        setToken(saved); setUser(await response.json() as User); await fetchLeads(saved);
      } catch { localStorage.removeItem("ai-crm-token"); }
    }
    void restore();
  }, []);

  const shown = useMemo(() => leads.filter((lead) => (`${lead.first_name} ${lead.last_name} ${lead.email ?? ""}`).toLowerCase().includes(search.toLowerCase()) && (filter === "all" || lead.status === filter)), [leads, search, filter]);

  async function authenticate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setError("");
    const form = new FormData(event.currentTarget);
    const body = { email: form.get("email"), password: form.get("password"), ...(mode === "register" ? { full_name: form.get("full_name") } : {}) };
    try {
      const response = await fetch(`${api}/auth/${mode === "login" ? "login" : "register"}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const result = await response.json() as { detail?: string; access_token?: string; user?: User };
      if (!response.ok || !result.access_token || !result.user) throw new Error(result.detail ?? "Authentication failed");
      localStorage.setItem("ai-crm-token", result.access_token); setToken(result.access_token); setUser(result.user); await fetchLeads(result.access_token); setModal(null);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Authentication failed"); }
  }

  async function createLead(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!token) return; setError("");
    const form = new FormData(event.currentTarget);
    const payload = Object.fromEntries(["first_name", "last_name", "email", "phone", "source", "notes"].map((key) => [key, String(form.get(key) ?? "").trim() || null]));
    try {
      const response = await fetch(`${api}/leads`, { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify(payload) });
      const result = await response.json() as Lead | { detail?: string };
      if (!response.ok) throw new Error("detail" in result ? result.detail : "Could not create lead");
      setLeads((current) => [result as Lead, ...current]); setModal(null);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not create lead"); }
  }

  async function updateLeadStatus(lead: Lead, nextStatus: Status) {
    if (!token || nextStatus === lead.status) return;
    setError("");
    try {
      const response = await fetch(`${api}/leads/${lead.id}`, { method: "PATCH", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify({ status: nextStatus }) });
      const result = await response.json() as Lead | { detail?: string };
      if (!response.ok) throw new Error("detail" in result ? result.detail : "Could not update lead");
      setLeads((current) => current.map((item) => item.id === lead.id ? { ...item, status: nextStatus } : item));
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not update lead"); }
  }

  function openLead() { if (token) { setError(""); setModal("lead"); } else { setMode("login"); setModal("auth"); } }
  function signOut() { localStorage.removeItem("ai-crm-token"); setToken(null); setUser(null); setLeads([]); }

  return <main className="min-h-screen bg-[#f7f8fc] text-slate-900"><div className="mx-auto flex min-h-screen max-w-[1500px]">
    <aside className="hidden w-64 shrink-0 flex-col border-r border-slate-200 bg-white px-5 py-7 lg:flex"><div className="mb-12 flex items-center gap-3"><span className="grid h-9 w-9 place-items-center rounded-xl bg-indigo-600 font-black text-white">C</span><div><p className="font-semibold">Clarity</p><p className="text-xs text-slate-400">AI-powered CRM</p></div></div><nav className="space-y-2 text-sm font-medium"><Link className="block rounded-xl px-3 py-3 text-slate-500 hover:bg-slate-50" href="/dashboard">▦ Dashboard</Link><a className="block rounded-xl bg-indigo-50 px-3 py-3 text-indigo-700" href="#leads">◉ Leads</a><Link className="block rounded-xl px-3 py-3 text-slate-500 hover:bg-slate-50" href="/contacts">○ Contacts</Link><Link className="block rounded-xl px-3 py-3 text-slate-500 hover:bg-slate-50" href="/pipeline">◇ Pipeline</Link><Link className="block rounded-xl px-3 py-3 text-slate-500 hover:bg-slate-50" href="/activities">✓ Activities</Link><Link className="block rounded-xl px-3 py-3 text-slate-500 hover:bg-slate-50" href="/ai-assist">✦ AI Assist</Link></nav><div className="mt-auto rounded-2xl bg-slate-950 p-4 text-white"><p className="text-xs text-slate-300">Workspace status</p><p className="mt-1 text-sm font-semibold">{status}</p><p className="mt-3 text-xs text-emerald-300">● Core CRM active</p></div></aside>
    <section className="min-w-0 flex-1 p-5 md:p-8"><header className="mb-9 flex flex-wrap items-center justify-between gap-4"><div><p className="text-sm font-medium text-indigo-600">Sales workspace</p><h1 className="mt-1 text-3xl font-bold tracking-tight">Lead management</h1></div><div className="flex gap-3">{user ? <><span className="hidden self-center text-sm text-slate-500 sm:block">{user.full_name}</span><button onClick={signOut} className="soft-button">Sign out</button></> : <button onClick={() => { setMode("login"); setModal("auth"); }} className="soft-button">Sign in</button>}<button onClick={openLead} className="primary-button">+ New lead</button></div></header>
      {!user && <p className="mb-6 rounded-xl border border-indigo-100 bg-indigo-50 px-4 py-3 text-sm text-indigo-900">Sign in or create an account to manage live leads.</p>}{error && <p className="mb-6 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}
      <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4"><Metric label="All leads" value={leads.length} color="bg-indigo-500"/><Metric label="New" value={leads.filter((lead) => lead.status === "new").length} color="bg-sky-500"/><Metric label="Qualified" value={leads.filter((lead) => lead.status === "qualified").length} color="bg-emerald-500"/><Metric label="Converted" value={leads.filter((lead) => lead.status === "converted").length} color="bg-violet-500"/></div>
      <section id="leads" className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm"><div className="flex flex-col justify-between gap-4 border-b border-slate-100 p-5 lg:flex-row"><div><h2 className="font-semibold">Leads</h2><p className="mt-1 text-sm text-slate-500">Move people from first touch to conversion.</p></div><div className="flex flex-col gap-3 sm:flex-row"><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search name or email" className="input"/><select value={filter} onChange={(event) => setFilter(event.target.value as Status | "all")} className="input bg-white"><option value="all">All statuses</option>{statuses.map((item) => <option key={item} value={item}>{names[item]}</option>)}</select></div></div><div className="overflow-x-auto"><table className="w-full min-w-[700px] text-left text-sm"><thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400"><tr><th className="px-5 py-4">Lead</th><th className="px-5 py-4">Contact</th><th className="px-5 py-4">Source</th><th className="px-5 py-4">Status</th><th className="px-5 py-4">Created</th></tr></thead><tbody className="divide-y divide-slate-100">{shown.map((lead) => <tr key={lead.id}><td className="px-5 py-4"><span className="mr-3 inline-grid h-9 w-9 place-items-center rounded-full bg-indigo-100 text-xs font-bold text-indigo-700">{lead.first_name[0]}{lead.last_name[0]}</span><span className="font-medium">{lead.first_name} {lead.last_name}</span></td><td className="px-5 py-4 text-slate-500">{lead.email ?? lead.phone ?? "—"}</td><td className="px-5 py-4 text-slate-500">{lead.source ?? "—"}</td><td className="px-5 py-4"><div className="flex items-center gap-2"><Badge status={lead.status}/>{user && <select aria-label={`Update ${lead.first_name} ${lead.last_name}`} value={lead.status} onChange={(event) => void updateLeadStatus(lead, event.target.value as Status)} className="rounded-lg border border-slate-200 bg-white p-1 text-xs">{statuses.map((item) => <option key={item} value={item}>{names[item]}</option>)}</select>}</div></td><td className="px-5 py-4 text-slate-500">{new Intl.DateTimeFormat("en", { month: "short", day: "numeric" }).format(new Date(lead.created_at))}</td></tr>)}{shown.length === 0 && <tr><td colSpan={5} className="px-5 py-16 text-center text-slate-500">{user ? "No leads found. Create your first lead." : "Sign in to view your leads."}</td></tr>}</tbody></table></div></section>
    </section></div>
    {modal && <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/40 p-4"><div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-2xl"><div className="mb-5 flex justify-between"><div><p className="text-sm font-medium text-indigo-600">{modal === "auth" ? "Welcome to Clarity" : "Add to workspace"}</p><h2 className="text-xl font-bold">{modal === "auth" ? mode === "login" ? "Sign in" : "Create account" : "Create new lead"}</h2></div><button onClick={() => { setModal(null); setError(""); }} className="text-xl text-slate-400">×</button></div>{modal === "auth" ? <form onSubmit={authenticate} className="space-y-3">{mode === "register" && <input name="full_name" className="input" placeholder="Full name" required/>}<input name="email" type="email" className="input" placeholder="Email address" required/><input name="password" type="password" minLength={8} className="input" placeholder="Password (8+ characters)" required/><button className="primary-button w-full">{mode === "login" ? "Sign in" : "Create account"}</button><button type="button" onClick={() => setMode(mode === "login" ? "register" : "login")} className="w-full text-sm text-indigo-600">{mode === "login" ? "Need an account? Register" : "Already have an account? Sign in"}</button></form> : <form onSubmit={createLead} className="space-y-3"><div className="grid grid-cols-2 gap-3"><input name="first_name" className="input" placeholder="First name" required/><input name="last_name" className="input" placeholder="Last name" required/></div><input name="email" type="email" className="input" placeholder="Email address"/><input name="phone" className="input" placeholder="Phone number"/><input name="source" className="input" placeholder="Source (e.g. Referral)"/><textarea name="notes" className="input min-h-24 resize-none" placeholder="Notes"/><button className="primary-button w-full">Create lead</button></form>}</div></div>}
  </main>;
}

function Metric({ label, value, color }: { label: string; value: number; color: string }) { return <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"><div className={`mb-4 h-1.5 w-10 rounded-full ${color}`}/><p className="text-sm text-slate-500">{label}</p><p className="mt-1 text-3xl font-bold">{value}</p></div>; }
function Badge({ status }: { status: Status }) { const shades: Record<Status, string> = { new: "bg-sky-50 text-sky-700", contacted: "bg-amber-50 text-amber-700", qualified: "bg-emerald-50 text-emerald-700", lost: "bg-rose-50 text-rose-700", converted: "bg-violet-50 text-violet-700" }; return <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${shades[status]}`}>{names[status]}</span>; }
