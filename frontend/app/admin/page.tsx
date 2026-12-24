"use client";

import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";

import { apiFetch, authToken, formatDate, initials } from "@/lib/api";
import EmailTemplatesPanel from "@/components/admin/email-templates-panel";
import { useFeedback } from "@/components/ui/feedback";
import {
  inviteFormSchema,
  teamFormSchema,
  territoryFormSchema,
  userCreateSchema,
  userUpdateSchema,
  validateOrReport,
} from "@/lib/validation";

type Me = { id: number; full_name: string; email: string; role: string; role_label?: string | null };
type AdminUser = {
  id: number;
  email: string;
  full_name: string;
  role: string;
  role_label: string | null;
  is_active: boolean;
  team_id: number | null;
  manager_id: number | null;
  territory_id: number | null;
  job_title: string | null;
  phone: string | null;
  employee_id: string | null;
  hire_date: string | null;
  last_login_at: string | null;
  failed_login_attempts?: number;
  locked_until?: string | null;
  created_at: string;
};
type Team = { id: number; name: string; department: string | null; description: string | null; manager_id: number | null; is_active: boolean; member_count: number; created_at: string };
type Territory = { id: number; name: string; region: string | null; description: string | null; is_active: boolean; created_at: string };
type Invite = {
  id: number;
  email: string;
  full_name: string;
  role: string;
  team_id: number | null;
  manager_id: number | null;
  territory_id: number | null;
  expires_at: string;
  accepted_at: string | null;
  revoked_at: string | null;
  created_at: string;
  invite_url?: string;
  email_sent_at?: string | null;
  email_last_error?: string | null;
  email_sent?: boolean;
  email_detail?: string | null;
};
type Audit = { id: number; actor_id: number | null; actor_name: string | null; actor_employee_id: string | null; action: string; entity_type: string; entity_id: number | null; details: Record<string, unknown> | null; changes: Record<string, unknown> | null; request_id: string | null; ip_address: string | null; success: boolean; created_at: string };
type Security = { active_users: number; deactivated_users: number; pending_invites: number; active_sessions: number; failed_logins_7d: number; successful_logins_7d: number; failed_logins_24h: number; locked_accounts: number; stale_accounts: number; sessions_expiring_24h: number; recent_events: Audit[] };
type Organization = { users: number; teams: number; territories: number; managers: number; unassigned_users: number };
type Session = { id: number; user_id: number; user_agent: string | null; ip_address: string | null; created_at: string; last_used_at: string; expires_at: string; revoked_at: string | null };
type AdminSession = Session & { user_name: string; user_email: string; employee_id: string | null; role: string };
type Health = {
  status: string;
  app_name: string;
  version: string;
  environment: string;
  server_time: string;
  uptime_seconds: number;
  database_connected: boolean;
  database_latency_ms: number;
  database_dialect: string;
  counts: Record<string, number>;
  security: Record<string, number>;
  configuration: Record<string, string | boolean>;
};

const ROLES: { value: string; label: string }[] = [
  { value: "it_admin", label: "Superadmin" },
  { value: "sales_director", label: "Sales Director" },
  { value: "admin", label: "Manager" },
  { value: "sales_representative", label: "Sales Agent" },
];

const TABS = ["Overview", "Monitoring", "Users", "Invitations", "Email templates", "Teams & territories", "Audit log"] as const;
type Tab = (typeof TABS)[number];

const AUDIT_RANGES = [
  { value: "all", label: "All time" },
  { value: "1h", label: "Past 1 hour" },
  { value: "12h", label: "Past 12 hours" },
  { value: "24h", label: "Past 24 hours" },
  { value: "30d", label: "Past 30 days" },
  { value: "custom", label: "Custom dates" },
] as const;

const AUDIT_RANGE_MS: Record<string, number> = {
  "1h": 60 * 60 * 1000,
  "12h": 12 * 60 * 60 * 1000,
  "24h": 24 * 60 * 60 * 1000,
  "30d": 30 * 24 * 60 * 60 * 1000,
};

function nullableNumber(value: FormDataEntryValue | null): number | null {
  const text = String(value ?? "").trim();
  return text ? Number(text) : null;
}

function nullableText(value: FormDataEntryValue | null): string | null {
  const text = String(value ?? "").trim();
  return text || null;
}

export default function AdminPage() {
  const { prompt, confirm, toast } = useFeedback();
  const [me, setMe] = useState<Me | null>(null);
  const [accessError, setAccessError] = useState("");
  const [tab, setTab] = useState<Tab>("Overview");
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [teams, setTeams] = useState<Team[]>([]);
  const [territories, setTerritories] = useState<Territory[]>([]);
  const [invites, setInvites] = useState<Invite[]>([]);
  const [audit, setAudit] = useState<Audit[]>([]);
  const [security, setSecurity] = useState<Security | null>(null);
  const [organization, setOrganization] = useState<Organization | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [adminSessions, setAdminSessions] = useState<AdminSession[]>([]);
  const [monitoring, setMonitoring] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [userModal, setUserModal] = useState<{ kind: "create" } | { kind: "edit"; user: AdminUser } | { kind: "sessions"; user: AdminUser } | null>(null);
  const [sessions, setSessions] = useState<Session[]>([]);
  const [inviteLink, setInviteLink] = useState("");
  const [inviteDelivery, setInviteDelivery] = useState<{ sent: boolean; detail: string } | null>(null);
  const [auditAction, setAuditAction] = useState("");
  const [auditEntity, setAuditEntity] = useState("");
  const [auditRequest, setAuditRequest] = useState("");
  const [auditRange, setAuditRange] = useState<string>("all");
  const [auditFrom, setAuditFrom] = useState("");
  const [auditTo, setAuditTo] = useState("");

  const loadDirectory = useCallback(async () => {
    const [userList, teamList, territoryList, inviteList] = await Promise.all([
      apiFetch<AdminUser[]>("/admin/users"),
      apiFetch<Team[]>("/admin/teams"),
      apiFetch<Territory[]>("/admin/territories"),
      apiFetch<Invite[]>("/admin/invites"),
    ]);
    setUsers(userList);
    setTeams(teamList);
    setTerritories(territoryList);
    setInvites(inviteList);
  }, []);

  const loadOverview = useCallback(async () => {
    const [securitySummary, orgSummary, recentAudit] = await Promise.all([
      apiFetch<Security>("/admin/security/summary"),
      apiFetch<Organization>("/admin/organization/summary"),
      apiFetch<Audit[]>("/admin/audit-logs?limit=25"),
    ]);
    setSecurity(securitySummary);
    setOrganization(orgSummary);
    setAudit(recentAudit);
  }, []);

  const loadMonitoring = useCallback(async () => {
    setMonitoring(true);
    try {
      const [systemHealth, activeSessions] = await Promise.all([
        apiFetch<Health>("/admin/system/health"),
        apiFetch<AdminSession[]>("/admin/sessions?active_only=true"),
      ]);
      setHealth(systemHealth);
      setAdminSessions(activeSessions);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load monitoring data.");
    } finally {
      setMonitoring(false);
    }
  }, []);

  useEffect(() => {
    async function boot() {
      if (!authToken()) {
        setAccessError("Sign in to access the administration console.");
        return;
      }
      try {
        const current = await apiFetch<Me>("/auth/me");
        setMe(current);
        if (!["it_admin"].includes(current.role)) {
          setAccessError("The administration console is limited to Superadmins.");
          return;
        }
        await Promise.all([loadDirectory(), loadOverview()]);
        setMessage("");
      } catch (reason) {
        setAccessError(reason instanceof Error ? reason.message : "Could not open the administration console.");
      }
    }
    void boot();
  }, [loadDirectory, loadOverview]);

  useEffect(() => {
    if (tab !== "Monitoring" || health) return;
    const timer = window.setTimeout(() => void loadMonitoring(), 0);
    return () => window.clearTimeout(timer);
  }, [tab, health, loadMonitoring]);

  async function unlockAccount(user: AdminUser) {
    setError("");
    try {
      await apiFetch<AdminUser>(`/admin/users/${user.id}/unlock`, { method: "POST" });
      await loadDirectory();
      setMessage(`${user.full_name} was unlocked and can sign in again.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not unlock the account.");
    }
  }

  async function revokeAllSessions(user: AdminUser) {
    setError("");
    try {
      const result = await apiFetch<{ revoked: number }>(`/admin/users/${user.id}/revoke-sessions`, { method: "POST" });
      await Promise.all([loadDirectory(), health ? loadMonitoring() : Promise.resolve()]);
      setMessage(`Signed out ${result.revoked} session${result.revoked === 1 ? "" : "s"} for ${user.full_name}.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not sign out the sessions.");
    }
  }

  async function revokeAdminSession(session: AdminSession) {
    setError("");
    try {
      await apiFetch(`/admin/sessions/${session.id}/revoke`, { method: "POST" });
      setAdminSessions((current) => current.filter((item) => item.id !== session.id));
      setMessage(`Signed out ${session.user_name}'s session.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not revoke the session.");
    }
  }

  async function refreshAudit() {
    setError("");
    const params = new URLSearchParams({ limit: "500" });
    if (auditAction.trim()) params.set("action", auditAction.trim());
    if (auditEntity.trim()) params.set("entity_type", auditEntity.trim());
    if (auditRequest.trim()) params.set("request_id", auditRequest.trim());

    const now = new Date();
    let start: Date | null = null;
    let end: Date | null = null;
    if (auditRange === "custom") {
      if (auditFrom) start = new Date(`${auditFrom}T00:00:00`);
      if (auditTo) end = new Date(`${auditTo}T23:59:59.999`);
      if (start && end && start > end) {
        setError("The start date must be on or before the end date.");
        return;
      }
      if (start && Number.isNaN(start.getTime())) start = null;
      if (end && Number.isNaN(end.getTime())) end = null;
    } else if (auditRange !== "all") {
      start = new Date(now.getTime() - AUDIT_RANGE_MS[auditRange]);
      end = now;
    }
    if (start) params.set("start_at", start.toISOString());
    if (end) params.set("end_at", end.toISOString());

    try {
      setAudit(await apiFetch<Audit[]>(`/admin/audit-logs?${params.toString()}`));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load audit logs.");
    }
  }

  async function resetAuditFilters() {
    setAuditAction("");
    setAuditEntity("");
    setAuditRequest("");
    setAuditRange("all");
    setAuditFrom("");
    setAuditTo("");
    setError("");
    try {
      setAudit(await apiFetch<Audit[]>("/admin/audit-logs?limit=500"));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load audit logs.");
    }
  }

  async function createUser(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    const form = new FormData(event.currentTarget);
    const values = Object.fromEntries(
      ["email", "full_name", "password", "role", "team_id", "manager_id", "territory_id", "job_title", "phone", "employee_id", "hire_date"]
        .map((key) => [key, String(form.get(key) ?? "")]),
    );
    const check = validateOrReport(userCreateSchema, values);
    if (!check.ok) {
      setError(check.error);
      return;
    }
    const payload = {
      ...check.data,
      team_id: nullableNumber(values.team_id),
      manager_id: nullableNumber(values.manager_id),
      territory_id: nullableNumber(values.territory_id),
      job_title: nullableText(values.job_title),
      phone: nullableText(values.phone),
      employee_id: nullableText(values.employee_id),
      hire_date: nullableText(values.hire_date),
    };
    try {
      await apiFetch<AdminUser>("/admin/users", { method: "POST", body: JSON.stringify(payload) });
      setUserModal(null);
      await loadDirectory();
      setMessage(`Created ${payload.full_name}. A welcome email was sent if mail delivery is configured.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create the user.");
    }
  }

  async function updateUser(event: FormEvent<HTMLFormElement>, user: AdminUser) {
    event.preventDefault();
    setError("");
    const form = new FormData(event.currentTarget);
    const values = Object.fromEntries(
      ["full_name", "role", "team_id", "manager_id", "territory_id", "job_title", "phone", "hire_date"]
        .map((key) => [key, String(form.get(key) ?? "")]),
    );
    const check = validateOrReport(userUpdateSchema, values);
    if (!check.ok) {
      setError(check.error);
      return;
    }
    const payload = {
      ...check.data,
      team_id: nullableNumber(values.team_id),
      manager_id: nullableNumber(values.manager_id),
      territory_id: nullableNumber(values.territory_id),
      job_title: nullableText(values.job_title),
      phone: nullableText(values.phone),
      hire_date: nullableText(values.hire_date),
    };
    try {
      await apiFetch<AdminUser>(`/admin/users/${user.id}`, { method: "PATCH", body: JSON.stringify(payload) });
      setUserModal(null);
      await loadDirectory();
      setMessage(`Updated ${payload.full_name}.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update the user.");
    }
  }

  async function toggleActive(user: AdminUser) {
    setError("");
    if (user.is_active) {
      const approved = await confirm({
        title: `Deactivate ${user.full_name}?`,
        description: "The account will be blocked from signing in immediately. Their records stay intact and you can reactivate the account later.",
        confirmLabel: "Deactivate account",
        tone: "danger",
      });
      if (!approved) return;
    }
    try {
      await apiFetch<AdminUser>(`/admin/users/${user.id}`, { method: "PATCH", body: JSON.stringify({ is_active: !user.is_active }) });
      await loadDirectory();
      setMessage(`${user.full_name} is now ${user.is_active ? "deactivated" : "active"}.`);
      toast({ title: user.is_active ? "Account deactivated" : "Account reactivated", description: user.full_name, tone: user.is_active ? "warning" : "success" });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update the account.");
    }
  }

  async function resetPassword(user: AdminUser) {
    const newPassword = await prompt({
      title: `Reset password for ${user.full_name}`,
      description: "Use at least 12 characters with three of: uppercase, lowercase, numbers, symbols. Existing sessions will be revoked and the user will sign in with the new password.",
      label: "New password",
      type: "password",
      minLength: 12,
      required: true,
      confirmLabel: "Reset password",
    });
    if (!newPassword) return;
    try {
      await apiFetch(`/admin/users/${user.id}/reset-password`, { method: "POST", body: JSON.stringify({ new_password: newPassword }) });
      setMessage(`Password reset for ${user.full_name}. Existing sessions were revoked.`);
      toast({ title: "Password reset", description: `${user.full_name} must sign in again.`, tone: "success" });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not reset the password.");
    }
  }

  async function openSessions(user: AdminUser) {
    setUserModal({ kind: "sessions", user });
    setSessions([]);
    try {
      setSessions(await apiFetch<Session[]>(`/admin/users/${user.id}/sessions`));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load sessions.");
    }
  }

  async function revokeSession(session: Session) {
    try {
      await apiFetch(`/admin/sessions/${session.id}/revoke`, { method: "POST" });
      setSessions((current) => current.map((item) => item.id === session.id ? { ...item, revoked_at: new Date().toISOString() } : item));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not revoke the session.");
    }
  }

  async function createInvite(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    setError("");
    setInviteLink("");
    setInviteDelivery(null);
    const form = new FormData(formElement);
    const values = Object.fromEntries(
      ["email", "full_name", "role", "team_id", "manager_id", "territory_id"]
        .map((key) => [key, String(form.get(key) ?? "")]),
    );
    const check = validateOrReport(inviteFormSchema, values);
    if (!check.ok) {
      setError(check.error);
      return;
    }
    const payload = {
      ...check.data,
      team_id: nullableNumber(values.team_id),
      manager_id: nullableNumber(values.manager_id),
      territory_id: nullableNumber(values.territory_id),
    };
    try {
      const invite = await apiFetch<Invite>("/admin/invites", { method: "POST", body: JSON.stringify(payload) });
      setInviteLink(invite.invite_url ?? "");
      setInviteDelivery({ sent: Boolean(invite.email_sent), detail: invite.email_detail ?? "" });
      formElement.reset();
      await loadDirectory();
      setMessage(
        invite.email_sent
          ? `Invitation created for ${invite.email} and emailed. A backup one-time link is shown below.`
          : `Invitation created for ${invite.email}, but the email could not be sent. Share the one-time link below securely.`,
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create the invitation.");
    }
  }

  async function resendInvite(invite: Invite) {
    setError("");
    try {
      const resent = await apiFetch<Invite>(`/admin/invites/${invite.id}/resend`, { method: "POST" });
      setInviteLink(resent.invite_url ?? "");
      setInviteDelivery({ sent: Boolean(resent.email_sent), detail: resent.email_detail ?? "" });
      await loadDirectory();
      setMessage(
        resent.email_sent
          ? `Invitation re-sent to ${invite.email}. The previous link no longer works.`
          : `Could not email ${invite.email}. Share the new one-time link shown on the left.`,
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not resend the invitation.");
    }
  }

  async function revokeInvite(invite: Invite) {
    try {
      await apiFetch(`/admin/invites/${invite.id}`, { method: "DELETE" });
      await loadDirectory();
      setMessage(`Invitation for ${invite.email} revoked.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not revoke the invitation.");
    }
  }

  async function createTeam(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const values = Object.fromEntries(
      ["name", "department", "description", "manager_id"].map((key) => [key, String(form.get(key) ?? "")]),
    );
    const check = validateOrReport(teamFormSchema, values);
    if (!check.ok) {
      setError(check.error);
      return;
    }
    try {
      await apiFetch<Team>("/admin/teams", {
        method: "POST",
        body: JSON.stringify({
          ...check.data,
          department: nullableText(values.department),
          description: nullableText(values.description),
          manager_id: nullableNumber(values.manager_id),
        }),
      });
      formElement.reset();
      await loadDirectory();
      setMessage("Team created.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create the team.");
    }
  }

  async function createTerritory(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const values = Object.fromEntries(
      ["name", "region", "description"].map((key) => [key, String(form.get(key) ?? "")]),
    );
    const check = validateOrReport(territoryFormSchema, values);
    if (!check.ok) {
      setError(check.error);
      return;
    }
    try {
      await apiFetch<Territory>("/admin/territories", {
        method: "POST",
        body: JSON.stringify({
          ...check.data,
          region: nullableText(values.region),
          description: nullableText(values.description),
        }),
      });
      formElement.reset();
      await loadDirectory();
      setMessage("Territory created.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create the territory.");
    }
  }

  const filteredUsers = useMemo(
    () => users.filter((user) => `${user.full_name} ${user.email} ${user.role_label ?? user.role}`.toLowerCase().includes(search.toLowerCase())),
    [users, search],
  );
  const teamName = (id: number | null) => teams.find((team) => team.id === id)?.name ?? "—";
  const userName = (id: number | null) => users.find((user) => user.id === id)?.full_name ?? "—";
  const territoryName = (id: number | null) => territories.find((territory) => territory.id === id)?.name ?? "—";

  if (accessError) {
    return (
      <div className="p-5 md:p-8">
        <div className="rounded-2xl border border-amber-200 bg-amber-50 p-10 text-center text-amber-900">{accessError}</div>
      </div>
    );
  }

  if (!me) {
    return (
      <div className="p-5 md:p-8">
        <div className="h-16 animate-pulse rounded-2xl bg-surface" />
        <div className="mt-6 h-96 animate-pulse rounded-2xl bg-surface" />
      </div>
    );
  }

  return (
    <div className="p-5 md:p-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-indigo-600">Administration</p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight">Organization & security console</h1>
          <p className="mt-2 text-sm text-slate-500">Manage accounts, access, hierarchy, invitations, and audit trails.</p>
        </div>
        <div className="flex gap-2">
          <button onClick={() => void Promise.all([loadDirectory(), loadOverview()])} className="soft-button">Refresh</button>
          <button onClick={() => setUserModal({ kind: "create" })} className="primary-button">+ New user</button>
        </div>
      </header>

      {message && <p className="mb-5 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{message}</p>}
      {error && <p className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}

      <div className="mb-6 flex flex-wrap gap-2" role="tablist" aria-label="Administration sections">
        {TABS.map((item) => (
          <button
            key={item}
            role="tab"
            aria-selected={tab === item}
            onClick={() => setTab(item)}
            className={tab === item ? "primary-button" : "soft-button bg-surface"}
          >
            {item}
          </button>
        ))}
      </div>

      {tab === "Overview" && (
        <div className="space-y-6">
          <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
            <Stat label="Active users" value={security?.active_users ?? 0} tone="bg-indigo-500" />
            <Stat label="Deactivated" value={security?.deactivated_users ?? 0} tone="bg-slate-400" />
            <Stat label="Pending invites" value={security?.pending_invites ?? 0} tone="bg-amber-500" />
            <Stat label="Active sessions" value={security?.active_sessions ?? 0} tone="bg-sky-500" />
            <Stat label="Failed logins (7d)" value={security?.failed_logins_7d ?? 0} tone="bg-rose-500" />
          </section>
          <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
            <Stat label="People" value={organization?.users ?? 0} tone="bg-indigo-500" />
            <Stat label="Teams" value={organization?.teams ?? 0} tone="bg-sky-500" />
            <Stat label="Territories" value={organization?.territories ?? 0} tone="bg-emerald-500" />
            <Stat label="Managers" value={organization?.managers ?? 0} tone="bg-violet-500" />
            <Stat label="Without a team" value={organization?.unassigned_users ?? 0} tone="bg-amber-500" />
          </section>
          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
            <div className="border-b border-slate-100 p-5">
              <h2 className="font-semibold">Recent security events</h2>
              <p className="mt-1 text-sm text-slate-500">Logins, permission changes, invitations, and account updates.</p>
            </div>
            <AuditTable entries={security?.recent_events ?? audit.slice(0, 15)} />
          </section>
        </div>
      )}

      {tab === "Monitoring" && (
        <div className="space-y-6">
          <section className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
            <div>
              <h2 className="font-semibold">System health</h2>
              <p className="mt-1 text-sm text-slate-500">Live checks that only the Superadmin can see. Chat message content is never exposed.</p>
            </div>
            <div className="flex items-center gap-3">
              <span className={`rounded-full px-3 py-1 text-xs font-semibold ${health?.status === "ok" ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-700"}`}>
                {health ? (health.status === "ok" ? "All systems normal" : "Degraded") : "Checking…"}
              </span>
              <button onClick={() => void loadMonitoring()} className="soft-button" disabled={monitoring}>
                {monitoring ? "Refreshing…" : "Refresh"}
              </button>
            </div>
          </section>

          <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Stat label="Database" value={health?.database_connected ? "Connected" : "Down"} tone={health?.database_connected ? "bg-emerald-500" : "bg-rose-500"} />
            <Stat label="Database latency" value={health ? `${health.database_latency_ms} ms` : "—"} tone="bg-sky-500" />
            <Stat label="Uptime" value={health ? formatUptime(health.uptime_seconds) : "—"} tone="bg-indigo-500" />
            <Stat label="Active sessions" value={health?.counts.active_sessions ?? 0} tone="bg-violet-500" />
          </section>

          <div className="grid gap-6 xl:grid-cols-[1.4fr_1fr]">
            <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
              <div className="border-b border-slate-100 p-5">
                <h2 className="font-semibold">Record counts</h2>
                <p className="mt-1 text-sm text-slate-500">How much data the workspace holds right now.</p>
              </div>
              <div className="grid grid-cols-2 gap-px bg-slate-100 sm:grid-cols-3">
                {Object.entries(health?.counts ?? {}).map(([key, value]) => (
                  <div key={key} className="bg-surface px-4 py-3">
                    <p className="text-xs uppercase tracking-wide text-slate-400">{key.replaceAll("_", " ")}</p>
                    <p className="mt-0.5 text-lg font-semibold">{value}</p>
                  </div>
                ))}
                {!health && <p className="col-span-full bg-surface px-4 py-8 text-center text-sm text-slate-500">Loading counts…</p>}
              </div>
            </section>

            <div className="space-y-6">
              <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
                <h2 className="font-semibold">Security signals</h2>
                <p className="mt-1 text-sm text-slate-500">Accounts that may need attention.</p>
                <div className="mt-4 space-y-2">
                  <MonitorRow label="Locked accounts" value={health?.security.locked_accounts ?? 0} alert={(health?.security.locked_accounts ?? 0) > 0} />
                  <MonitorRow label="Stale accounts (30d+)" value={health?.security.stale_accounts ?? 0} alert={(health?.security.stale_accounts ?? 0) > 0} />
                  <MonitorRow label="Sessions expiring (24h)" value={health?.security.sessions_expiring_24h ?? 0} />
                  <MonitorRow label="Failed logins (24h)" value={health?.security.failed_logins_24h ?? 0} alert={(health?.security.failed_logins_24h ?? 0) >= 5} />
                </div>
              </section>

              <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
                <h2 className="font-semibold">Configuration</h2>
                <p className="mt-1 text-sm text-slate-500">Non-secret runtime settings.</p>
                <dl className="mt-4 space-y-2 text-sm">
                  {Object.entries(health?.configuration ?? {}).map(([key, value]) => (
                    <div key={key} className="flex items-center justify-between gap-3 border-b border-slate-100 pb-2 last:border-0">
                      <dt className="text-slate-500">{key.replaceAll("_", " ")}</dt>
                      <dd className="font-medium text-slate-800">{String(value)}</dd>
                    </div>
                  ))}
                </dl>
              </section>
            </div>
          </div>

          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 p-5">
              <div>
                <h2 className="font-semibold">Active sessions</h2>
                <p className="mt-1 text-sm text-slate-500">Device metadata only — message content stays end-to-end encrypted.</p>
              </div>
              <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-600">{adminSessions.length} open</span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[820px] text-left text-sm">
                <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400">
                  <tr><th className="px-5 py-3">User</th><th className="px-5 py-3">Role</th><th className="px-5 py-3">Device</th><th className="px-5 py-3">IP</th><th className="px-5 py-3">Started</th><th className="px-5 py-3">Expires</th><th className="px-5 py-3">Action</th></tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {adminSessions.map((session) => (
                    <tr key={session.id}>
                      <td className="px-5 py-3">
                        <span className="block font-medium">{session.user_name}</span>
                        <span className="block text-xs text-slate-500">{session.user_email}</span>
                      </td>
                      <td className="px-5 py-3 text-slate-600">{session.role}</td>
                      <td className="max-w-xs truncate px-5 py-3 text-xs text-slate-500" title={session.user_agent ?? ""}>{session.user_agent ?? "Unknown"}</td>
                      <td className="px-5 py-3 text-slate-500">{session.ip_address ?? "—"}</td>
                      <td className="px-5 py-3 text-slate-500">{formatDate(session.created_at, true)}</td>
                      <td className="px-5 py-3 text-slate-500">{formatDate(session.expires_at, true)}</td>
                      <td className="px-5 py-3"><button onClick={() => void revokeAdminSession(session)} className="text-xs font-semibold text-rose-600">Sign out</button></td>
                    </tr>
                  ))}
                  {adminSessions.length === 0 && <tr><td colSpan={7} className="px-5 py-10 text-center text-slate-500">No active sessions.</td></tr>}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}

      {tab === "Users" && (
        <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
          <div className="flex flex-col justify-between gap-3 border-b border-slate-100 p-5 md:flex-row md:items-center">
            <div>
              <h2 className="font-semibold">Users</h2>
              <p className="mt-1 text-sm text-slate-500">{users.length} accounts · {users.filter((user) => !user.is_active).length} deactivated</p>
            </div>
            <label className="field-label">Search users
              <input value={search} onChange={(event) => setSearch(event.target.value)} className="input max-w-xs" placeholder="Search name, email, employee ID, or role" />
            </label>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[1000px] text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400">
                <tr>
                  <th className="px-5 py-3">User</th>
                  <th className="px-5 py-3">Employee ID</th>
                  <th className="px-5 py-3">Role</th>
                  <th className="px-5 py-3">Team</th>
                  <th className="px-5 py-3">Manager</th>
                  <th className="px-5 py-3">Territory</th>
                  <th className="px-5 py-3">Status</th>
                  <th className="px-5 py-3">Last login</th>
                  <th className="px-5 py-3">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredUsers.map((user) => (
                  <tr key={user.id} className="hover:bg-slate-50/60">
                    <td className="px-5 py-3">
                      <div className="flex items-center gap-3">
                        <span className="grid h-9 w-9 place-items-center rounded-full bg-indigo-100 text-xs font-bold text-indigo-700">{initials(user.full_name)}</span>
                        <span>
                          <span className="block font-medium">{user.full_name}</span>
                          <span className="block text-xs text-slate-500">{user.email}</span>
                        </span>
                      </div>
                    </td>
                    <td className="px-5 py-3 font-mono text-xs text-slate-600">{user.employee_id ?? "—"}</td>
                    <td className="px-5 py-3 text-slate-600">{user.role_label ?? user.role}</td>
                    <td className="px-5 py-3 text-slate-600">{teamName(user.team_id)}</td>
                    <td className="px-5 py-3 text-slate-600">{userName(user.manager_id)}</td>
                    <td className="px-5 py-3 text-slate-600">{territoryName(user.territory_id)}</td>
                    <td className="px-5 py-3">
                      <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${user.is_active ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-500"}`}>
                        {user.is_active ? "Active" : "Deactivated"}
                      </span>
                      {user.locked_until && new Date(user.locked_until) > new Date() && (
                        <span className="ml-1 rounded-full bg-rose-50 px-2 py-0.5 text-xs font-semibold text-rose-700">Locked</span>
                      )}
                    </td>
                    <td className="px-5 py-3 text-slate-500">{formatDate(user.last_login_at, true)}</td>
                    <td className="px-5 py-3">
                      <div className="flex flex-wrap gap-2 text-xs font-medium">
                        <button onClick={() => setUserModal({ kind: "edit", user })} className="text-indigo-600">Edit</button>
                        <button onClick={() => void toggleActive(user)} className={user.is_active ? "text-rose-600" : "text-emerald-600"}>{user.is_active ? "Deactivate" : "Activate"}</button>
                        <button onClick={() => void resetPassword(user)} className="text-slate-600">Reset password</button>
                        <button onClick={() => void openSessions(user)} className="text-slate-600">Sessions</button>
                        <button onClick={() => void revokeAllSessions(user)} className="text-amber-700">Sign out</button>
                        {user.locked_until && new Date(user.locked_until) > new Date() && (
                          <button onClick={() => void unlockAccount(user)} className="text-emerald-700">Unlock</button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
                {filteredUsers.length === 0 && <tr><td colSpan={9} className="px-5 py-10 text-center text-slate-500">No users match this search.</td></tr>}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {tab === "Invitations" && (
        <div className="grid gap-6 xl:grid-cols-[420px_1fr]">
          <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
            <h2 className="font-semibold">Invite a teammate</h2>
            <p className="mt-1 text-sm text-slate-500">The invitation is emailed automatically. A one-time link is also shown once as a backup.</p>
            <form onSubmit={createInvite} className="mt-4 space-y-3">
              <label className="field-label">Full name
                <input name="full_name" className="input" placeholder="Full name, e.g. Ada Lovelace" required />
              </label>
              <label className="field-label">Work email
                <input name="email" type="email" className="input" placeholder="Work email, e.g. agent@company.com" required />
              </label>
              <label className="field-label">Role
                <select name="role" className="input bg-surface" defaultValue="sales_representative">
                  {ROLES.map((role) => <option key={role.value} value={role.value}>{role.label}</option>)}
                </select>
              </label>
              <div className="grid grid-cols-2 gap-3">
                <label className="field-label">Team
                  <select name="team_id" className="input bg-surface">
                    <option value="">No team</option>
                    {teams.map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}
                  </select>
                </label>
                <label className="field-label">Manager
                  <select name="manager_id" className="input bg-surface">
                    <option value="">No manager</option>
                    {users.filter((user) => user.is_active).map((user) => <option key={user.id} value={user.id}>{user.full_name}</option>)}
                  </select>
                </label>
              </div>
              <label className="field-label">Territory
                <select name="territory_id" className="input bg-surface">
                  <option value="">No territory</option>
                  {territories.map((territory) => <option key={territory.id} value={territory.id}>{territory.name}</option>)}
                </select>
              </label>
              <button className="primary-button w-full">Create invitation</button>
            </form>
            {inviteLink && (
              <div className={`mt-4 rounded-xl border p-3 text-xs ${inviteDelivery?.sent ? "border-emerald-200 bg-emerald-50 text-emerald-900" : "border-amber-200 bg-amber-50 text-amber-900"}`}>
                <p className="font-semibold">{inviteDelivery?.sent ? "Invitation emailed" : "Email not sent — share this link"}</p>
                {inviteDelivery?.detail && <p className="mt-1">{inviteDelivery.detail}</p>}
                <p className="mt-2 font-semibold">One-time invite link</p>
                <p className="mt-1 break-all">{inviteLink}</p>
                <button onClick={() => void navigator.clipboard.writeText(inviteLink)} className="mt-2 font-semibold underline">Copy link</button>
              </div>
            )}
          </section>
          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
            <div className="border-b border-slate-100 p-5">
              <h2 className="font-semibold">Invitations</h2>
              <p className="mt-1 text-sm text-slate-500">Hashed, expiring invitations. Raw tokens are never stored; resending rotates the link.</p>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[720px] text-left text-sm">
                <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400">
                  <tr><th className="px-5 py-3">Invitee</th><th className="px-5 py-3">Role</th><th className="px-5 py-3">Expires</th><th className="px-5 py-3">Email</th><th className="px-5 py-3">Status</th><th className="px-5 py-3">Actions</th></tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {invites.map((invite) => {
                    const status = invite.accepted_at ? "Accepted" : invite.revoked_at ? "Revoked" : new Date(invite.expires_at) < new Date() ? "Expired" : "Pending";
                    const emailStatus = invite.email_sent_at ? "Sent" : invite.email_last_error ? "Failed" : "Not sent";
                    return (
                      <tr key={invite.id}>
                        <td className="px-5 py-3"><span className="block font-medium">{invite.full_name}</span><span className="block text-xs text-slate-500">{invite.email}</span></td>
                        <td className="px-5 py-3 text-slate-600">{ROLES.find((role) => role.value === invite.role)?.label ?? invite.role}</td>
                        <td className="px-5 py-3 text-slate-500">{formatDate(invite.expires_at, true)}</td>
                        <td className="px-5 py-3">
                          <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${emailStatus === "Sent" ? "bg-emerald-50 text-emerald-700" : emailStatus === "Failed" ? "bg-rose-50 text-rose-700" : "bg-slate-100 text-slate-500"}`} title={invite.email_last_error ?? undefined}>{emailStatus}</span>
                        </td>
                        <td className="px-5 py-3"><span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${status === "Pending" ? "bg-amber-50 text-amber-700" : status === "Accepted" ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-500"}`}>{status}</span></td>
                        <td className="px-5 py-3">
                          {status === "Pending" && (
                            <div className="flex flex-wrap gap-3">
                              <button onClick={() => void resendInvite(invite)} className="text-xs font-medium text-indigo-600">Resend email</button>
                              <button onClick={() => void revokeInvite(invite)} className="text-xs font-medium text-rose-600">Revoke</button>
                            </div>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                  {invites.length === 0 && <tr><td colSpan={6} className="px-5 py-10 text-center text-slate-500">No invitations yet.</td></tr>}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}

      {tab === "Email templates" && <EmailTemplatesPanel />}

      {tab === "Teams & territories" && (
        <div className="grid gap-6 xl:grid-cols-2">
          <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
            <h2 className="font-semibold">Teams</h2>
            <p className="mt-1 text-sm text-slate-500">Managers see their team&apos;s records. Everyone else sees their own.</p>
            <form onSubmit={createTeam} className="mt-4 grid gap-3 sm:grid-cols-2">
              <label className="field-label">Team name
                <input name="name" className="input" placeholder="Team name" required />
              </label>
              <label className="field-label">Department
                <input name="department" className="input" placeholder="Department" />
              </label>
              <label className="field-label">Team manager
                <select name="manager_id" className="input bg-surface">
                  <option value="">No manager</option>
                  {users.filter((user) => user.is_active).map((user) => <option key={user.id} value={user.id}>{user.full_name}</option>)}
                </select>
              </label>
              <label className="field-label">Description
                <input name="description" className="input" placeholder="Description" />
              </label>
              <button className="primary-button sm:col-span-2">Create team</button>
            </form>
            <ul className="mt-5 divide-y divide-slate-100">
              {teams.map((team) => (
                <li key={team.id} className="flex items-center justify-between py-3">
                  <div>
                    <p className="font-medium">{team.name}</p>
                    <p className="text-xs text-slate-500">{team.department ?? "No department"} · {team.member_count} members · Manager: {userName(team.manager_id)}</p>
                  </div>
                  <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${team.is_active ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-500"}`}>{team.is_active ? "Active" : "Inactive"}</span>
                </li>
              ))}
            </ul>
          </section>
          <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
            <h2 className="font-semibold">Territories</h2>
            <p className="mt-1 text-sm text-slate-500">Assign territories for reporting and coverage.</p>
            <form onSubmit={createTerritory} className="mt-4 grid gap-3 sm:grid-cols-2">
              <label className="field-label">Territory name
                <input name="name" className="input" placeholder="Territory name" required />
              </label>
              <label className="field-label">Region
                <input name="region" className="input" placeholder="Region" />
              </label>
              <label className="field-label sm:col-span-2">Description
                <input name="description" className="input" placeholder="Description" />
              </label>
              <button className="primary-button sm:col-span-2">Create territory</button>
            </form>
            <ul className="mt-5 divide-y divide-slate-100">
              {territories.map((territory) => (
                <li key={territory.id} className="flex items-center justify-between py-3">
                  <div>
                    <p className="font-medium">{territory.name}</p>
                    <p className="text-xs text-slate-500">{territory.region ?? "No region"} · {territory.description ?? "No description"}</p>
                  </div>
                  <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${territory.is_active ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-500"}`}>{territory.is_active ? "Active" : "Inactive"}</span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}

      {tab === "Audit log" && (
        <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
          <div className="border-b border-slate-100 p-5">
            <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
              <div>
                <h2 className="font-semibold">Audit log</h2>
                <p className="mt-1 text-sm text-slate-500">Every permission, ownership, and authentication change is recorded and retained for at least one year.</p>
              </div>
              <div className="flex flex-wrap items-end gap-2">
                <label className="field-label">Time range
                  <select value={auditRange} onChange={(event) => setAuditRange(event.target.value)} className="input max-w-40 bg-surface">
                    {AUDIT_RANGES.map((range) => <option key={range.value} value={range.value}>{range.label}</option>)}
                  </select>
                </label>
                {auditRange === "custom" && (
                  <>
                    <label className="field-label">From
                      <input type="date" value={auditFrom} max={auditTo || undefined} onChange={(event) => setAuditFrom(event.target.value)} className="input max-w-40" />
                    </label>
                    <label className="field-label">To
                      <input type="date" value={auditTo} min={auditFrom || undefined} onChange={(event) => setAuditTo(event.target.value)} className="input max-w-40" />
                    </label>
                  </>
                )}
                <label className="field-label">Action
                  <input value={auditAction} onChange={(event) => setAuditAction(event.target.value)} className="input max-w-40" placeholder="e.g. auth.login" />
                </label>
                <label className="field-label">Entity type
                  <input value={auditEntity} onChange={(event) => setAuditEntity(event.target.value)} className="input max-w-40" placeholder="e.g. lead" />
                </label>
                <label className="field-label">Request ID
                  <input value={auditRequest} onChange={(event) => setAuditRequest(event.target.value)} className="input max-w-40" placeholder="Request ID" />
                </label>
                <button onClick={() => void refreshAudit()} className="soft-button">Apply</button>
                <button onClick={() => void resetAuditFilters()} className="soft-button">Reset</button>
              </div>
            </div>
            <p className="mt-3 text-xs text-slate-500">
              {audit.length === 0 ? "No entries loaded yet." : `${audit.length}${audit.length === 500 ? "+" : ""} entr${audit.length === 1 ? "y" : "ies"} shown, newest first. Scroll the table to browse.`}
            </p>
          </div>
          <AuditTable entries={audit} />
        </section>
      )}

      {userModal && (
        <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 grid place-items-center bg-slate-950/40 p-4">
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-surface p-6 shadow-2xl">
            <div className="mb-5 flex justify-between">
              <div>
                <p className="text-sm font-medium text-indigo-600">Account administration</p>
                <h2 className="text-xl font-bold">{userModal.kind === "create" ? "Create user" : userModal.kind === "edit" ? `Edit ${userModal.user.full_name}` : `Sessions · ${userModal.user.full_name}`}</h2>
              </div>
              <button onClick={() => setUserModal(null)} className="text-xl text-slate-400" aria-label="Close dialog">×</button>
            </div>
            {userModal.kind === "create" && (
              <form onSubmit={createUser} className="grid gap-3 sm:grid-cols-2">
                <label className="field-label">Full name
                  <input name="full_name" className="input" placeholder="Full name, e.g. Ada Lovelace" required />
                </label>
                <label className="field-label">Work email
                  <input name="email" type="email" className="input" placeholder="Work email, e.g. agent@company.com" required />
                </label>
                <label className="field-label">Temporary password
                  <input name="password" type="password" minLength={12} className="input" placeholder="Temporary password (12+ characters)" required />
                </label>
                <label className="field-label">Role
                  <select name="role" className="input bg-surface" defaultValue="sales_representative">
                    {ROLES.map((role) => <option key={role.value} value={role.value}>{role.label}</option>)}
                  </select>
                </label>
                <label className="field-label">Team
                  <select name="team_id" className="input bg-surface"><option value="">No team</option>{teams.map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}</select>
                </label>
                <label className="field-label">Manager
                  <select name="manager_id" className="input bg-surface"><option value="">No manager</option>{users.filter((user) => user.is_active).map((user) => <option key={user.id} value={user.id}>{user.full_name}</option>)}</select>
                </label>
                <label className="field-label">Territory
                  <select name="territory_id" className="input bg-surface"><option value="">No territory</option>{territories.map((territory) => <option key={territory.id} value={territory.id}>{territory.name}</option>)}</select>
                </label>
                <label className="field-label">Job title
                  <input name="job_title" className="input" placeholder="Job title" />
                </label>
                <label className="field-label">Phone
                  <input name="phone" className="input" placeholder="Phone" />
                </label>
                <label className="field-label">Employee ID
                  <input name="employee_id" className="input" placeholder="Employee ID (auto) e.g. AGT-2026-00001" />
                </label>
                <label className="field-label">Hire date
                  <input name="hire_date" type="date" className="input" />
                </label>
                <button className="primary-button sm:col-span-2">Create user</button>
              </form>
            )}
            {userModal.kind === "edit" && (
              <form onSubmit={(event) => void updateUser(event, userModal.user)} className="grid gap-3 sm:grid-cols-2">
                <label className="field-label">Full name
                  <input name="full_name" className="input" defaultValue={userModal.user.full_name} placeholder="Full name, e.g. Ada Lovelace" required />
                </label>
                <label className="field-label">Role
                  <select name="role" className="input bg-surface" defaultValue={userModal.user.role}>
                    {ROLES.map((role) => <option key={role.value} value={role.value}>{role.label}</option>)}
                  </select>
                </label>
                <label className="field-label">Team
                  <select name="team_id" className="input bg-surface" defaultValue={userModal.user.team_id ?? ""}><option value="">No team</option>{teams.map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}</select>
                </label>
                <label className="field-label">Manager
                  <select name="manager_id" className="input bg-surface" defaultValue={userModal.user.manager_id ?? ""}><option value="">No manager</option>{users.filter((user) => user.is_active && user.id !== userModal.user.id).map((user) => <option key={user.id} value={user.id}>{user.full_name}</option>)}</select>
                </label>
                <label className="field-label">Territory
                  <select name="territory_id" className="input bg-surface" defaultValue={userModal.user.territory_id ?? ""}><option value="">No territory</option>{territories.map((territory) => <option key={territory.id} value={territory.id}>{territory.name}</option>)}</select>
                </label>
                <label className="field-label">Job title
                  <input name="job_title" className="input" defaultValue={userModal.user.job_title ?? ""} placeholder="Job title" />
                </label>
                <label className="field-label">Phone
                  <input name="phone" className="input" defaultValue={userModal.user.phone ?? ""} placeholder="Phone" />
                </label>
                <label className="field-label">Employee ID
                  <input name="employee_id" className="input" defaultValue={userModal.user.employee_id ?? ""} placeholder="Employee ID" />
                </label>
                <label className="field-label">Hire date
                  <input name="hire_date" type="date" className="input" defaultValue={userModal.user.hire_date ?? ""} />
                </label>
                <button className="primary-button sm:col-span-2">Save changes</button>
              </form>
            )}
            {userModal.kind === "sessions" && (
              <div className="space-y-2">
                {sessions.length === 0 && <p className="rounded-xl bg-slate-50 p-6 text-center text-sm text-slate-500">No sessions recorded.</p>}
                {sessions.map((session) => (
                  <div key={session.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 px-4 py-3 text-sm">
                    <div>
                      <p className="font-medium">{session.user_agent ?? "Unknown device"}</p>
                      <p className="text-xs text-slate-500">{session.ip_address ?? "No IP"} · signed in {formatDate(session.created_at, true)} · expires {formatDate(session.expires_at, true)}</p>
                    </div>
                    {session.revoked_at ? (
                      <span className="text-xs font-semibold text-slate-400">Revoked</span>
                    ) : (
                      <button onClick={() => void revokeSession(session)} className="text-xs font-semibold text-rose-600">Revoke</button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: number | string; tone: string }) {
  return (
    <article className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
      <div className={`mb-4 h-1.5 w-10 rounded-full ${tone}`} />
      <p className="text-sm text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-bold">{value}</p>
    </article>
  );
}

function formatUptime(seconds: number): string {
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  if (days > 0) return `${days}d ${hours}h`;
  if (hours > 0) return `${hours}h ${minutes}m`;
  return `${minutes}m`;
}

function MonitorRow({ label, value, alert = false }: { label: string; value: number; alert?: boolean }) {
  return (
    <div className={`flex items-center justify-between rounded-xl border px-3 py-2 text-sm ${alert ? "border-amber-200 bg-amber-50" : "border-slate-100 bg-slate-50"}`}>
      <span className={alert ? "font-medium text-amber-900" : "text-slate-600"}>{label}</span>
      <span className={`font-semibold ${alert ? "text-amber-900" : "text-slate-800"}`}>{value}</span>
    </div>
  );
}

function AuditTable({ entries }: { entries: Audit[] }) {
  return (
    <div className="max-h-[30rem] overflow-auto">
      <table className="w-full min-w-[820px] text-left text-sm">
        <thead className="sticky top-0 z-10 bg-slate-50 text-xs uppercase tracking-wide text-slate-400 shadow-[0_1px_0_0_rgb(226,232,240)]">
          <tr><th className="px-5 py-3">When</th><th className="px-5 py-3">Actor</th><th className="px-5 py-3">Employee ID</th><th className="px-5 py-3">Action</th><th className="px-5 py-3">Entity</th><th className="px-5 py-3">Details</th><th className="px-5 py-3">Request ID</th><th className="px-5 py-3">IP</th><th className="px-5 py-3">Result</th></tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {entries.map((entry) => (
            <tr key={entry.id}>
              <td className="px-5 py-3 text-slate-500">{formatDate(entry.created_at, true)}</td>
              <td className="px-5 py-3 text-slate-700">{entry.actor_name ?? "System"}</td>
              <td className="px-5 py-3 font-mono text-xs text-slate-500">{entry.actor_employee_id ?? "—"}</td>
              <td className="px-5 py-3 font-medium">{entry.action}</td>
              <td className="px-5 py-3 text-slate-500">{entry.entity_type}{entry.entity_id ? `#${entry.entity_id}` : ""}</td>
              <td className="max-w-xs truncate px-5 py-3 text-xs text-slate-500" title={entry.details ? JSON.stringify(entry.details) : ""}>{entry.details ? JSON.stringify(entry.details) : "—"}</td>
              <td className="px-5 py-3 font-mono text-xs text-slate-400">{entry.request_id ?? "—"}</td>
              <td className="px-5 py-3 text-slate-500">{entry.ip_address ?? "—"}</td>
              <td className="px-5 py-3"><span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${entry.success ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-700"}`}>{entry.success ? "Success" : "Failed"}</span></td>
            </tr>
          ))}
          {entries.length === 0 && <tr><td colSpan={9} className="px-5 py-10 text-center text-slate-500">No audit entries match this filter.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}
