"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { ApiError, apiFetch, authToken, formatCurrency, formatDate } from "@/lib/api";
import Icon from "@/components/ui/icons";

type Metric = { key: string; label: string; value: number | string; format: string; hint: string | null; tone: string };
type Point = { label: string; value: number; secondary: number | null };
type Series = { key: string; label: string; kind: string; points: Point[] };
type Stage = { key: string; label: string; count: number; value: number };
type Focus = { key: string; title: string; detail: string | null; severity: string; link: string | null };
type Win = { id: number; name: string; amount: number; won_at: string | null };
type Performance = {
  as_of: string;
  month_label: string;
  metrics: Metric[];
  revenue_trend: Series;
  activity_mix: Stage[];
  pipeline: Stage[];
  streak_days: number;
  momentum: number;
  momentum_label: string;
  focus: Focus[];
  recent_wins: Win[];
};

const TONE: Record<string, string> = {
  indigo: "bg-indigo-500",
  sky: "bg-sky-500",
  emerald: "bg-emerald-500",
  amber: "bg-amber-500",
  rose: "bg-rose-500",
  violet: "bg-violet-500",
};

const SEVERITY: Record<string, string> = {
  warning: "border-amber-200 bg-amber-50 text-amber-900",
  info: "border-sky-200 bg-sky-50 text-sky-900",
  success: "border-emerald-200 bg-emerald-50 text-emerald-900",
  error: "border-rose-200 bg-rose-50 text-rose-900",
};

function displayValue(value: number | string, format: string): string {
  if (typeof value === "string") return value;
  if (format === "currency") return formatCurrency(value);
  if (format === "percent") return `${value}%`;
  return new Intl.NumberFormat("en-IN", { maximumFractionDigits: 1 }).format(value);
}

export default function MyPerformancePage() {
  const [performance, setPerformance] = useState<Performance | null>(null);
  const [message, setMessage] = useState("Loading your performance…");
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    if (!authToken()) {
      setMessage("Sign in to see your performance.");
      return;
    }
    setRefreshing(true);
    try {
      setPerformance(await apiFetch<Performance>("/dashboard/my-performance"));
      setMessage("");
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 403) {
        setMessage("Personal performance is available to Sales Agents and Managers.");
      } else {
        setMessage(reason instanceof Error ? reason.message : "Could not load your performance.");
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

  if (!performance) {
    return (
      <div className="p-5 md:p-8">
        <div className="mb-6 h-24 animate-pulse rounded-2xl bg-surface" />
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 8 }).map((_, index) => <div key={index} className="h-28 animate-pulse rounded-2xl bg-surface" />)}
        </div>
        <div className="mt-6 h-80 animate-pulse rounded-2xl bg-surface" />
      </div>
    );
  }

  const trendMax = Math.max(...performance.revenue_trend.points.map((point) => point.value), 1);
  const mixMax = Math.max(...performance.activity_mix.map((item) => item.count), 1);

  return (
    <div className="p-5 md:p-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-indigo-600">My performance · {performance.month_label}</p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight">Your month in motion</h1>
          <p className="mt-2 max-w-2xl text-sm text-slate-500">
            Every number below is your own work. The team view stays in the cockpit, so nothing here compares you silently.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link href="/today" className="soft-button">Today</Link>
          <Link href="/activities" className="soft-button">Activities</Link>
          <button onClick={() => void load()} className="primary-button" disabled={refreshing}>
            {refreshing ? "Refreshing…" : "Refresh"}
          </button>
        </div>
      </header>

      <div className="grid gap-6 xl:grid-cols-[1fr_1.2fr]">
        <section className="rounded-2xl border border-indigo-100 bg-gradient-to-br from-indigo-600 to-indigo-800 p-6 text-white shadow-sm">
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.2em] text-indigo-200">Momentum</p>
              <p className="mt-2 text-5xl font-black tracking-tight">{performance.momentum}</p>
              <p className="mt-1 text-sm text-indigo-100">{performance.momentum_label}</p>
            </div>
            <div className="rounded-2xl bg-surface/10 px-4 py-3 text-center">
              <p className="flex items-center justify-center gap-1.5 text-2xl font-bold"><Icon name="flame" className="h-5 w-5" /> {performance.streak_days}</p>
              <p className="text-[10px] uppercase tracking-wide text-indigo-200">day streak</p>
            </div>
          </div>
          <div className="mt-6 h-2.5 overflow-hidden rounded-full bg-surface/20">
            <div className="h-full rounded-full bg-emerald-300" style={{ width: `${performance.momentum}%` }} />
          </div>
          <p className="mt-3 text-xs leading-5 text-indigo-100">
            Momentum blends recent interactions, your activity streak, this month&apos;s wins, and overdue follow-ups. It is a nudge, not a score.
          </p>
        </section>

        <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="font-semibold">What to do next</h2>
              <p className="mt-1 text-sm text-slate-500">Small actions that keep the month moving.</p>
            </div>
            <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-600">{performance.focus.length}</span>
          </div>
          <div className="mt-4 space-y-3">
            {performance.focus.map((item) => {
              const content = (
                <>
                  <p className="text-sm font-semibold">{item.title}</p>
                  {item.detail && <p className="mt-1 text-xs opacity-80">{item.detail}</p>}
                </>
              );
              return item.link ? (
                <Link key={item.key} href={item.link} className={`block rounded-xl border px-4 py-3 transition hover:shadow-sm ${SEVERITY[item.severity] ?? SEVERITY.info}`}>
                  {content}
                </Link>
              ) : (
                <div key={item.key} className={`rounded-xl border px-4 py-3 ${SEVERITY[item.severity] ?? SEVERITY.info}`}>{content}</div>
              );
            })}
          </div>
        </section>
      </div>

      <section className="mt-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Your key numbers">
        {performance.metrics.map((metric) => (
          <article key={metric.key} className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
            <div className={`mb-4 h-1.5 w-10 rounded-full ${TONE[metric.tone] ?? TONE.indigo}`} />
            <p className="text-sm text-slate-500">{metric.label}</p>
            <p className="mt-1 text-2xl font-bold tracking-tight">{displayValue(metric.value, metric.format)}</p>
            {metric.hint && <p className="mt-1 text-xs text-slate-400">{metric.hint}</p>}
          </article>
        ))}
      </section>

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="font-semibold">Won revenue</h2>
              <p className="mt-1 text-sm text-slate-500">Your last six months.</p>
            </div>
            <span className="rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-700">
              {formatCurrency(performance.recent_wins.reduce((sum, win) => sum + win.amount, 0))} recent
            </span>
          </div>
          <div className="mt-6 flex h-48 items-end gap-3">
            {performance.revenue_trend.points.map((point) => (
              <div key={point.label} className="flex min-w-0 flex-1 flex-col items-center justify-end gap-2" title={`${point.label}: ${formatCurrency(point.value)}`}>
                <span className="text-[10px] font-medium text-slate-500">{point.value >= 1000 ? `${Math.round(point.value / 1000)}k` : Math.round(point.value)}</span>
                <div className="flex w-full max-w-14 items-end justify-center">
                  <div className="w-full rounded-t-lg bg-emerald-400/80" style={{ height: `${Math.max(4, (point.value / trendMax) * 150)}px` }} />
                </div>
                <span className="w-full truncate text-center text-[10px] text-slate-400">{point.label}</span>
              </div>
            ))}
          </div>
        </section>

        <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
          <h2 className="font-semibold">Activity mix</h2>
          <p className="mt-1 text-sm text-slate-500">What you have logged this month.</p>
          <div className="mt-5 space-y-4">
            {performance.activity_mix.map((item) => (
              <div key={item.key}>
                <div className="flex items-center justify-between text-sm">
                  <span className="font-medium text-slate-700">{item.label}</span>
                  <span className="text-slate-500">{item.count}</span>
                </div>
                <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-slate-100">
                  <div className="h-full rounded-full bg-indigo-500" style={{ width: `${Math.max(2, (item.count / mixMax) * 100)}%` }} />
                </div>
              </div>
            ))}
          </div>
        </section>
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-[1.3fr_1fr]">
        <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
          <h2 className="font-semibold">Your pipeline</h2>
          <p className="mt-1 text-sm text-slate-500">Deals you own, by stage.</p>
          <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {performance.pipeline.map((stage) => (
              <div key={stage.key} className={`rounded-xl border p-4 ${stage.key === "won" ? "border-emerald-100 bg-emerald-50/60" : stage.key === "lost" ? "border-slate-100 bg-slate-50" : "border-slate-200 bg-surface"}`}>
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{stage.label}</p>
                <p className="mt-1 text-2xl font-bold">{stage.count}</p>
                <p className="mt-0.5 text-xs text-slate-500">{formatCurrency(stage.value)}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
          <h2 className="font-semibold">Recent wins</h2>
          <p className="mt-1 text-sm text-slate-500">Closed in the last 30 days.</p>
          <div className="mt-4 space-y-2">
            {performance.recent_wins.map((win) => (
              <Link key={win.id} href={`/pipeline?deal=${win.id}`} className="flex items-center justify-between gap-3 rounded-xl border border-emerald-100 bg-emerald-50/60 px-4 py-3">
                <span>
                  <span className="block text-sm font-medium text-emerald-950">{win.name}</span>
                  <span className="block text-xs text-emerald-700">{formatDate(win.won_at, true)}</span>
                </span>
                <span className="shrink-0 text-sm font-semibold text-emerald-800">{formatCurrency(win.amount)}</span>
              </Link>
            ))}
            {performance.recent_wins.length === 0 && (
              <p className="rounded-xl bg-slate-50 px-4 py-6 text-center text-sm text-slate-500">No wins yet this month. Keep the follow-ups moving.</p>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
