"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { apiFetch, authToken, formatCurrency, formatDate } from "@/lib/api";

type DashboardCard = { key: string; label: string; value: number | string; format: string; hint: string | null; tone: string };
type ChartPoint = { label: string; value: number; secondary: number | null };
type ChartSeries = { key: string; label: string; kind: string; points: ChartPoint[] };
type FunnelStage = { key: string; label: string; count: number; value: number };
type DashboardTable = { key: string; label: string; columns: string[]; rows: Record<string, unknown>[] };
type AlertItem = { key: string; title: string; detail: string | null; severity: string; link: string | null; occurred_at: string | null };
type Workspace = {
  role: string;
  role_label: string;
  headline: string;
  cards: DashboardCard[];
  charts: ChartSeries[];
  funnel: FunnelStage[];
  tables: DashboardTable[];
  alerts: AlertItem[];
};

const TONE: Record<string, string> = {
  indigo: "bg-indigo-500",
  sky: "bg-sky-500",
  emerald: "bg-emerald-500",
  amber: "bg-amber-500",
  rose: "bg-rose-500",
  violet: "bg-violet-500",
  slate: "bg-slate-400",
};

const SEVERITY: Record<string, string> = {
  info: "border-sky-200 bg-sky-50 text-sky-900",
  warning: "border-amber-200 bg-amber-50 text-amber-900",
  success: "border-emerald-200 bg-emerald-50 text-emerald-900",
  error: "border-rose-200 bg-rose-50 text-rose-900",
};

function displayValue(value: number | string, format: string): string {
  if (typeof value === "string") return value;
  if (format === "currency") return formatCurrency(value);
  if (format === "percent") return `${value}%`;
  return new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 }).format(value);
}

function displayCell(column: string, value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") {
    if (/revenue|amount|value|pipeline/i.test(column)) return formatCurrency(value);
    return new Intl.NumberFormat("en-IN").format(value);
  }
  if (typeof value === "string" && /(_at|date)$/.test(column)) return formatDate(value, true);
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function columnLabel(column: string): string {
  return column.replaceAll("_", " ").replace(/\b\w/g, (character) => character.toUpperCase());
}

export default function DashboardPage() {
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [message, setMessage] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    if (!authToken()) {
      setMessage("Sign in to view your role-based workspace.");
      return;
    }
    setRefreshing(true);
    try {
      setWorkspace(await apiFetch<Workspace>("/dashboard/workspace"));
      setMessage("");
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not load the workspace dashboard.");
    } finally {
      setRefreshing(false);
    }
  }, []);

  useEffect(() => { const timer = window.setTimeout(() => void load(), 0); return () => window.clearTimeout(timer); }, [load]);

  if (message) {
    return (
      <div className="p-5 md:p-8">
        <div className="rounded-2xl border border-slate-200 bg-surface p-10 text-center text-slate-500">{message}</div>
      </div>
    );
  }

  if (!workspace) {
    return (
      <div className="p-5 md:p-8">
        <div className="mb-6 h-16 animate-pulse rounded-2xl bg-surface" />
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
          {Array.from({ length: 5 }).map((_, index) => <div key={index} className="h-32 animate-pulse rounded-2xl bg-surface" />)}
        </div>
        <div className="mt-6 grid gap-6 lg:grid-cols-2">
          <div className="h-72 animate-pulse rounded-2xl bg-surface" />
          <div className="h-72 animate-pulse rounded-2xl bg-surface" />
        </div>
      </div>
    );
  }

  return (
    <div className="p-5 md:p-8">
      <header className="mb-7 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-indigo-600">{workspace.role_label} workspace</p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight">{workspace.headline}</h1>
          <p className="mt-2 text-sm text-slate-500">
            {workspace.role === "sales_director"
              ? "Company-wide data across every business team. Private notes and encrypted chat stay out of scope."
              : "Everything below is scoped to your role, team, and ownership."}
          </p>
        </div>
        <div className="flex gap-2">
          {workspace.role === "sales_director" && (
            <Link href="/oversight" className="soft-button">Company oversight</Link>
          )}
          <button onClick={() => void load()} className="soft-button" disabled={refreshing}>{refreshing ? "Refreshing…" : "Refresh"}</button>
          <Link href="/activities" className="primary-button">Open activities</Link>
        </div>
      </header>

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5" aria-label="Key metrics">
        {workspace.cards.map((card) => (
          <article key={card.key} className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
            <div className={`mb-4 h-1.5 w-10 rounded-full ${TONE[card.tone] ?? TONE.indigo}`} />
            <p className="text-sm text-slate-500">{card.label}</p>
            <p className="mt-1 text-2xl font-bold tracking-tight">{displayValue(card.value, card.format)}</p>
            {card.hint && <p className="mt-1 text-xs text-slate-400">{card.hint}</p>}
          </article>
        ))}
      </section>

      {workspace.alerts.length > 0 && (
        <section className="mt-6" aria-label="Alerts and priorities">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="font-semibold">Needs attention</h2>
            <span className="text-xs text-slate-500">{workspace.alerts.length} item{workspace.alerts.length === 1 ? "" : "s"}</span>
          </div>
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {workspace.alerts.map((alert) => {
              const content = (
                <>
                  <p className="text-sm font-semibold">{alert.title}</p>
                  {alert.detail && <p className="mt-1 text-xs opacity-80">{alert.detail}</p>}
                  {alert.occurred_at && <p className="mt-2 text-[11px] opacity-70">{formatDate(alert.occurred_at, true)}</p>}
                </>
              );
              return alert.link ? (
                <Link key={alert.key} href={alert.link} className={`rounded-xl border px-4 py-3 transition hover:shadow-sm ${SEVERITY[alert.severity] ?? SEVERITY.info}`}>{content}</Link>
              ) : (
                <div key={alert.key} className={`rounded-xl border px-4 py-3 ${SEVERITY[alert.severity] ?? SEVERITY.info}`}>{content}</div>
              );
            })}
          </div>
        </section>
      )}

      {(workspace.charts.length > 0 || workspace.funnel.length > 0) && (
        <section className="mt-6 grid gap-6 lg:grid-cols-2">
          {workspace.charts.map((chart) => <ChartCard key={chart.key} chart={chart} />)}
          {workspace.funnel.length > 0 && <FunnelCard stages={workspace.funnel} />}
        </section>
      )}

      {workspace.tables.length > 0 && (
        <section className="mt-6 space-y-6">
          {workspace.tables.map((table) => <DataTable key={table.key} table={table} />)}
        </section>
      )}
    </div>
  );
}

function ChartCard({ chart }: { chart: ChartSeries }) {
  const values = chart.points.map((point) => point.value);
  const max = Math.max(...values, 1);
  return (
    <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h2 className="font-semibold">{chart.label}</h2>
          <p className="mt-1 text-xs text-slate-500">{chart.kind === "line" ? "Trend over time" : "Comparison"}</p>
        </div>
        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] uppercase tracking-wide text-slate-500">{chart.kind}</span>
      </div>
      {chart.kind === "line" ? <LineChart points={chart.points} max={max} /> : <BarChart points={chart.points} max={max} />}
    </section>
  );
}

function BarChart({ points, max }: { points: ChartPoint[]; max: number }) {
  return (
    <div className="flex h-52 items-end gap-2 overflow-x-auto pb-1">
      {points.map((point) => (
        <div key={point.label} className="flex min-w-12 flex-1 flex-col items-center justify-end gap-2" title={`${point.label}: ${point.value}`}>
          <span className="text-[10px] font-medium text-slate-500">{point.value >= 1000 ? `${Math.round(point.value / 1000)}k` : Math.round(point.value)}</span>
          <div className="flex w-full max-w-14 items-end justify-center">
            <div className="w-full rounded-t-lg bg-indigo-500/85" style={{ height: `${Math.max(4, (point.value / max) * 150)}px` }} />
          </div>
          <span className="w-full truncate text-center text-[10px] text-slate-500">{point.label}</span>
        </div>
      ))}
    </div>
  );
}

function LineChart({ points, max }: { points: ChartPoint[]; max: number }) {
  const width = 340;
  const height = 150;
  const step = points.length > 1 ? width / (points.length - 1) : width;
  const coordinates = points.map((point, index) => `${index * step},${height - (point.value / max) * (height - 12)}`).join(" ");
  return (
    <div>
      <svg viewBox={`0 0 ${width} ${height}`} className="h-40 w-full" role="img" aria-label="Line chart">
        <polyline fill="none" stroke="#6366f1" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" points={coordinates} />
        {points.map((point, index) => (
          <circle key={point.label} cx={index * step} cy={height - (point.value / max) * (height - 12)} r="3.5" fill="#4f46e5">
            <title>{`${point.label}: ${point.value}`}</title>
          </circle>
        ))}
      </svg>
      <div className="mt-2 flex justify-between text-[10px] text-slate-500">
        {points.map((point) => <span key={point.label} className="truncate">{point.label}</span>)}
      </div>
    </div>
  );
}

function FunnelCard({ stages }: { stages: FunnelStage[] }) {
  const max = Math.max(...stages.map((stage) => stage.count), 1);
  return (
    <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
      <div className="mb-4">
        <h2 className="font-semibold">Lead conversion funnel</h2>
        <p className="mt-1 text-xs text-slate-500">Where leads currently sit in your pipeline.</p>
      </div>
      <div className="space-y-4">
        {stages.map((stage) => (
          <div key={stage.key}>
            <div className="mb-1 flex justify-between text-sm">
              <span className="font-medium">{stage.label}</span>
              <span className="text-slate-500">{stage.count}</span>
            </div>
            <div className="h-2.5 overflow-hidden rounded-full bg-slate-100">
              <div className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-violet-400" style={{ width: `${Math.max(3, (stage.count / max) * 100)}%` }} />
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

function DataTable({ table }: { table: DashboardTable }) {
  return (
    <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
      <div className="border-b border-slate-100 p-5">
        <h2 className="font-semibold">{table.label}</h2>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[720px] text-left text-sm">
          <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400">
            <tr>{table.columns.map((column) => <th key={column} className="px-5 py-3">{columnLabel(column)}</th>)}</tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {table.rows.map((row, index) => (
              <tr key={String(row.user_id ?? row.id ?? index)} className="hover:bg-slate-50/60">
                {table.columns.map((column) => {
                  const value = row[column];
                  if (column === "link" && typeof value === "string") {
                    return <td key={column} className="px-5 py-3"><Link href={value} className="font-medium text-indigo-600">Open</Link></td>;
                  }
                  if (column === "name" && typeof value === "string") {
                    return <td key={column} className="px-5 py-3 font-medium text-slate-900">{value}</td>;
                  }
                  return <td key={column} className="px-5 py-3 text-slate-600">{displayCell(column, value)}</td>;
                })}
              </tr>
            ))}
            {table.rows.length === 0 && (
              <tr><td colSpan={table.columns.length} className="px-5 py-10 text-center text-slate-500">No records in this view.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
