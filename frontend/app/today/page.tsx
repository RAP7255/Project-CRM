"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { apiFetch, formatDate } from "@/lib/api";
import Icon, { type IconName } from "@/components/ui/icons";

type TodayCounts = { overdue: number; due_soon: number; at_risk_deals: number; leads_need_attention: number };
type TodayItem = {
  key: string;
  kind: string;
  title: string;
  detail: string;
  priority: string;
  link: string;
  due_at: string | null;
};
type Today = {
  role: string;
  role_label: string;
  date: string;
  counts: TodayCounts;
  items: TodayItem[];
};

const PRIORITY: Record<string, string> = {
  high: "bg-rose-50 text-rose-700 border-rose-100",
  medium: "bg-amber-50 text-amber-700 border-amber-100",
  low: "bg-slate-50 text-slate-600 border-slate-100",
};

const ICON: Record<string, IconName> = {
  overdue_follow_up: "clock",
  due_soon: "calendar",
  lead_follow_up: "target",
  deal_risk: "alert",
};

function greeting(): string {
  const hour = new Date().getHours();
  return hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
}

export default function TodayPage() {
  const [today, setToday] = useState<Today | null>(null);
  const [message, setMessage] = useState("Loading your day…");

  useEffect(() => {
    let active = true;
    apiFetch<Today>("/ai/today")
      .then((result) => {
        if (!active) return;
        setToday(result);
        setMessage("");
      })
      .catch((reason: unknown) => {
        if (!active) return;
        setMessage(reason instanceof Error ? reason.message : "Could not load today's priorities.");
      });
    return () => { active = false; };
  }, []);

  if (message) {
    return <div className="p-5 md:p-8"><div className="rounded-2xl border border-slate-200 bg-surface p-10 text-center text-slate-500">{message}</div></div>;
  }

  if (!today) {
    return (
      <div className="p-5 md:p-8">
        <div className="mb-6 h-20 animate-pulse rounded-2xl bg-surface" />
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, index) => <div key={index} className="h-28 animate-pulse rounded-2xl bg-surface" />)}
        </div>
        <div className="mt-6 h-80 animate-pulse rounded-2xl bg-surface" />
      </div>
    );
  }

  const high = today.items.filter((item) => item.priority === "high");
  const next = today.items.filter((item) => item.priority !== "high");

  return (
    <div className="p-5 md:p-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-indigo-600">{today.role_label} workspace</p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight">{greeting()}, here is your day</h1>
          <p className="mt-2 text-sm text-slate-500">{formatDate(`${today.date}T00:00:00`)} · Focus on the items below, then update the record so the next person has context.</p>
        </div>
        <div className="flex gap-2">
          <Link href="/dashboard" className="soft-button">Dashboard</Link>
          <Link href="/activities" className="primary-button">Open activities</Link>
        </div>
      </header>

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Today at a glance">
        <Metric label="Overdue follow-ups" value={today.counts.overdue} tone="rose" hint="Past their due date" />
        <Metric label="Due soon" value={today.counts.due_soon} tone="amber" hint="Within the next 24 hours" />
        <Metric label="Deals at risk" value={today.counts.at_risk_deals} tone="indigo" hint="Stalled or past close date" />
        <Metric label="Leads to re-engage" value={today.counts.leads_need_attention} tone="sky" hint="No recent interaction" />
      </section>

      {today.items.length === 0 ? (
        <section className="mt-6 rounded-2xl border border-emerald-100 bg-emerald-50 p-10 text-center">
          <p className="text-lg font-semibold text-emerald-900">You are all caught up</p>
          <p className="mt-1 text-sm text-emerald-800">No overdue follow-ups or risky deals right now. Use the time to log a recent conversation or plan tomorrow.</p>
          <Link href="/" className="primary-button mt-5 inline-flex">Open leads</Link>
        </section>
      ) : (
        <div className="mt-6 grid gap-6 xl:grid-cols-[1.35fr_1fr]">
          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
            <div className="flex items-center justify-between border-b border-slate-100 p-5">
              <div>
                <h2 className="font-semibold">Do now</h2>
                <p className="mt-1 text-sm text-slate-500">High-priority items that need action today.</p>
              </div>
              <span className="rounded-full bg-rose-50 px-2.5 py-1 text-xs font-semibold text-rose-700">{high.length}</span>
            </div>
            <div className="divide-y divide-slate-100">
              {high.map((item) => <Row key={item.key} item={item} />)}
              {high.length === 0 && <p className="p-8 text-center text-sm text-slate-500">Nothing critical right now.</p>}
            </div>
          </section>

          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
            <div className="border-b border-slate-100 p-5">
              <h2 className="font-semibold">Next up</h2>
              <p className="mt-1 text-sm text-slate-500">Useful work when the urgent list is clear.</p>
            </div>
            <div className="divide-y divide-slate-100">
              {next.map((item) => <Row key={item.key} item={item} />)}
              {next.length === 0 && <p className="p-8 text-center text-sm text-slate-500">No medium-priority items.</p>}
            </div>
          </section>
        </div>
      )}
    </div>
  );
}

function Metric({ label, value, hint, tone }: { label: string; value: number; hint: string; tone: string }) {
  const bar: Record<string, string> = {
    rose: "bg-rose-500",
    amber: "bg-amber-500",
    indigo: "bg-indigo-500",
    sky: "bg-sky-500",
  };
  return (
    <article className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
      <div className={`mb-4 h-1.5 w-10 rounded-full ${bar[tone] ?? bar.indigo}`} />
      <p className="text-sm text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-bold tracking-tight">{new Intl.NumberFormat("en-IN").format(value)}</p>
      <p className="mt-1 text-xs text-slate-400">{hint}</p>
    </article>
  );
}

function Row({ item }: { item: TodayItem }) {
  return (
    <Link href={item.link} className="flex gap-3 p-4 transition hover:bg-slate-50">
      <span aria-hidden className="mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-slate-100 text-slate-600"><Icon name={ICON[item.kind] ?? "target"} className="h-4 w-4" /></span>
      <span className="min-w-0 flex-1">
        <span className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-semibold text-slate-900">{item.title}</span>
          <span className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${PRIORITY[item.priority] ?? PRIORITY.low}`}>{item.priority}</span>
        </span>
        <span className="mt-1 block text-sm text-slate-500">{item.detail}</span>
        {item.due_at && <span className="mt-1 block text-xs text-slate-400">Due {formatDate(item.due_at, true)}</span>}
      </span>
    </Link>
  );
}
