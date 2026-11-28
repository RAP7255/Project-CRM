"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

type Summary = {
  total_leads: number;
  new_leads: number;
  qualified_leads: number;
  open_opportunities: number;
  won_deals: number;
  lost_deals: number;
  pipeline_value: string;
  won_revenue: string;
  pending_follow_ups: number;
};

type Reminder = { id: number; type: string; subject: string; due_at: string; is_overdue: boolean };
type Notification = { id: number; title: string; body: string | null; kind: string; is_read: boolean; created_at: string };

const api = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";
const money = (value: string) => new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(Number(value));

export default function DashboardPage() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [reminders, setReminders] = useState<Reminder[]>([]);
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [message, setMessage] = useState("Loading your CRM workspace…");

  useEffect(() => {
    async function load() {
      const token = localStorage.getItem("ai-crm-token");
      if (!token) { setMessage("Sign in from the Leads page to access your dashboard."); return; }
      const headers = { Authorization: `Bearer ${token}` };
      try {
        const [summaryResult, remindersResult, notificationsResult] = await Promise.all([
          fetch(`${api}/dashboard/summary`, { headers }),
          fetch(`${api}/notifications/reminders/due`, { headers }),
          fetch(`${api}/notifications`, { headers }),
        ]);
        if (!summaryResult.ok || !remindersResult.ok || !notificationsResult.ok) throw new Error();
        setSummary(await summaryResult.json() as Summary);
        setReminders(await remindersResult.json() as Reminder[]);
        setNotifications(await notificationsResult.json() as Notification[]);
        setMessage("");
      } catch { setMessage("Could not load the dashboard. Confirm that the API is running and your session is active."); }
    }
    void load();
  }, []);

  async function readNotification(item: Notification) {
    if (item.is_read) return;
    const token = localStorage.getItem("ai-crm-token");
    if (!token) return;
    const response = await fetch(`${api}/notifications/${item.id}/read`, { method: "POST", headers: { Authorization: `Bearer ${token}` } });
    if (response.ok) setNotifications((current) => current.map((notice) => notice.id === item.id ? { ...notice, is_read: true } : notice));
  }

  const cards = summary ? [
    ["Pipeline value", money(summary.pipeline_value), "bg-indigo-500"],
    ["Won revenue", money(summary.won_revenue), "bg-emerald-500"],
    ["Open opportunities", String(summary.open_opportunities), "bg-sky-500"],
    ["Pending follow-ups", String(summary.pending_follow_ups), "bg-amber-500"],
  ] : [];

  return <main className="min-h-screen bg-[#f7f8fc] p-5 text-slate-900 md:p-8"><header className="mx-auto mb-8 flex max-w-7xl flex-wrap items-center justify-between gap-4"><div><p className="text-sm font-medium text-indigo-600">Clarity CRM</p><h1 className="mt-1 text-3xl font-bold">Sales dashboard</h1></div><nav className="flex gap-2"><Link href="/" className="soft-button">Leads</Link><Link href="/pipeline" className="soft-button">Pipeline</Link></nav></header><section className="mx-auto max-w-7xl">{message ? <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center text-slate-500">{message}</div> : <><div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{cards.map(([label, value, color]) => <article key={label} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"><div className={`mb-4 h-1.5 w-10 rounded-full ${color}`}/><p className="text-sm text-slate-500">{label}</p><p className="mt-1 text-3xl font-bold">{value}</p></article>)}</div><div className="mb-6 grid gap-4 md:grid-cols-3"><SmallMetric label="Total leads" value={summary?.total_leads ?? 0}/><SmallMetric label="New leads" value={summary?.new_leads ?? 0}/><SmallMetric label="Qualified leads" value={summary?.qualified_leads ?? 0}/></div><div className="grid gap-6 lg:grid-cols-2"><section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"><div className="mb-4 flex items-center justify-between"><div><h2 className="font-semibold">Due follow-ups</h2><p className="mt-1 text-sm text-slate-500">Keep sales conversations moving.</p></div><Link href="/" className="text-sm font-medium text-indigo-600">Open leads</Link></div><div className="space-y-3">{reminders.length ? reminders.map((reminder) => <article key={reminder.id} className="flex items-center justify-between rounded-xl bg-slate-50 px-4 py-3"><div><p className="font-medium">{reminder.subject}</p><p className="mt-1 text-xs capitalize text-slate-500">{reminder.type.replace("_", " ")} · {new Date(reminder.due_at).toLocaleDateString()}</p></div><span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${reminder.is_overdue ? "bg-rose-50 text-rose-700" : "bg-amber-50 text-amber-700"}`}>{reminder.is_overdue ? "Overdue" : "Upcoming"}</span></article>) : <p className="py-6 text-center text-sm text-slate-500">No overdue follow-ups. Nice work.</p>}</div></section><section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"><div className="mb-4"><h2 className="font-semibold">Notifications</h2><p className="mt-1 text-sm text-slate-500">Updates for your workspace.</p></div><div className="space-y-3">{notifications.length ? notifications.slice(0, 5).map((item) => <button key={item.id} onClick={() => void readNotification(item)} className={`block w-full rounded-xl px-4 py-3 text-left ${item.is_read ? "bg-slate-50" : "bg-indigo-50"}`}><p className="font-medium">{item.title}</p>{item.body && <p className="mt-1 text-sm text-slate-600">{item.body}</p>}<p className="mt-1 text-xs text-slate-400">{new Date(item.created_at).toLocaleDateString()}</p></button>) : <p className="py-6 text-center text-sm text-slate-500">No notifications yet.</p>}</div></section></div></>}</section></main>;
}

function SmallMetric({ label, value }: { label: string; value: number }) { return <div className="rounded-2xl border border-slate-200 bg-white p-5"><p className="text-sm text-slate-500">{label}</p><p className="mt-1 text-2xl font-bold">{value}</p></div>; }
