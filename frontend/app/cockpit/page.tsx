"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { ApiError, apiFetch, authToken, formatCurrency, formatDate } from "@/lib/api";

type Metric = {
  key: string;
  label: string;
  value: number | string;
  format: string;
  hint: string | null;
  tone: string;
};

type ForecastBucket = { key: string; label: string; value: number; count: number; tone: string };
type TeamRow = {
  user_id: number;
  name: string;
  role: string;
  open_deals: number;
  pipeline_value: number;
  overdue_followups: number;
  leads: number;
  win_rate: number;
  last_activity_at: string | null;
  flag: string | null;
};
type Hygiene = {
  opportunity_id: number;
  name: string;
  owner: string | null;
  amount: number;
  risk_level: string;
  risk_score: number;
  reasons: string[];
  recommended_action: string;
  link: string;
};
type Coaching = { agent_id: number; agent: string; signal: string; detail: string; severity: string };
type Win = { opportunity_id: number; name: string; owner: string | null; amount: number; won_at: string | null };
type Cockpit = {
  role: string;
  role_label: string;
  as_of: string;
  metrics: Metric[];
  forecast: ForecastBucket[];
  team_load: TeamRow[];
  hygiene: Hygiene[];
  coaching: Coaching[];
  recent_wins: Win[];
};

const TONE: Record<string, string> = {
  indigo: "bg-indigo-500",
  sky: "bg-sky-500",
  emerald: "bg-emerald-500",
  amber: "bg-amber-500",
  rose: "bg-rose-500",
};

const SEVERITY: Record<string, string> = {
  warning: "border-amber-200 bg-amber-50 text-amber-900",
  info: "border-sky-200 bg-sky-50 text-sky-900",
};

function displayValue(value: number | string, format: string): string {
  if (typeof value === "string") return value;
  if (format === "currency") return formatCurrency(value);
  if (format === "percent") return `${value}%`;
  return new Intl.NumberFormat("en-IN", { maximumFractionDigits: 1 }).format(value);
}

export default function CockpitPage() {
  const [cockpit, setCockpit] = useState<Cockpit | null>(null);
  const [message, setMessage] = useState("Loading the team cockpit…");
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    if (!authToken()) {
      setMessage("Sign in to view the team cockpit.");
      return;
    }
    setRefreshing(true);
    try {
      setCockpit(await apiFetch<Cockpit>("/cockpit"));
      setMessage("");
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 403) {
        setMessage("The team cockpit is available to Managers only.");
      } else {
        setMessage(reason instanceof Error ? reason.message : "Could not load the team cockpit.");
      }
    } finally {
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  if (message) {
    return (
      <div className="p-5 md:p-8">
        <div className="rounded-2xl border border-slate-200 bg-surface p-10 text-center text-slate-500">{message}</div>
      </div>
    );
  }

  if (!cockpit) {
    return (
      <div className="p-5 md:p-8">
        <div className="mb-6 h-24 animate-pulse rounded-2xl bg-surface" />
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 6 }).map((_, index) => <div key={index} className="h-28 animate-pulse rounded-2xl bg-surface" />)}
        </div>
        <div className="mt-6 h-96 animate-pulse rounded-2xl bg-surface" />
      </div>
    );
  }

  const maxForecast = Math.max(...cockpit.forecast.map((bucket) => bucket.value), 1);
  const warnings = cockpit.coaching.filter((item) => item.severity === "warning").length;

  return (
    <div className="p-5 md:p-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-indigo-600">{cockpit.role_label} workspace</p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight">Team cockpit</h1>
          <p className="mt-2 max-w-2xl text-sm text-slate-500">
            Forecast, workload, pipeline hygiene, and coaching signals for everyone you can see. Updated {formatDate(cockpit.as_of, true)}.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link href="/today" className="soft-button">Today</Link>
          <Link href="/pipeline" className="soft-button">Pipeline</Link>
          <button onClick={() => void load()} className="primary-button" disabled={refreshing}>
            {refreshing ? "Refreshing…" : "Refresh"}
          </button>
        </div>
      </header>

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3" aria-label="Team performance at a glance">
        {cockpit.metrics.map((metric) => (
          <article key={metric.key} className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
            <div className={`mb-4 h-1.5 w-10 rounded-full ${TONE[metric.tone] ?? TONE.indigo}`} />
            <p className="text-sm text-slate-500">{metric.label}</p>
            <p className="mt-1 text-2xl font-bold tracking-tight">{displayValue(metric.value, metric.format)}</p>
            {metric.hint && <p className="mt-1 text-xs text-slate-400">{metric.hint}</p>}
          </article>
        ))}
      </section>

      <div className="mt-6 grid gap-6 xl:grid-cols-[1fr_1.4fr]">
        <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="font-semibold">Forecast</h2>
              <p className="mt-1 text-sm text-slate-500">Open pipeline grouped by confidence.</p>
            </div>
            <span className="rounded-full bg-indigo-50 px-2.5 py-1 text-xs font-semibold text-indigo-700">
              {cockpit.forecast.reduce((sum, bucket) => sum + bucket.count, 0)} deals
            </span>
          </div>
          <div className="mt-5 space-y-4">
            {cockpit.forecast.map((bucket) => (
              <div key={bucket.key}>
                <div className="flex items-end justify-between gap-3 text-sm">
                  <span className="font-medium text-slate-700">{bucket.label}</span>
                  <span className="text-slate-500">{formatCurrency(bucket.value)} · {bucket.count}</span>
                </div>
                <div className="mt-2 h-2.5 overflow-hidden rounded-full bg-slate-100">
                  <div
                    className={`h-full rounded-full ${TONE[bucket.tone] ?? TONE.indigo}`}
                    style={{ width: `${Math.max(4, (bucket.value / maxForecast) * 100)}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
          <div className="flex items-start justify-between gap-3 border-b border-slate-100 p-5">
            <div>
              <h2 className="font-semibold">Team workload</h2>
              <p className="mt-1 text-sm text-slate-500">Who needs attention today, and why.</p>
            </div>
            {warnings > 0 && (
              <span className="rounded-full bg-amber-50 px-2.5 py-1 text-xs font-semibold text-amber-700">{warnings} warning{warnings === 1 ? "" : "s"}</span>
            )}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-5 py-3 font-semibold">Member</th>
                  <th className="px-3 py-3 font-semibold">Open</th>
                  <th className="px-3 py-3 font-semibold">Pipeline</th>
                  <th className="px-3 py-3 font-semibold">Overdue</th>
                  <th className="px-3 py-3 font-semibold">Leads</th>
                  <th className="px-3 py-3 font-semibold">Win rate</th>
                  <th className="px-5 py-3 font-semibold">Last activity</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {cockpit.team_load.map((row) => (
                  <tr key={row.user_id} className="align-top">
                    <td className="px-5 py-4">
                      <p className="font-medium text-slate-900">{row.name}</p>
                      <p className="text-xs text-slate-500">{row.role}</p>
                      {row.flag && <span className="mt-1 inline-block rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-700">{row.flag}</span>}
                    </td>
                    <td className="px-3 py-4 text-slate-600">{row.open_deals}</td>
                    <td className="px-3 py-4 text-slate-600">{formatCurrency(row.pipeline_value)}</td>
                    <td className={`px-3 py-4 font-medium ${row.overdue_followups > 0 ? "text-rose-600" : "text-slate-600"}`}>{row.overdue_followups}</td>
                    <td className="px-3 py-4 text-slate-600">{row.leads}</td>
                    <td className="px-3 py-4 text-slate-600">{row.win_rate}%</td>
                    <td className="px-5 py-4 text-slate-500">{formatDate(row.last_activity_at, true)}</td>
                  </tr>
                ))}
                {cockpit.team_load.length === 0 && (
                  <tr>
                    <td colSpan={7} className="px-5 py-10 text-center text-slate-500">No team members yet.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="font-semibold">Pipeline hygiene</h2>
              <p className="mt-1 text-sm text-slate-500">Deals that need a decision, a date, or a next step.</p>
            </div>
            <span className="rounded-full bg-rose-50 px-2.5 py-1 text-xs font-semibold text-rose-700">{cockpit.hygiene.length}</span>
          </div>
          <div className="mt-4 space-y-3">
            {cockpit.hygiene.map((item) => (
              <Link key={item.opportunity_id} href={item.link} className="block rounded-xl border border-slate-100 bg-slate-50 p-4 transition hover:border-indigo-200 hover:bg-indigo-50/40">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="font-medium text-slate-900">{item.name}</p>
                    <p className="mt-0.5 text-xs text-slate-500">{item.owner ?? "Unassigned"} · {formatCurrency(item.amount)}</p>
                  </div>
                  <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${item.risk_level === "high" ? "bg-rose-100 text-rose-700" : "bg-amber-100 text-amber-700"}`}>
                    {item.risk_level === "high" ? "At risk" : "Watch"} · {item.risk_score}
                  </span>
                </div>
                {item.reasons[0] && <p className="mt-2 text-sm text-slate-600">{item.reasons[0]}</p>}
                <p className="mt-2 text-xs font-medium text-indigo-700">{item.recommended_action}</p>
              </Link>
            ))}
            {cockpit.hygiene.length === 0 && <p className="py-8 text-center text-sm text-slate-500">No risky deals right now.</p>}
          </div>
        </section>

        <div className="space-y-6">
          <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
            <h2 className="font-semibold">Coaching signals</h2>
            <p className="mt-1 text-sm text-slate-500">Start a conversation, not an automatic warning.</p>
            <div className="mt-4 space-y-3">
              {cockpit.coaching.map((item, index) => (
                <article key={`${item.agent_id}-${item.signal}-${index}`} className={`rounded-xl border p-4 ${SEVERITY[item.severity] ?? SEVERITY.info}`}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-sm font-semibold">{item.signal}</p>
                    <span className="text-xs">{item.agent}</span>
                  </div>
                  <p className="mt-1 text-sm opacity-90">{item.detail}</p>
                </article>
              ))}
              {cockpit.coaching.length === 0 && <p className="py-6 text-center text-sm text-slate-500">No coaching signals this week.</p>}
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
            <h2 className="font-semibold">Recent wins</h2>
            <div className="mt-4 space-y-2">
              {cockpit.recent_wins.map((win) => (
                <Link key={win.opportunity_id} href={`/pipeline?deal=${win.opportunity_id}`} className="flex items-center justify-between gap-3 rounded-xl border border-emerald-100 bg-emerald-50/60 px-4 py-3">
                  <span>
                    <span className="block text-sm font-medium text-emerald-950">{win.name}</span>
                    <span className="block text-xs text-emerald-700">{win.owner ?? "Unassigned"} · {formatDate(win.won_at, true)}</span>
                  </span>
                  <span className="shrink-0 text-sm font-semibold text-emerald-800">{formatCurrency(win.amount)}</span>
                </Link>
              ))}
              {cockpit.recent_wins.length === 0 && <p className="py-6 text-center text-sm text-slate-500">No wins logged in the last 30 days.</p>}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
