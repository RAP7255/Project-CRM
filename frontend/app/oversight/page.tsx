"use client";

import { useCallback, useEffect, useState } from "react";

import { apiFetch, formatCurrency, formatDate } from "@/lib/api";
import { useFeedback } from "@/components/ui/feedback";

type FilterOption = { id: number; name: string; detail: string | null };
type Filters = { teams: FilterOption[]; managers: FilterOption[]; agents: FilterOption[]; people: FilterOption[] };

type Scope = {
  team_id: number | null;
  manager_id: number | null;
  agent_id: number | null;
  team_name: string | null;
  manager_name: string | null;
  individual_name: string | null;
  owner_count: number;
};

type Totals = {
  people: number;
  teams: number;
  managers: number;
  agents: number;
  leads: number;
  open_deals: number;
  pipeline_value: number;
  weighted_forecast: number;
  won_deals: number;
  lost_deals: number;
  won_revenue: number;
  win_rate: number;
  activities_completed: number;
  overdue_follow_ups: number;
  stalled_deals: number;
  renewals_due_90d: number;
  tenders_due_30d: number;
};

type TeamRow = {
  team_id: number | null;
  team: string;
  manager: string | null;
  members: number;
  leads: number;
  open_deals: number;
  pipeline_value: number;
  won_deals: number;
  lost_deals: number;
  won_revenue: number;
  win_rate: number;
  activities_completed: number;
  overdue_follow_ups: number;
};

type ManagerRow = {
  user_id: number;
  name: string;
  team: string | null;
  members: number;
  leads: number;
  open_deals: number;
  pipeline_value: number;
  won_deals: number;
  lost_deals: number;
  won_revenue: number;
  win_rate: number;
  overdue_follow_ups: number;
};

type IndividualRow = {
  user_id: number;
  name: string;
  role: string;
  role_label: string;
  team: string | null;
  manager: string | null;
  is_active: boolean;
  leads: number;
  open_deals: number;
  pipeline_value: number;
  won_deals: number;
  lost_deals: number;
  won_revenue: number;
  win_rate: number;
  activities_completed: number;
  overdue_follow_ups: number;
  last_activity_at: string | null;
};

type Performance = {
  as_of: string;
  scope: Scope;
  totals: Totals;
  by_team: TeamRow[];
  by_manager: ManagerRow[];
  by_individual: IndividualRow[];
};

type AuditRow = {
  id: number;
  actor_id: number | null;
  actor_name: string | null;
  actor_employee_id: string | null;
  action: string;
  entity_type: string;
  entity_id: number | null;
  details: Record<string, unknown> | null;
  ip_address: string | null;
  success: boolean;
  created_at: string;
};

type SecuritySummary = {
  active_users: number;
  deactivated_users: number;
  pending_invites: number;
  active_sessions: number;
  failed_logins_7d: number;
  successful_logins_7d: number;
  failed_logins_24h: number;
  locked_accounts: number;
  stale_accounts: number;
  sessions_expiring_24h: number;
  recent_events: AuditRow[];
};

type SessionRow = {
  id: number;
  user_id: number;
  user_name: string;
  user_email: string;
  employee_id: string | null;
  role: string;
  user_agent: string | null;
  ip_address: string | null;
  created_at: string;
  last_used_at: string;
  expires_at: string;
  revoked_at: string | null;
};

type AuthRole = {
  role: string;
  label: string;
  active_users: number;
  read_scope: string;
  write_scope: string;
  can_manage_team: boolean;
  private_notes: string;
};

type AuthUser = {
  id: number;
  full_name: string;
  email: string;
  role: string;
  role_label: string;
  team: string | null;
  manager: string | null;
  is_active: boolean;
  visible_owners: number;
  can_write_customers: boolean;
  can_manage_team_data: boolean;
  can_read_all: boolean;
  private_notes: string;
  last_login_at: string | null;
};

type Authorization = {
  roles: AuthRole[];
  users: AuthUser[];
  capabilities: { key: string; label: string; detail: string }[];
};

type Tab = "overview" | "audit" | "security" | "authorization";
const TABS: { id: Tab; label: string }[] = [
  { id: "overview", label: "Performance overview" },
  { id: "audit", label: "Audit trail" },
  { id: "security", label: "Security & sessions" },
  { id: "authorization", label: "Authorization" },
];

function errorText(reason: unknown, fallback: string): string {
  return reason instanceof Error ? reason.message : fallback;
}

function badgeClass(enabled: boolean): string {
  return enabled
    ? "rounded-full bg-emerald-50 px-2.5 py-1 text-[11px] font-semibold text-emerald-700"
    : "rounded-full bg-slate-100 px-2.5 py-1 text-[11px] font-semibold text-slate-500";
}

export default function OversightPage() {
  const { confirm, toast } = useFeedback();
  const [tab, setTab] = useState<Tab>("overview");
  const [filters, setFilters] = useState<Filters | null>(null);
  const [teamId, setTeamId] = useState("");
  const [managerId, setManagerId] = useState("");
  const [agentId, setAgentId] = useState("");
  const [performance, setPerformance] = useState<Performance | null>(null);
  const [error, setError] = useState("");

  const [auditRows, setAuditRows] = useState<AuditRow[]>([]);
  const [auditAction, setAuditAction] = useState("");
  const [auditActor, setAuditActor] = useState("");
  const [auditEmployee, setAuditEmployee] = useState("");
  const [auditSuccess, setAuditSuccess] = useState("");
  const [auditBusy, setAuditBusy] = useState(false);

  const [security, setSecurity] = useState<SecuritySummary | null>(null);
  const [sessions, setSessions] = useState<SessionRow[]>([]);

  const [authorization, setAuthorization] = useState<Authorization | null>(null);

  const loadFilters = useCallback(async () => {
    try {
      setFilters(await apiFetch<Filters>("/oversight/filters"));
    } catch (reason) {
      setError(errorText(reason, "Could not load filter options."));
    }
  }, []);

  const loadPerformance = useCallback(async () => {
    setError("");
    try {
      const params = new URLSearchParams();
      if (teamId) params.set("team_id", teamId);
      if (managerId) params.set("manager_id", managerId);
      if (agentId) params.set("agent_id", agentId);
      const query = params.toString();
      setPerformance(await apiFetch<Performance>(`/oversight/performance${query ? `?${query}` : ""}`));
    } catch (reason) {
      setError(errorText(reason, "Could not load company performance."));
    }
  }, [teamId, managerId, agentId]);

  const loadAudit = useCallback(async () => {
    setAuditBusy(true);
    setError("");
    try {
      const params = new URLSearchParams({ limit: "100" });
      if (auditAction.trim()) params.set("action", auditAction.trim());
      if (auditActor.trim()) params.set("actor_id", auditActor.trim());
      if (auditEmployee.trim()) params.set("employee_id", auditEmployee.trim());
      if (auditSuccess) params.set("success", auditSuccess);
      setAuditRows(await apiFetch<AuditRow[]>(`/oversight/audit-logs?${params.toString()}`));
    } catch (reason) {
      setError(errorText(reason, "Could not load audit logs."));
    } finally {
      setAuditBusy(false);
    }
  }, [auditAction, auditActor, auditEmployee, auditSuccess]);

  const loadSecurity = useCallback(async () => {
    setError("");
    try {
      const [summary, active] = await Promise.all([
        apiFetch<SecuritySummary>("/oversight/security/summary"),
        apiFetch<SessionRow[]>("/oversight/sessions?active_only=true"),
      ]);
      setSecurity(summary);
      setSessions(active);
    } catch (reason) {
      setError(errorText(reason, "Could not load security summary."));
    }
  }, []);

  const loadAuthorization = useCallback(async () => {
    setError("");
    try {
      setAuthorization(await apiFetch<Authorization>("/oversight/authorization"));
    } catch (reason) {
      setError(errorText(reason, "Could not load authorization overview."));
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadFilters(), 0);
    return () => window.clearTimeout(timer);
  }, [loadFilters]);

  useEffect(() => {
    if (tab !== "overview") return;
    const timer = window.setTimeout(() => void loadPerformance(), 0);
    return () => window.clearTimeout(timer);
  }, [tab, loadPerformance]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (tab === "audit") void loadAudit();
      if (tab === "security") void loadSecurity();
      if (tab === "authorization") void loadAuthorization();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [tab, loadAudit, loadSecurity, loadAuthorization]);

  async function revokeSession(session: SessionRow) {
    const approved = await confirm({
      title: `Revoke ${session.user_name}'s session?`,
      description: "That device will have to sign in again. The action is recorded in the audit log.",
      confirmLabel: "Revoke session",
      tone: "danger",
    });
    if (!approved) return;
    try {
      await apiFetch(`/oversight/sessions/${session.id}/revoke`, { method: "POST" });
      toast({ title: "Session revoked", description: session.user_name, tone: "success" });
      await loadSecurity();
    } catch (reason) {
      setError(errorText(reason, "Could not revoke the session."));
    }
  }

  async function revokeAllForUser(userId: number, name: string) {
    const approved = await confirm({
      title: `Sign out ${name} everywhere?`,
      description: "Every active session for this account will be revoked and recorded in the audit log.",
      confirmLabel: "Revoke all sessions",
      tone: "danger",
    });
    if (!approved) return;
    try {
      const result = await apiFetch<{ revoked: number }>(`/oversight/users/${userId}/revoke-sessions`, { method: "POST" });
      toast({ title: "Sessions revoked", description: `${result.revoked} session(s) ended for ${name}.`, tone: "success" });
      await loadSecurity();
    } catch (reason) {
      setError(errorText(reason, "Could not revoke the account's sessions."));
    }
  }

  function updateTeam(value: string) {
    setTeamId(value);
    setManagerId("");
    setAgentId("");
  }

  const selectedTeamName = filters?.teams.find((team) => String(team.id) === teamId)?.name;
  const managerOptions = (filters?.managers ?? []).filter((item) => !selectedTeamName || item.detail === selectedTeamName);
  const agentOptions = (filters?.agents ?? []).filter((item) => !selectedTeamName || item.detail === selectedTeamName);

  const scopeLabel = performance
    ? [performance.scope.team_name, performance.scope.manager_name, performance.scope.individual_name].filter(Boolean).join(" · ") || "Entire company"
    : "Entire company";

  return (
    <div className="p-5 md:p-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-indigo-600">Sales Director workspace</p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight">Company oversight</h1>
          <p className="mt-2 text-sm text-slate-500">
            Company-wide performance, filtered reporting, audit review, and session security. Private notes and chat content stay author-only.
          </p>
        </div>
        <button
          onClick={() => {
            if (tab === "overview") {
              void loadFilters();
              void loadPerformance();
            } else if (tab === "audit") {
              void loadAudit();
            } else if (tab === "security") {
              void loadSecurity();
            } else {
              void loadAuthorization();
            }
          }}
          className="soft-button"
        >
          Refresh
        </button>
      </header>

      <div className="mb-6 flex flex-wrap gap-1 rounded-2xl border border-slate-200 bg-surface p-1.5 shadow-sm" role="tablist" aria-label="Oversight sections">
        {TABS.map((item) => (
          <button
            key={item.id}
            role="tab"
            aria-selected={tab === item.id}
            onClick={() => setTab(item.id)}
            className={`rounded-xl px-3.5 py-2 text-sm font-medium transition ${tab === item.id ? "bg-indigo-50 text-indigo-700" : "text-slate-500 hover:bg-slate-50"}`}
          >
            {item.label}
          </button>
        ))}
      </div>

      {error && <p role="alert" className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}

      {tab === "overview" && (
        <section className="space-y-6">
          <div className="flex flex-wrap items-end gap-3 rounded-2xl border border-slate-200 bg-surface p-4 shadow-sm">
            <label className="field-label">
              Team
              <select value={teamId} onChange={(event) => updateTeam(event.target.value)} className="input mt-1 bg-surface">
                <option value="">Entire company</option>
                {(filters?.teams ?? []).map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}
              </select>
            </label>
            <label className="field-label">
              Manager
              <select value={managerId} onChange={(event) => setManagerId(event.target.value)} className="input mt-1 bg-surface">
                <option value="">All managers</option>
                {managerOptions.map((manager) => <option key={manager.id} value={manager.id}>{manager.name}</option>)}
              </select>
            </label>
            <label className="field-label">
              Individual
              <select value={agentId} onChange={(event) => setAgentId(event.target.value)} className="input mt-1 bg-surface">
                <option value="">All individuals</option>
                {agentOptions.map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
              </select>
            </label>
            <div className="ml-auto text-right">
              <p className="text-[11px] uppercase tracking-wide text-slate-400">Active slice</p>
              <p className="text-sm font-semibold text-indigo-700">{scopeLabel}</p>
              {performance && <p className="text-xs text-slate-500">{performance.scope.owner_count} business owner(s) in scope</p>}
            </div>
          </div>

          {!performance ? (
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              {Array.from({ length: 8 }).map((_, index) => <div key={index} className="h-28 animate-pulse rounded-2xl bg-surface" />)}
            </div>
          ) : (
            <>
              <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Company totals">
                <MetricCard label="Business people" value={performance.totals.people} hint={`${performance.totals.managers} manager(s) · ${performance.totals.agents} agent(s)`} />
                <MetricCard label="Teams covered" value={performance.totals.teams} hint={`${performance.totals.activities_completed} completed activities`} />
                <MetricCard label="Leads" value={performance.totals.leads} hint={`${performance.totals.open_deals} open deal(s)`} />
                <MetricCard label="Open pipeline" value={formatCurrency(performance.totals.pipeline_value)} hint={`Weighted forecast ${formatCurrency(performance.totals.weighted_forecast)}`} />
                <MetricCard label="Won revenue" value={formatCurrency(performance.totals.won_revenue)} hint={`${performance.totals.won_deals} won · ${performance.totals.lost_deals} lost`} tone="emerald" />
                <MetricCard label="Win rate" value={`${performance.totals.win_rate}%`} hint={`${performance.totals.overdue_follow_ups} overdue follow-up(s)`} tone="violet" />
                <MetricCard label="Stalled / high-risk deals" value={performance.totals.stalled_deals} tone="amber" />
                <MetricCard label="IT pipeline deadlines" value={`${performance.totals.renewals_due_90d} / ${performance.totals.tenders_due_30d}`} hint="Renewals due (90d) / tenders due (30d)" tone="sky" />
              </section>

              <DataSection title="Performance by team" subtitle="Revenue, pipeline, and follow-up health for every team in scope.">
                <table className="w-full min-w-[1000px] text-left text-sm">
                  <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400">
                    <tr>
                      <th className="px-5 py-3">Team</th>
                      <th className="px-5 py-3">Manager</th>
                      <th className="px-5 py-3">Members</th>
                      <th className="px-5 py-3">Leads</th>
                      <th className="px-5 py-3">Open deals</th>
                      <th className="px-5 py-3">Pipeline</th>
                      <th className="px-5 py-3">Won</th>
                      <th className="px-5 py-3">Lost</th>
                      <th className="px-5 py-3">Won revenue</th>
                      <th className="px-5 py-3">Win rate</th>
                      <th className="px-5 py-3">Activities</th>
                      <th className="px-5 py-3">Overdue</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {performance.by_team.map((row) => (
                      <tr key={row.team_id ?? row.team} className="hover:bg-slate-50/60">
                        <td className="px-5 py-3 font-medium">{row.team}</td>
                        <td className="px-5 py-3 text-slate-600">{row.manager ?? "—"}</td>
                        <td className="px-5 py-3 text-slate-600">{row.members}</td>
                        <td className="px-5 py-3 text-slate-600">{row.leads}</td>
                        <td className="px-5 py-3 text-slate-600">{row.open_deals}</td>
                        <td className="px-5 py-3 text-slate-600">{formatCurrency(row.pipeline_value)}</td>
                        <td className="px-5 py-3 text-slate-600">{row.won_deals}</td>
                        <td className="px-5 py-3 text-slate-600">{row.lost_deals}</td>
                        <td className="px-5 py-3 font-medium text-slate-700">{formatCurrency(row.won_revenue)}</td>
                        <td className="px-5 py-3 text-slate-600">{row.win_rate}%</td>
                        <td className="px-5 py-3 text-slate-600">{row.activities_completed}</td>
                        <td className={`px-5 py-3 ${row.overdue_follow_ups ? "font-medium text-rose-600" : "text-slate-600"}`}>{row.overdue_follow_ups}</td>
                      </tr>
                    ))}
                    {performance.by_team.length === 0 && <EmptyRow colSpan={12} text="No teams match this filter." />}
                  </tbody>
                </table>
              </DataSection>

              <DataSection title="Performance by manager" subtitle="Compare managers across every team in the selected slice.">
                <table className="w-full min-w-[900px] text-left text-sm">
                  <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400">
                    <tr>
                      <th className="px-5 py-3">Manager</th>
                      <th className="px-5 py-3">Team</th>
                      <th className="px-5 py-3">Scope size</th>
                      <th className="px-5 py-3">Leads</th>
                      <th className="px-5 py-3">Open deals</th>
                      <th className="px-5 py-3">Pipeline</th>
                      <th className="px-5 py-3">Won</th>
                      <th className="px-5 py-3">Lost</th>
                      <th className="px-5 py-3">Won revenue</th>
                      <th className="px-5 py-3">Win rate</th>
                      <th className="px-5 py-3">Overdue</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {performance.by_manager.map((row) => (
                      <tr key={row.user_id}>
                        <td className="px-5 py-3 font-medium">{row.name}</td>
                        <td className="px-5 py-3 text-slate-600">{row.team ?? "Unassigned"}</td>
                        <td className="px-5 py-3 text-slate-600">{row.members}</td>
                        <td className="px-5 py-3 text-slate-600">{row.leads}</td>
                        <td className="px-5 py-3 text-slate-600">{row.open_deals}</td>
                        <td className="px-5 py-3 text-slate-600">{formatCurrency(row.pipeline_value)}</td>
                        <td className="px-5 py-3 text-slate-600">{row.won_deals}</td>
                        <td className="px-5 py-3 text-slate-600">{row.lost_deals}</td>
                        <td className="px-5 py-3 font-medium text-slate-700">{formatCurrency(row.won_revenue)}</td>
                        <td className="px-5 py-3 text-slate-600">{row.win_rate}%</td>
                        <td className={`px-5 py-3 ${row.overdue_follow_ups ? "font-medium text-rose-600" : "text-slate-600"}`}>{row.overdue_follow_ups}</td>
                      </tr>
                    ))}
                    {performance.by_manager.length === 0 && <EmptyRow colSpan={11} text="No managers in this slice." />}
                  </tbody>
                </table>
              </DataSection>

              <DataSection title="Performance by individual" subtitle="Every business user in scope, including inactive owners with historical records.">
                <table className="w-full min-w-[1100px] text-left text-sm">
                  <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400">
                    <tr>
                      <th className="px-5 py-3">Name</th>
                      <th className="px-5 py-3">Role</th>
                      <th className="px-5 py-3">Team</th>
                      <th className="px-5 py-3">Manager</th>
                      <th className="px-5 py-3">Status</th>
                      <th className="px-5 py-3">Leads</th>
                      <th className="px-5 py-3">Open deals</th>
                      <th className="px-5 py-3">Pipeline</th>
                      <th className="px-5 py-3">Won</th>
                      <th className="px-5 py-3">Lost</th>
                      <th className="px-5 py-3">Won revenue</th>
                      <th className="px-5 py-3">Win rate</th>
                      <th className="px-5 py-3">Activities</th>
                      <th className="px-5 py-3">Overdue</th>
                      <th className="px-5 py-3">Last activity</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {performance.by_individual.map((row) => (
                      <tr key={row.user_id}>
                        <td className="px-5 py-3 font-medium">{row.name}</td>
                        <td className="px-5 py-3 text-slate-600">{row.role_label}</td>
                        <td className="px-5 py-3 text-slate-600">{row.team ?? "Unassigned"}</td>
                        <td className="px-5 py-3 text-slate-600">{row.manager ?? "—"}</td>
                        <td className="px-5 py-3"><span className={badgeClass(row.is_active)}>{row.is_active ? "Active" : "Inactive"}</span></td>
                        <td className="px-5 py-3 text-slate-600">{row.leads}</td>
                        <td className="px-5 py-3 text-slate-600">{row.open_deals}</td>
                        <td className="px-5 py-3 text-slate-600">{formatCurrency(row.pipeline_value)}</td>
                        <td className="px-5 py-3 text-slate-600">{row.won_deals}</td>
                        <td className="px-5 py-3 text-slate-600">{row.lost_deals}</td>
                        <td className="px-5 py-3 font-medium text-slate-700">{formatCurrency(row.won_revenue)}</td>
                        <td className="px-5 py-3 text-slate-600">{row.win_rate}%</td>
                        <td className="px-5 py-3 text-slate-600">{row.activities_completed}</td>
                        <td className={`px-5 py-3 ${row.overdue_follow_ups ? "font-medium text-rose-600" : "text-slate-600"}`}>{row.overdue_follow_ups}</td>
                        <td className="px-5 py-3 text-slate-500">{row.last_activity_at ? formatDate(row.last_activity_at, true) : "—"}</td>
                      </tr>
                    ))}
                    {performance.by_individual.length === 0 && <EmptyRow colSpan={15} text="No business users match this filter." />}
                  </tbody>
                </table>
              </DataSection>
              <p className="text-right text-[11px] text-slate-400">Performance calculated {formatDate(performance.as_of, true)}. Private notes and encrypted chat are excluded.</p>
            </>
          )}
        </section>
      )}

      {tab === "audit" && (
        <section className="space-y-5">
          <form
            onSubmit={(event) => { event.preventDefault(); void loadAudit(); }}
            className="flex flex-wrap items-end gap-3 rounded-2xl border border-slate-200 bg-surface p-4 shadow-sm"
          >
            <label className="field-label">
              Action
              <input value={auditAction} onChange={(event) => setAuditAction(event.target.value)} className="input mt-1" placeholder="e.g. auth.login" />
            </label>
            <label className="field-label">
              Actor ID
              <input value={auditActor} onChange={(event) => setAuditActor(event.target.value)} className="input mt-1 w-28" placeholder="User ID" />
            </label>
            <label className="field-label">
              Employee ID
              <input value={auditEmployee} onChange={(event) => setAuditEmployee(event.target.value)} className="input mt-1" placeholder="e.g. AGT-2026-00001" />
            </label>
            <label className="field-label">
              Outcome
              <select value={auditSuccess} onChange={(event) => setAuditSuccess(event.target.value)} className="input mt-1 bg-surface">
                <option value="">All outcomes</option>
                <option value="true">Successful</option>
                <option value="false">Failed</option>
              </select>
            </label>
            <button type="submit" className="primary-button" disabled={auditBusy}>{auditBusy ? "Loading…" : "Apply filters"}</button>
            <p className="ml-auto max-w-sm text-xs text-slate-500">Read, write, export, assignment, sign-in, and oversight actions are retained for at least one year. Request bodies are redacted.</p>
          </form>

          <DataSection title="Audit trail" subtitle={`Latest ${auditRows.length} matching event(s), newest first.`}>
            <table className="w-full min-w-[980px] text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400">
                <tr>
                  <th className="px-5 py-3">When</th>
                  <th className="px-5 py-3">Actor</th>
                  <th className="px-5 py-3">Employee ID</th>
                  <th className="px-5 py-3">Action</th>
                  <th className="px-5 py-3">Entity</th>
                  <th className="px-5 py-3">Outcome</th>
                  <th className="px-5 py-3">IP</th>
                  <th className="px-5 py-3">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {auditRows.map((row) => (
                  <tr key={row.id} className="hover:bg-slate-50/60">
                    <td className="px-5 py-3 text-slate-500">{formatDate(row.created_at, true)}</td>
                    <td className="px-5 py-3 font-medium">{row.actor_name ?? "System"}</td>
                    <td className="px-5 py-3 text-slate-600">{row.actor_employee_id ?? "—"}</td>
                    <td className="px-5 py-3 text-slate-700">{row.action}</td>
                    <td className="px-5 py-3 text-slate-600">{row.entity_type}{row.entity_id ? ` #${row.entity_id}` : ""}</td>
                    <td className="px-5 py-3">
                      <span className={row.success ? badgeClass(true) : "rounded-full bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-700"}>
                        {row.success ? "Success" : "Failed"}
                      </span>
                    </td>
                    <td className="px-5 py-3 text-slate-500">{row.ip_address ?? "—"}</td>
                    <td className="max-w-xs truncate px-5 py-3 text-xs text-slate-500" title={row.details ? JSON.stringify(row.details) : ""}>
                      {row.details ? JSON.stringify(row.details) : "—"}
                    </td>
                  </tr>
                ))}
                {auditRows.length === 0 && <EmptyRow colSpan={8} text="No audit events match these filters." />}
              </tbody>
            </table>
          </DataSection>
        </section>
      )}

      {tab === "security" && (
        <section className="space-y-6">
          {security && (
            <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-label="Security summary">
              <MetricCard label="Active users" value={security.active_users} hint={`${security.deactivated_users} deactivated`} />
              <MetricCard label="Active sessions" value={security.active_sessions} hint={`${security.sessions_expiring_24h} expire within 24h`} tone="sky" />
              <MetricCard label="Failed sign-ins (24h / 7d)" value={`${security.failed_logins_24h} / ${security.failed_logins_7d}`} hint={`${security.successful_logins_7d} successful in 7d`} tone="rose" />
              <MetricCard label="Locked / stale accounts" value={`${security.locked_accounts} / ${security.stale_accounts}`} hint={`${security.pending_invites} pending invite(s)`} tone="amber" />
            </section>
          )}

          <DataSection title="Active sessions" subtitle="Inspect devices and revoke business-user sessions. Superadmin and Sales Director sessions are protected; every action is audited.">
            <table className="w-full min-w-[980px] text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400">
                <tr>
                  <th className="px-5 py-3">User</th>
                  <th className="px-5 py-3">Employee ID</th>
                  <th className="px-5 py-3">Role</th>
                  <th className="px-5 py-3">Device</th>
                  <th className="px-5 py-3">IP</th>
                  <th className="px-5 py-3">Started</th>
                  <th className="px-5 py-3">Last used</th>
                  <th className="px-5 py-3">Expires</th>
                  <th className="px-5 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {sessions.map((session) => {
                  const protectedSession = ["it_admin", "sales_director"].includes(session.role);
                  return (
                    <tr key={session.id}>
                      <td className="px-5 py-3">
                        <p className="font-medium">{session.user_name}</p>
                        <p className="text-xs text-slate-500">{session.user_email}</p>
                      </td>
                      <td className="px-5 py-3 text-slate-600">{session.employee_id ?? "—"}</td>
                      <td className="px-5 py-3 text-slate-600">{session.role}</td>
                      <td className="max-w-xs truncate px-5 py-3 text-xs text-slate-500" title={session.user_agent ?? ""}>{session.user_agent ?? "—"}</td>
                      <td className="px-5 py-3 text-slate-500">{session.ip_address ?? "—"}</td>
                      <td className="px-5 py-3 text-slate-500">{formatDate(session.created_at, true)}</td>
                      <td className="px-5 py-3 text-slate-500">{formatDate(session.last_used_at, true)}</td>
                      <td className="px-5 py-3 text-slate-500">{formatDate(session.expires_at, true)}</td>
                      <td className="px-5 py-3 text-right">
                        {protectedSession ? (
                          <span className="text-xs font-medium text-slate-400" title="Superadmin and Sales Director sessions cannot be revoked here">Protected</span>
                        ) : (
                          <div className="flex justify-end gap-2">
                            <button onClick={() => void revokeSession(session)} className="text-xs font-semibold text-rose-600 hover:text-rose-700">Revoke</button>
                            <button onClick={() => void revokeAllForUser(session.user_id, session.user_name)} className="text-xs font-semibold text-indigo-600 hover:text-indigo-700">Revoke all</button>
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
                {sessions.length === 0 && <EmptyRow colSpan={9} text="No active sessions." />}
              </tbody>
            </table>
          </DataSection>

          {security && (
            <DataSection title="Recent security events" subtitle="Latest audited sign-in and security activity.">
              <table className="w-full min-w-[760px] text-left text-sm">
                <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400">
                  <tr>
                    <th className="px-5 py-3">When</th>
                    <th className="px-5 py-3">Action</th>
                    <th className="px-5 py-3">Entity</th>
                    <th className="px-5 py-3">Outcome</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {security.recent_events.map((event) => (
                    <tr key={event.id}>
                      <td className="px-5 py-3 text-slate-500">{formatDate(event.created_at, true)}</td>
                      <td className="px-5 py-3 font-medium text-slate-700">{event.action}</td>
                      <td className="px-5 py-3 text-slate-600">{event.entity_type}{event.entity_id ? ` #${event.entity_id}` : ""}</td>
                      <td className="px-5 py-3"><span className={event.success ? badgeClass(true) : "rounded-full bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-700"}>{event.success ? "Success" : "Failed"}</span></td>
                    </tr>
                  ))}
                  {security.recent_events.length === 0 && <EmptyRow colSpan={4} text="No recent security events." />}
                </tbody>
              </table>
            </DataSection>
          )}
        </section>
      )}

      {tab === "authorization" && (
        <section className="space-y-6">
          {!authorization ? (
            <div className="h-56 animate-pulse rounded-2xl bg-surface" />
          ) : (
            <>
              <DataSection title="Role authorization matrix" subtitle="How each role reads and writes customer records. Account administration stays with the Superadmin.">
                <table className="w-full min-w-[820px] text-left text-sm">
                  <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400">
                    <tr>
                      <th className="px-5 py-3">Role</th>
                      <th className="px-5 py-3">Active users</th>
                      <th className="px-5 py-3">Read scope</th>
                      <th className="px-5 py-3">Write scope</th>
                      <th className="px-5 py-3">Manage team data</th>
                      <th className="px-5 py-3">Private notes</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {authorization.roles.map((role) => (
                      <tr key={role.role}>
                        <td className="px-5 py-3 font-medium">{role.label}</td>
                        <td className="px-5 py-3 text-slate-600">{role.active_users}</td>
                        <td className="px-5 py-3 text-slate-600">{role.read_scope}</td>
                        <td className="px-5 py-3 text-slate-600">{role.write_scope}</td>
                        <td className="px-5 py-3"><span className={badgeClass(role.can_manage_team)}>{role.can_manage_team ? "Yes" : "No"}</span></td>
                        <td className="px-5 py-3 text-slate-600">{role.private_notes}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </DataSection>

              <DataSection title="Account authorization" subtitle="Visible owner count and capability flags for every account.">
                <table className="w-full min-w-[980px] text-left text-sm">
                  <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400">
                    <tr>
                      <th className="px-5 py-3">Name</th>
                      <th className="px-5 py-3">Email</th>
                      <th className="px-5 py-3">Role</th>
                      <th className="px-5 py-3">Team</th>
                      <th className="px-5 py-3">Status</th>
                      <th className="px-5 py-3">Visible owners</th>
                      <th className="px-5 py-3">Write</th>
                      <th className="px-5 py-3">Manage team</th>
                      <th className="px-5 py-3">Read all</th>
                      <th className="px-5 py-3">Last login</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {authorization.users.map((user) => (
                      <tr key={user.id}>
                        <td className="px-5 py-3 font-medium">{user.full_name}</td>
                        <td className="px-5 py-3 text-slate-600">{user.email}</td>
                        <td className="px-5 py-3 text-slate-600">{user.role_label}</td>
                        <td className="px-5 py-3 text-slate-600">{user.team ?? "—"}</td>
                        <td className="px-5 py-3"><span className={badgeClass(user.is_active)}>{user.is_active ? "Active" : "Inactive"}</span></td>
                        <td className="px-5 py-3 text-slate-600">{user.visible_owners}</td>
                        <td className="px-5 py-3"><span className={badgeClass(user.can_write_customers)}>{user.can_write_customers ? "Yes" : "No"}</span></td>
                        <td className="px-5 py-3"><span className={badgeClass(user.can_manage_team_data)}>{user.can_manage_team_data ? "Yes" : "No"}</span></td>
                        <td className="px-5 py-3"><span className={badgeClass(user.can_read_all)}>{user.can_read_all ? "Yes" : "No"}</span></td>
                        <td className="px-5 py-3 text-slate-500">{user.last_login_at ? formatDate(user.last_login_at, true) : "Never"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </DataSection>

              <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
                <h2 className="font-semibold">Role capabilities and boundaries</h2>
                <div className="mt-4 grid gap-3 md:grid-cols-2">
                  {authorization.capabilities.map((item) => (
                    <article key={item.key} className="rounded-xl border border-slate-100 bg-slate-50/60 p-4">
                      <h3 className="text-sm font-semibold text-slate-800">{item.label}</h3>
                      <p className="mt-1 text-xs leading-5 text-slate-600">{item.detail}</p>
                    </article>
                  ))}
                </div>
              </section>
            </>
          )}
        </section>
      )}
    </div>
  );
}

function MetricCard({ label, value, hint, tone = "indigo" }: { label: string; value: string | number; hint?: string; tone?: string }) {
  const tones: Record<string, string> = {
    indigo: "bg-indigo-500",
    emerald: "bg-emerald-500",
    violet: "bg-violet-500",
    amber: "bg-amber-500",
    sky: "bg-sky-500",
    rose: "bg-rose-500",
  };
  return (
    <article className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
      <div className={`mb-4 h-1.5 w-10 rounded-full ${tones[tone] ?? tones.indigo}`} />
      <p className="text-sm text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-bold tracking-tight">{value}</p>
      {hint && <p className="mt-1 text-xs text-slate-400">{hint}</p>}
    </article>
  );
}

function DataSection({ title, subtitle, children }: { title: string; subtitle?: string; children: React.ReactNode }) {
  return (
    <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
      <div className="border-b border-slate-100 p-5">
        <h2 className="font-semibold">{title}</h2>
        {subtitle && <p className="mt-1 text-xs text-slate-500">{subtitle}</p>}
      </div>
      <div className="overflow-x-auto">{children}</div>
    </section>
  );
}

function EmptyRow({ colSpan, text }: { colSpan: number; text: string }) {
  return (
    <tr>
      <td colSpan={colSpan} className="px-5 py-10 text-center text-slate-500">{text}</td>
    </tr>
  );
}
