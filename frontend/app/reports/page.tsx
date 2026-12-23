"use client";

import { useCallback, useEffect, useState } from "react";

import { apiBase, apiFetch, authToken, formatCurrency, formatDate } from "@/lib/api";
import { useFeedback } from "@/components/ui/feedback";

type ReportListItem = {
  id: number;
  period: string;
  period_start: string;
  period_end: string;
  title: string;
  created_by_id: number;
  created_by_name: string | null;
  created_at: string;
};
type AgentRow = { user_id: number; name: string; leads_created: number; activities_completed: number; won_deals: number; lost_deals: number; won_revenue: number; win_rate: number };
type SourceRow = { source: string; leads: number; won_deals: number; won_revenue: number };
type LostReasonRow = { reason: string; deals: number; value: number };
type RiskRow = { kind: string; title: string; detail: string | null; owner: string | null; link: string | null };
type SolutionRow = { solution: string; deals: number; pipeline_value: number; won_revenue: number; avg_margin: number };
type RenewalRow = { kind: string; name: string; date: string; days_until: number; owner: string; solution_label: string; amount: number; link: string };
type FunnelStage = { key: string; label: string; count: number };
type Profile = { id: number; role: string; role_label?: string | null };
type FilterOption = { id: number; name: string; detail: string | null };
type Filters = { teams: FilterOption[]; managers: FilterOption[]; agents: FilterOption[]; people: FilterOption[] };
type Payload = {
  period: string;
  period_start: string;
  period_end: string;
  generated_at: string;
  scope?: { report_scope?: string; label?: string; filters?: Record<string, unknown> };
  metrics: Record<string, number | string>;
  funnel: FunnelStage[];
  agents: AgentRow[];
  sources: SourceRow[];
  solutions?: SolutionRow[];
  renewals?: RenewalRow[];
  lost_reasons: LostReasonRow[];
  risks: RiskRow[];
  recommendations: string[];
};
type Report = ReportListItem & { payload: Payload };

const PERIODS = ["weekly", "monthly", "quarterly"] as const;
const METRICS: { key: string; label: string; format: string }[] = [
  { key: "leads_created", label: "Leads created", format: "number" },
  { key: "leads_contacted", label: "Leads contacted", format: "number" },
  { key: "meetings_completed", label: "Meetings completed", format: "number" },
  { key: "follow_ups_completed", label: "Follow-ups completed", format: "number" },
  { key: "follow_ups_missed", label: "Follow-ups missed", format: "number" },
  { key: "new_opportunities", label: "New opportunities", format: "number" },
  { key: "pipeline_created", label: "Pipeline created", format: "currency" },
  { key: "won_deals", label: "Deals won", format: "number" },
  { key: "lost_deals", label: "Deals lost", format: "number" },
  { key: "won_revenue", label: "Won revenue", format: "currency" },
  { key: "win_rate", label: "Win rate", format: "percent" },
  { key: "avg_deal_size", label: "Average deal size", format: "currency" },
  { key: "avg_cycle_days", label: "Average cycle (days)", format: "number" },
  { key: "revenue_target", label: "Revenue target", format: "currency" },
  { key: "attainment", label: "Target attainment", format: "percent" },
  { key: "solution_open_deals", label: "Open solution deals", format: "number" },
  { key: "solution_pipeline_value", label: "Solution pipeline", format: "currency" },
  { key: "renewal_pipeline_value", label: "Renewal pipeline", format: "currency" },
  { key: "renewals_due_90d", label: "Renewals due (90d)", format: "number" },
  { key: "tenders_due_30d", label: "Tenders due (30d)", format: "number" },
  { key: "avg_gross_margin", label: "Average gross margin", format: "percent" },
  { key: "low_margin_deals", label: "Low-margin deals", format: "number" },
];

function metricValue(payload: Payload, key: string, format: string): string {
  const value = payload.metrics[key];
  if (value === undefined || value === null) return "—";
  if (format === "currency") return formatCurrency(value);
  if (format === "percent") return `${value}%`;
  return new Intl.NumberFormat("en-IN").format(Number(value));
}

export default function ReportsPage() {
  const { confirm, toast } = useFeedback();
  const [period, setPeriod] = useState<(typeof PERIODS)[number]>("weekly");
  const [reports, setReports] = useState<ReportListItem[]>([]);
  const [report, setReport] = useState<Report | null>(null);
  const [message, setMessage] = useState("Loading reports…");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [isDirector, setIsDirector] = useState(false);
  const [filters, setFilters] = useState<Filters | null>(null);
  const [teamId, setTeamId] = useState("");
  const [managerId, setManagerId] = useState("");
  const [agentId, setAgentId] = useState("");

  const loadList = useCallback(async () => {
    try {
      const items = await apiFetch<ReportListItem[]>("/reports?limit=30");
      setReports(items);
      setMessage("");
      if (!report && items.length > 0) {
        setReport(await apiFetch<Report>(`/reports/${items[0].id}`));
      }
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not load reports.");
    }
  }, [report]);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadList(), 0);
    return () => window.clearTimeout(timer);
  }, [loadList]);

  useEffect(() => {
    let active = true;
    async function loadFilters() {
      try {
        const profile = await apiFetch<Profile>("/auth/me");
        if (!active || profile.role !== "sales_director") return;
        setIsDirector(true);
        setFilters(await apiFetch<Filters>("/oversight/filters"));
      } catch {
        // Non-director roles and unavailable filters leave the standard report UI intact.
      }
    }
    void loadFilters();
    return () => { active = false; };
  }, []);

  function filterQuery(): string {
    if (!isDirector) return "";
    const params = new URLSearchParams();
    if (teamId) params.set("team_id", teamId);
    if (managerId) params.set("manager_id", managerId);
    if (agentId) params.set("agent_id", agentId);
    const query = params.toString();
    return query ? `&${query}` : "";
  }

  const selectedTeamName = filters?.teams.find((team) => String(team.id) === teamId)?.name;
  const managerOptions = (filters?.managers ?? []).filter((item) => !selectedTeamName || item.detail === selectedTeamName);
  const agentOptions = (filters?.agents ?? []).filter((item) => !selectedTeamName || item.detail === selectedTeamName);

  async function generate() {
    setError("");
    setBusy(true);
    try {
      const created = await apiFetch<Report>(`/reports/generate?period=${period}${filterQuery()}`, { method: "POST" });
      setReport(created);
      const items = await apiFetch<ReportListItem[]>("/reports?limit=30");
      setReports(items);
      setMessage("");
      toast({ title: "Report generated", description: created.title, tone: "success" });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not generate the report.");
    } finally {
      setBusy(false);
    }
  }

  async function open(item: ReportListItem) {
    setError("");
    try {
      setReport(await apiFetch<Report>(`/reports/${item.id}`));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not open the report.");
    }
  }

  async function remove(item: ReportListItem) {
    const approved = await confirm({
      title: `Delete “${item.title}”?`,
      description: "The archived report will be removed permanently. You can generate a new report at any time.",
      confirmLabel: "Delete report",
      tone: "danger",
    });
    if (!approved) return;
    try {
      await apiFetch(`/reports/${item.id}`, { method: "DELETE" });
      if (report?.id === item.id) setReport(null);
      await loadList();
      toast({ title: "Report deleted", description: item.title, tone: "info" });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not delete the report.");
    }
  }

  async function download() {
    if (!report) return;
    try {
      const token = authToken();
      const response = await fetch(`${apiBase}/reports/${report.id}/csv`, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
      if (!response.ok) throw new Error("Download failed");
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `${report.period}-report.csv`;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not download the report.");
    }
  }

  if (message) {
    return <div className="p-5 md:p-8"><div className="rounded-2xl border border-slate-200 bg-surface p-10 text-center text-slate-500">{message}</div></div>;
  }

  return (
    <div className="p-5 md:p-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-indigo-600">Business intelligence</p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight">Reports & insights</h1>
          <p className="mt-2 text-sm text-slate-500">Weekly, monthly, and quarterly performance with archived history and CSV export.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select value={period} onChange={(event) => setPeriod(event.target.value as (typeof PERIODS)[number])} className="input max-w-36 bg-surface" aria-label="Report period">
            {PERIODS.map((item) => <option key={item} value={item}>{item}</option>)}
          </select>
          {isDirector && (
            <>
              <select
                value={teamId}
                onChange={(event) => { setTeamId(event.target.value); setManagerId(""); setAgentId(""); }}
                className="input max-w-44 bg-surface"
                aria-label="Filter report by team"
              >
                <option value="">All teams</option>
                {(filters?.teams ?? []).map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}
              </select>
              <select value={managerId} onChange={(event) => setManagerId(event.target.value)} className="input max-w-44 bg-surface" aria-label="Filter report by manager">
                <option value="">All managers</option>
                {managerOptions.map((manager) => <option key={manager.id} value={manager.id}>{manager.name}</option>)}
              </select>
              <select value={agentId} onChange={(event) => setAgentId(event.target.value)} className="input max-w-44 bg-surface" aria-label="Filter report by individual">
                <option value="">All individuals</option>
                {agentOptions.map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
              </select>
            </>
          )}
          <button onClick={() => void generate()} className="primary-button" disabled={busy}>{busy ? "Generating…" : "Generate report"}</button>
          <button onClick={() => void download()} className="soft-button" disabled={!report}>Download CSV</button>
        </div>
      </header>

      {isDirector && (
        <p className="mb-5 rounded-xl border border-indigo-100 bg-indigo-50 px-4 py-2.5 text-xs text-indigo-800">
          Director scope: generate company-wide reports or narrow by team, manager, or individual. Exports are audited and private notes stay excluded.
        </p>
      )}

      {error && <p className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}

      <div className="grid gap-6 xl:grid-cols-[300px_1fr]">
        <aside className="rounded-2xl border border-slate-200 bg-surface p-4 shadow-sm">
          <h2 className="px-1 font-semibold">Report archive</h2>
          <div className="mt-3 space-y-1">
            {reports.map((item) => (
              <div key={item.id} className={`rounded-xl px-3 py-2 ${report?.id === item.id ? "bg-indigo-50" : "hover:bg-slate-50"}`}>
                <button onClick={() => void open(item)} className="block w-full text-left">
                  <span className="block text-sm font-medium capitalize">{item.period} · {formatDate(item.period_end)}</span>
                  <span className="block text-xs text-slate-500">By {item.created_by_name ?? "Unknown"}</span>
                </button>
                <button onClick={() => void remove(item)} className="mt-1 text-[11px] font-medium text-rose-600">Delete</button>
              </div>
            ))}
            {reports.length === 0 && <p className="px-1 py-6 text-sm text-slate-500">No archived reports yet. Generate your first report.</p>}
          </div>
        </aside>

        <section className="min-w-0 space-y-6">
          {!report ? (
            <div className="rounded-2xl border border-slate-200 bg-surface p-10 text-center text-slate-500">Generate a report to see metrics, leaderboards, and recommendations.</div>
          ) : (
            <>
              <div className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wide text-indigo-600">{report.period} report</p>
                    <h2 className="mt-1 text-xl font-bold">{report.title}</h2>
                    <p className="mt-1 text-sm text-slate-500">Generated {formatDate(report.created_at, true)} by {report.created_by_name ?? "Unknown"}</p>
                    {report.payload.scope?.label && (
                      <p className="mt-1 text-xs font-medium text-indigo-600">Scope: {report.payload.scope.label}</p>
                    )}
                  </div>
                  <span className="rounded-full bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700">{report.payload.metrics.attainment}% of target</span>
                </div>
              </div>

              <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
                {METRICS.map((metric) => (
                  <article key={metric.key} className="rounded-2xl border border-slate-200 bg-surface p-4 shadow-sm">
                    <p className="text-xs text-slate-500">{metric.label}</p>
                    <p className="mt-1 text-xl font-bold">{metricValue(report.payload, metric.key, metric.format)}</p>
                  </article>
                ))}
              </section>

              <div className="grid gap-6 lg:grid-cols-2">
                <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
                  <h3 className="font-semibold">Conversion funnel</h3>
                  <div className="mt-4 space-y-3">
                    {report.payload.funnel.map((stage) => {
                      const max = Math.max(...report.payload.funnel.map((item) => item.count), 1);
                      return (
                        <div key={stage.key}>
                          <div className="mb-1 flex justify-between text-sm"><span>{stage.label}</span><span className="text-slate-500">{stage.count}</span></div>
                          <div className="h-2 overflow-hidden rounded-full bg-slate-100"><div className="h-full rounded-full bg-indigo-500" style={{ width: `${Math.max(3, stage.count / max * 100)}%` }} /></div>
                        </div>
                      );
                    })}
                  </div>
                </section>
                <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
                  <h3 className="font-semibold">Lost-deal reasons</h3>
                  <div className="mt-4 space-y-2">
                    {report.payload.lost_reasons.map((reason) => (
                      <div key={reason.reason} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2 text-sm">
                        <span>{reason.reason}</span>
                        <span className="text-slate-500">{reason.deals} deals · {formatCurrency(reason.value)}</span>
                      </div>
                    ))}
                    {report.payload.lost_reasons.length === 0 && <p className="text-sm text-slate-500">No lost deals in this period.</p>}
                  </div>
                </section>
              </div>

              <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
                <div className="border-b border-slate-100 p-5"><h3 className="font-semibold">Agent leaderboard</h3></div>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[760px] text-left text-sm">
                    <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400">
                      <tr><th className="px-5 py-3">Agent</th><th className="px-5 py-3">Leads</th><th className="px-5 py-3">Activities</th><th className="px-5 py-3">Won</th><th className="px-5 py-3">Lost</th><th className="px-5 py-3">Revenue</th><th className="px-5 py-3">Win rate</th></tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {report.payload.agents.map((agent) => (
                        <tr key={agent.user_id}>
                          <td className="px-5 py-3 font-medium">{agent.name}</td>
                          <td className="px-5 py-3 text-slate-600">{agent.leads_created}</td>
                          <td className="px-5 py-3 text-slate-600">{agent.activities_completed}</td>
                          <td className="px-5 py-3 text-slate-600">{agent.won_deals}</td>
                          <td className="px-5 py-3 text-slate-600">{agent.lost_deals}</td>
                          <td className="px-5 py-3 text-slate-600">{formatCurrency(agent.won_revenue)}</td>
                          <td className="px-5 py-3 text-slate-600">{agent.win_rate}%</td>
                        </tr>
                      ))}
                      {report.payload.agents.length === 0 && <tr><td colSpan={7} className="px-5 py-8 text-center text-slate-500">No agent activity in scope.</td></tr>}
                    </tbody>
                  </table>
                </div>
              </section>

              <div className="grid gap-6 lg:grid-cols-2">
                <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
                  <div className="border-b border-slate-100 p-5"><h3 className="font-semibold">Source performance</h3></div>
                  <table className="w-full text-left text-sm">
                    <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400"><tr><th className="px-5 py-3">Source</th><th className="px-5 py-3">Leads</th><th className="px-5 py-3">Won</th><th className="px-5 py-3">Revenue</th></tr></thead>
                    <tbody className="divide-y divide-slate-100">
                      {report.payload.sources.map((source) => (
                        <tr key={source.source}><td className="px-5 py-3 font-medium">{source.source}</td><td className="px-5 py-3 text-slate-600">{source.leads}</td><td className="px-5 py-3 text-slate-600">{source.won_deals}</td><td className="px-5 py-3 text-slate-600">{formatCurrency(source.won_revenue)}</td></tr>
                      ))}
                      {report.payload.sources.length === 0 && <tr><td colSpan={4} className="px-5 py-8 text-center text-slate-500">No source data in this period.</td></tr>}
                    </tbody>
                  </table>
                </section>
                <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
                  <h3 className="font-semibold">Risks</h3>
                  <div className="mt-3 space-y-2">
                    {report.payload.risks.map((risk, index) => (
                      <div key={`${risk.kind}-${index}`} className="rounded-xl border border-amber-100 bg-amber-50 px-3 py-2 text-sm text-amber-900">
                        <p className="font-medium">{risk.title}</p>
                        <p className="text-xs">{risk.detail ?? ""}{risk.owner ? ` · ${risk.owner}` : ""}</p>
                      </div>
                    ))}
                    {report.payload.risks.length === 0 && <p className="text-sm text-slate-500">No immediate risks detected.</p>}
                  </div>
                </section>
              </div>

              <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
                <div className="border-b border-slate-100 p-5"><h3 className="font-semibold">IT solution performance</h3><p className="mt-1 text-sm text-slate-500">Pipeline, won revenue, and margin by solution category.</p></div>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[720px] text-left text-sm">
                    <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400">
                      <tr><th className="px-5 py-3">Solution</th><th className="px-5 py-3">Deals</th><th className="px-5 py-3">Open pipeline</th><th className="px-5 py-3">Won revenue</th><th className="px-5 py-3">Avg margin</th></tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {(report.payload.solutions ?? []).map((row) => (
                        <tr key={row.solution}>
                          <td className="px-5 py-3 font-medium">{row.solution}</td>
                          <td className="px-5 py-3 text-slate-600">{row.deals}</td>
                          <td className="px-5 py-3 text-slate-600">{formatCurrency(row.pipeline_value)}</td>
                          <td className="px-5 py-3 text-slate-600">{formatCurrency(row.won_revenue)}</td>
                          <td className={`px-5 py-3 font-medium ${row.avg_margin > 0 && row.avg_margin < 10 ? "text-rose-600" : "text-slate-600"}`}>{row.avg_margin ? `${row.avg_margin}%` : "—"}</td>
                        </tr>
                      ))}
                      {(report.payload.solutions ?? []).length === 0 && <tr><td colSpan={5} className="px-5 py-8 text-center text-slate-500">No IT solution metadata recorded yet.</td></tr>}
                    </tbody>
                  </table>
                </div>
              </section>

              <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
                <h3 className="font-semibold">Renewals & tender deadlines</h3>
                <div className="mt-3 space-y-2">
                  {(report.payload.renewals ?? []).map((item, index) => (
                    <div key={`${item.kind}-${item.name}-${index}`} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-100 px-3 py-2 text-sm">
                      <div>
                        <p className="font-medium">{item.kind === "renewal" ? "Renewal" : "Tender"} · {item.name}</p>
                        <p className="text-xs text-slate-500">{item.solution_label} · {item.owner}</p>
                      </div>
                      <div className="text-right">
                        <p className="text-xs text-slate-500">{formatDate(item.date)} · {formatCurrency(item.amount)}</p>
                        <span className={`text-[11px] font-semibold ${item.days_until < 0 ? "text-rose-600" : item.days_until <= 30 ? "text-amber-600" : "text-sky-600"}`}>
                          {item.days_until < 0 ? `${Math.abs(item.days_until)}d overdue` : `${item.days_until}d left`}
                        </span>
                      </div>
                    </div>
                  ))}
                  {(report.payload.renewals ?? []).length === 0 && <p className="text-sm text-slate-500">No upcoming renewals or tenders in the next 180 days.</p>}
                </div>
              </section>

              <section className="rounded-2xl border border-indigo-100 bg-indigo-50 p-5">
                <h3 className="font-semibold text-indigo-900">AI improvement recommendations</h3>
                <ul className="mt-3 space-y-2 text-sm text-indigo-900">
                  {report.payload.recommendations.map((recommendation) => (
                    <li key={recommendation} className="flex gap-2"><span aria-hidden>•</span><span>{recommendation}</span></li>
                  ))}
                </ul>
              </section>
            </>
          )}
        </section>
      </div>
    </div>
  );
}
