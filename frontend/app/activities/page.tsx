"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";

type ActivityType = "call" | "email" | "meeting" | "note" | "task" | "follow_up";
type Activity = { id: number; type: ActivityType; subject: string; description: string | null; due_at: string | null; is_completed: boolean; created_at: string };
const api = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";
const labels: Record<ActivityType, string> = { call: "Call", email: "Email", meeting: "Meeting", note: "Note", task: "Task", follow_up: "Follow-up" };

export default function ActivitiesPage() {
  const [items, setItems] = useState<Activity[]>([]);
  const [message, setMessage] = useState("Loading activities…");
  const [error, setError] = useState("");
  const [showForm, setShowForm] = useState(false);

  async function load(token: string) {
    const response = await fetch(`${api}/activities`, { headers: { Authorization: `Bearer ${token}` } });
    if (!response.ok) throw new Error("Could not load activities");
    setItems(await response.json() as Activity[]);
  }

  useEffect(() => {
    async function initialize() {
      const token = localStorage.getItem("ai-crm-token");
      if (!token) { setMessage("Sign in from the Leads workspace to access activities."); return; }
      try { await load(token); setMessage(""); } catch (reason) { setMessage(reason instanceof Error ? reason.message : "Could not load activities"); }
    }
    void initialize();
  }, []);

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setError("");
    const token = localStorage.getItem("ai-crm-token"); if (!token) return;
    const form = new FormData(event.currentTarget);
    const dueValue = String(form.get("due_at") ?? "");
    const payload = { type: String(form.get("type")) as ActivityType, subject: String(form.get("subject")).trim(), description: String(form.get("description")).trim() || null, due_at: dueValue ? new Date(dueValue).toISOString() : null };
    try {
      const response = await fetch(`${api}/activities`, { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify(payload) });
      const result = await response.json() as Activity | { detail?: string };
      if (!response.ok) throw new Error("detail" in result ? result.detail : "Could not create activity");
      setItems((current) => [result as Activity, ...current]); setShowForm(false);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not create activity"); }
  }

  async function complete(item: Activity) {
    const token = localStorage.getItem("ai-crm-token"); if (!token) return;
    const response = await fetch(`${api}/activities/${item.id}`, { method: "PATCH", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify({ is_completed: !item.is_completed }) });
    if (response.ok) setItems((current) => current.map((entry) => entry.id === item.id ? { ...entry, is_completed: !entry.is_completed } : entry));
  }

  const pending = items.filter((item) => !item.is_completed);
  const completeItems = items.filter((item) => item.is_completed);
  return <main className="min-h-screen bg-app p-5 text-slate-900 md:p-8"><header className="mx-auto mb-8 flex max-w-7xl flex-wrap items-center justify-between gap-4"><div><p className="text-sm font-medium text-indigo-600">Sales workspace</p><h1 className="mt-1 text-3xl font-bold">Activities & follow-ups</h1></div><nav className="flex gap-2"><Link href="/dashboard" className="soft-button">Dashboard</Link><Link href="/" className="soft-button">Leads</Link><button onClick={() => setShowForm(true)} className="primary-button">+ Activity</button></nav></header><section className="mx-auto max-w-7xl">{error && <p className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}<div className="mb-6 grid gap-4 sm:grid-cols-3"><Card label="Open items" value={pending.length}/><Card label="Completed" value={completeItems.length}/><Card label="Due today" value={pending.filter((item) => item.due_at && new Date(item.due_at).toDateString() === new Date().toDateString()).length}/></div>{message ? <div className="rounded-2xl border border-slate-200 bg-surface p-10 text-center text-slate-500">{message}</div> : <div className="grid gap-6 lg:grid-cols-2"><ActivityColumn title="Open" items={pending} complete={complete}/><ActivityColumn title="Completed" items={completeItems} complete={complete}/></div>}</section>{showForm && <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 grid place-items-center bg-slate-950/40 p-4"><div className="w-full max-w-md rounded-2xl bg-surface p-6 shadow-2xl"><div className="mb-5 flex justify-between"><div><p className="text-sm font-medium text-indigo-600">Keep momentum</p><h2 className="text-xl font-bold">New activity</h2></div><button onClick={() => setShowForm(false)} className="text-xl text-slate-400">×</button></div><form onSubmit={create} className="space-y-3"><select className="input bg-surface" name="type" defaultValue="follow_up" aria-label="Activity type">{Object.entries(labels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select><input className="input" name="subject" placeholder="What needs to happen?" aria-label="Subject" required/><textarea className="input min-h-24 resize-none" name="description" placeholder="Details (optional)" aria-label="Details"/><label className="field-label">Due date<input className="input" name="due_at" type="datetime-local"/></label><button className="primary-button w-full">Create activity</button></form></div></div>}</main>;
}

function ActivityColumn({ title, items, complete }: { title: string; items: Activity[]; complete: (item: Activity) => Promise<void> }) { return <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm"><div className="mb-4 flex items-center justify-between"><h2 className="font-semibold">{title}</h2><span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs text-slate-500">{items.length}</span></div><div className="space-y-3">{items.length ? items.map((item) => <article key={item.id} className="rounded-xl border border-slate-100 bg-slate-50 p-4"><div className="flex gap-3"><input aria-label={`Mark ${item.subject} complete`} checked={item.is_completed} onChange={() => void complete(item)} type="checkbox" className="mt-1 h-4 w-4 accent-indigo-600"/><div className="min-w-0 flex-1"><div className="flex flex-wrap items-center justify-between gap-2"><p className={`font-medium ${item.is_completed ? "text-slate-400 line-through" : ""}`}>{item.subject}</p><span className="rounded-full bg-surface px-2 py-1 text-xs font-medium text-indigo-600">{labels[item.type]}</span></div>{item.description && <p className="mt-2 text-sm text-slate-600">{item.description}</p>}{item.due_at && <p className="mt-3 text-xs text-slate-500">Due {new Date(item.due_at).toLocaleString()}</p>}</div></div></article>) : <p className="py-8 text-center text-sm text-slate-500">Nothing here yet.</p>}</div></section>; }
function Card({ label, value }: { label: string; value: number }) { return <article className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm"><p className="text-sm text-slate-500">{label}</p><p className="mt-1 text-3xl font-bold">{value}</p></article>; }
