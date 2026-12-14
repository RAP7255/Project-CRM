"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";

import ThemeToggle from "@/components/theme-toggle";
import { useFeedback } from "@/components/ui/feedback";
import { apiFetch, authToken, clearToken, formatDate, initials } from "@/lib/api";
import { passwordChangeSchema, profileFormSchema, validateOrReport } from "@/lib/validation";

type Profile = {
  id: number;
  email: string;
  full_name: string;
  role: string;
  role_label?: string | null;
  job_title: string | null;
  phone: string | null;
  employee_id: string | null;
  team_id: number | null;
  last_login_at: string | null;
};

type Session = {
  id: number;
  user_agent: string | null;
  ip_address: string | null;
  created_at: string;
  last_used_at: string;
  expires_at: string;
  revoked_at: string | null;
};

type Preference = { event: string; channel: "in_app" | "email"; enabled: boolean; label: string | null };

type MailAccount = {
  id: number;
  email_address: string;
  display_name: string | null;
  smtp_host: string;
  smtp_port: number;
  smtp_username: string | null;
  has_password: boolean;
  use_tls: boolean;
  use_ssl: boolean;
  is_verified: boolean;
  last_verified_at: string | null;
  updated_at: string;
};

type MailResult = { delivered: boolean; detail: string };

export type SettingsTab = "profile" | "notifications" | "email" | "security";

const CHANNELS: { key: Preference["channel"]; label: string; hint: string }[] = [
  { key: "in_app", label: "In-app", hint: "Bell and notification centre" },
  { key: "email", label: "Email", hint: "Sent to your account email; requires a workspace provider or mailbox" },
];

const TABS: { key: SettingsTab; label: string }[] = [
  { key: "profile", label: "Profile" },
  { key: "notifications", label: "Notifications" },
  { key: "email", label: "Email" },
  { key: "security", label: "Security" },
];

export default function SettingsClient({ initialTab }: { initialTab: SettingsTab }) {
  const router = useRouter();
  const { confirm, toast } = useFeedback();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [sessions, setSessions] = useState<Session[]>([]);
  const [preferences, setPreferences] = useState<Preference[]>([]);
  const [mailAccount, setMailAccount] = useState<MailAccount | null>(null);
  const [tab, setTab] = useState<SettingsTab>(initialTab);
  const [loadError, setLoadError] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const [working, setWorking] = useState(false);
  const [savingPrefs, setSavingPrefs] = useState(false);
  const [prefError, setPrefError] = useState("");
  const [mailBusy, setMailBusy] = useState(false);
  const [mailError, setMailError] = useState("");

  const load = useCallback(async (quiet = false) => {
    if (!authToken()) {
      setLoading(false);
      setLoadError("Sign in to manage your settings.");
      return;
    }
    try {
      const me = await apiFetch<Profile>("/auth/me");
      setProfile(me);
      const [sessionResult, prefResult, mailResult] = await Promise.allSettled([
        apiFetch<Session[]>("/auth/sessions"),
        me.role === "it_admin"
          ? Promise.resolve([] as Preference[])
          : apiFetch<Preference[]>("/notifications/preferences"),
        apiFetch<MailAccount | null>("/auth/mail-account"),
      ]);
      if (sessionResult.status === "fulfilled") {
        setSessions(sessionResult.value);
      }
      if (prefResult.status === "fulfilled") {
        setPreferences(prefResult.value);
        setPrefError("");
      } else {
        setPrefError(prefResult.reason instanceof Error ? prefResult.reason.message : "Could not load notification settings.");
      }
      if (mailResult.status === "fulfilled") {
        setMailAccount(mailResult.value);
        setMailError("");
      } else {
        setMailError(mailResult.reason instanceof Error ? mailResult.reason.message : "Could not load your mail account.");
      }
      if (!quiet) setLoadError("");
    } catch (reason) {
      setLoadError(reason instanceof Error ? reason.message : "Could not load your settings.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const isSuperadmin = profile?.role === "it_admin";
  const activeTab: SettingsTab = isSuperadmin && tab === "notifications" ? "profile" : tab;

  const events = useMemo(() => {
    const map = new Map<string, { label: string; channels: Record<string, boolean> }>();
    for (const item of preferences) {
      const current = map.get(item.event) ?? { label: item.label ?? item.event.replaceAll(".", " "), channels: {} };
      current.channels[item.channel] = item.enabled;
      map.set(item.event, current);
    }
    return [...map.entries()].map(([event, value]) => ({ event, ...value }));
  }, [preferences]);

  function selectTab(next: SettingsTab) {
    setTab(next);
    setError("");
    setSaved("");
    const url = next === "profile" ? "/settings" : `/settings?tab=${next}`;
    window.history.replaceState(null, "", url);
  }

  async function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSaved("");
    const form = new FormData(event.currentTarget);
    const check = validateOrReport(profileFormSchema, {
      full_name: String(form.get("full_name") ?? ""),
      phone: String(form.get("phone") ?? ""),
      job_title: String(form.get("job_title") ?? ""),
    });
    if (!check.ok) {
      setError(check.error);
      return;
    }
    setWorking(true);
    try {
      const updated = await apiFetch<Profile>("/auth/me", {
        method: "PATCH",
        body: JSON.stringify({
          full_name: check.data.full_name,
          phone: check.data.phone || null,
          job_title: check.data.job_title || null,
        }),
      });
      setProfile(updated);
      setSaved("Profile updated.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save your profile.");
    } finally {
      setWorking(false);
    }
  }

  async function changePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSaved("");
    const form = new FormData(event.currentTarget);
    const check = validateOrReport(passwordChangeSchema, {
      current_password: String(form.get("current_password") ?? ""),
      new_password: String(form.get("new_password") ?? ""),
      confirm_password: String(form.get("confirm_password") ?? ""),
    });
    if (!check.ok) {
      setError(check.error);
      return;
    }
    setWorking(true);
    try {
      await apiFetch("/auth/change-password", {
        method: "POST",
        body: JSON.stringify({
          current_password: check.data.current_password,
          new_password: check.data.new_password,
        }),
      });
      clearToken();
      setSaved("Password changed. All sessions were signed out. Taking you to sign in…");
      window.setTimeout(() => router.replace("/login"), 1600);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not change your password.");
      setWorking(false);
    }
  }

  function toggle(event: string, channel: Preference["channel"]) {
    setSaved("");
    setPreferences((current) => current.map((item) => (
      item.event === event && item.channel === channel ? { ...item, enabled: !item.enabled } : item
    )));
  }

  async function savePreferences() {
    setSavingPrefs(true);
    setPrefError("");
    setSaved("");
    try {
      const result = await apiFetch<Preference[]>("/notifications/preferences", {
        method: "PUT",
        body: JSON.stringify(preferences.map(({ event, channel, enabled }) => ({ event, channel, enabled }))),
      });
      setPreferences(result);
      setSaved("Notification settings saved.");
    } catch (reason) {
      setPrefError(reason instanceof Error ? reason.message : "Could not save notification settings.");
    } finally {
      setSavingPrefs(false);
    }
  }

  async function saveMailAccount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSaved("");
    setMailError("");
    const form = new FormData(event.currentTarget);
    const emailAddress = String(form.get("email_address") ?? "").trim();
    const smtpHost = String(form.get("smtp_host") ?? "").trim();
    const port = Number(form.get("smtp_port"));
    const security = String(form.get("security") ?? "tls");
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(emailAddress)) {
      setMailError("Enter a valid from address, for example you@company.com.");
      return;
    }
    if (!smtpHost) {
      setMailError("Enter the SMTP server host.");
      return;
    }
    if (!Number.isInteger(port) || port < 1 || port > 65535) {
      setMailError("Enter a valid SMTP port between 1 and 65535.");
      return;
    }
    const password = String(form.get("smtp_password") ?? "");
    setMailBusy(true);
    try {
      const account = await apiFetch<MailAccount>("/auth/mail-account", {
        method: "PUT",
        body: JSON.stringify({
          email_address: emailAddress,
          display_name: String(form.get("display_name") ?? "").trim() || null,
          smtp_host: smtpHost,
          smtp_port: port,
          smtp_username: String(form.get("smtp_username") ?? "").trim() || null,
          smtp_password: password || null,
          use_tls: security === "tls",
          use_ssl: security === "ssl",
        }),
      });
      setMailAccount(account);
      setSaved("Mail account saved. Send a test email to verify it.");
    } catch (reason) {
      setMailError(reason instanceof Error ? reason.message : "Could not save your mail account.");
    } finally {
      setMailBusy(false);
    }
  }

  async function testMailAccount() {
    setMailError("");
    setSaved("");
    setMailBusy(true);
    try {
      const result = await apiFetch<MailResult>("/auth/mail-account/test", { method: "POST" });
      if (result.delivered) {
        setSaved(`Test email sent to ${mailAccount?.email_address ?? "your mailbox"}.`);
        toast({ title: "Test email sent", tone: "success" });
        const refreshed = await apiFetch<MailAccount | null>("/auth/mail-account");
        setMailAccount(refreshed);
      } else {
        setMailError(result.detail);
        toast({ title: "Test email failed", description: result.detail, tone: "danger" });
      }
    } catch (reason) {
      const detail = reason instanceof Error ? reason.message : "Could not send a test email.";
      setMailError(detail);
      toast({ title: "Test email failed", description: detail, tone: "danger" });
    } finally {
      setMailBusy(false);
    }
  }

  async function removeMailAccount() {
    const approved = await confirm({
      title: "Remove your mail account?",
      description: "Invitations and welcome emails will fall back to the workspace email provider, if one is configured.",
      confirmLabel: "Remove mail account",
      tone: "danger",
    });
    if (!approved) return;
    setMailBusy(true);
    setMailError("");
    setSaved("");
    try {
      await apiFetch("/auth/mail-account", { method: "DELETE" });
      setMailAccount(null);
      setSaved("Mail account removed.");
      toast({ title: "Mail account removed", tone: "success" });
    } catch (reason) {
      setMailError(reason instanceof Error ? reason.message : "Could not remove your mail account.");
    } finally {
      setMailBusy(false);
    }
  }

  async function revoke(session: Session) {
    setError("");
    const approved = await confirm({
      title: "Sign out this device?",
      description: `${session.user_agent ?? "Unknown device"} will need to sign in again. Other devices stay connected.`,
      confirmLabel: "Sign out device",
      tone: "danger",
    });
    if (!approved) return;
    try {
      await apiFetch(`/auth/sessions/${session.id}/revoke`, { method: "POST" });
      await load(true);
      setSaved("That device was signed out.");
      toast({ title: "Device signed out", tone: "success" });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not revoke that session.");
    }
  }

  async function revokeOthers() {
    setError("");
    const approved = await confirm({
      title: "Sign out every other device?",
      description: "All other browsers and phones will be signed out. This device stays connected.",
      confirmLabel: "Sign out others",
      tone: "danger",
    });
    if (!approved) return;
    try {
      const result = await apiFetch<{ revoked: number }>("/auth/sessions/revoke-others", { method: "POST" });
      await load(true);
      setSaved(result.revoked ? `${result.revoked} other session${result.revoked === 1 ? "" : "s"} signed out.` : "No other active sessions.");
      toast({
        title: result.revoked ? `${result.revoked} session${result.revoked === 1 ? "" : "s"} signed out` : "No other sessions",
        tone: result.revoked ? "success" : "info",
      });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not sign out the other sessions.");
    }
  }

  if (loading) {
    return (
      <div className="p-5 md:p-8">
        <div className="rounded-2xl border border-slate-200 bg-surface p-10 text-center text-slate-500">Loading your settings…</div>
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="p-5 md:p-8">
        <div className="rounded-2xl border border-slate-200 bg-surface p-10 text-center text-slate-500">{loadError}</div>
      </div>
    );
  }

  if (!profile) return null;
  const activeSessions = sessions.filter((session) => !session.revoked_at);
  const visibleTabs = TABS.filter((item) => item.key !== "notifications" || !isSuperadmin);

  return (
    <div className="p-5 md:p-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div className="flex items-center gap-4">
          <span className="grid h-14 w-14 place-items-center rounded-2xl bg-indigo-100 text-lg font-bold text-indigo-700">
            {initials(profile.full_name)}
          </span>
          <div>
            <p className="text-sm font-medium text-indigo-600">Account</p>
            <h1 className="text-3xl font-bold tracking-tight">Settings</h1>
            <p className="mt-1 text-sm text-slate-500">
              {profile.full_name} · {profile.role_label ?? profile.role}
              {profile.employee_id ? ` · ${profile.employee_id}` : ""}
            </p>
          </div>
        </div>
        <nav className="flex gap-2">
          <Link href="/dashboard" className="soft-button">Dashboard</Link>
          {!isSuperadmin && <Link href="/today" className="soft-button">Today</Link>}
        </nav>
      </header>

      <div role="tablist" aria-label="Settings sections" className="mb-6 flex flex-wrap gap-1 rounded-2xl border border-slate-200 bg-surface p-1.5 shadow-sm">
        {visibleTabs.map((item) => (
          <button
            key={item.key}
            type="button"
            role="tab"
            id={`settings-tab-${item.key}`}
            aria-selected={activeTab === item.key}
            aria-controls={`settings-panel-${item.key}`}
            onClick={() => selectTab(item.key)}
            className={`rounded-xl px-4 py-2 text-sm font-medium transition ${
              activeTab === item.key ? "bg-indigo-600 text-white shadow-sm" : "text-slate-600 hover:bg-slate-50"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      {error && <p className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}
      {saved && <p className="mb-5 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{saved}</p>}

      {activeTab === "profile" && (
        <div role="tabpanel" id="settings-panel-profile" aria-labelledby="settings-tab-profile" className="grid gap-6 xl:grid-cols-2">
          <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm md:p-6">
            <h2 className="text-lg font-semibold">Your details</h2>
            {isSuperadmin ? (
              <>
                <p className="mt-1 text-sm text-slate-500">Email, role, and employee ID are managed by your Superadmin.</p>
                <form onSubmit={saveProfile} className="mt-5 space-y-4">
                  <div className="grid gap-4 sm:grid-cols-2">
                    <label className="field-label">Full name
                      <input name="full_name" className="input" defaultValue={profile.full_name} placeholder="Full name, e.g. Ada Lovelace" required />
                    </label>
                    <label className="field-label">Job title
                      <input name="job_title" className="input" defaultValue={profile.job_title ?? ""} placeholder="Job title, e.g. Account Executive" />
                    </label>
                  </div>
                  <label className="field-label">Phone
                    <input name="phone" className="input" defaultValue={profile.phone ?? ""} placeholder="Phone number" />
                  </label>
                  <div className="grid gap-4 sm:grid-cols-2">
                    <label className="field-label">Work email
                      <input className="input bg-slate-50" value={profile.email} readOnly />
                    </label>
                    <label className="field-label">Employee ID
                      <input className="input bg-slate-50" value={profile.employee_id ?? "—"} readOnly />
                    </label>
                  </div>
                  <button className="primary-button" disabled={working}>{working ? "Saving…" : "Save details"}</button>
                </form>
              </>
            ) : (
              <>
                <p className="mt-1 text-sm text-slate-500">Your name, email, and account details are managed by your Superadmin.</p>
                <dl className="mt-5 grid gap-4 sm:grid-cols-2">
                  {[
                    ["Full name", profile.full_name],
                    ["Email", profile.email],
                    ["Role", profile.role_label ?? profile.role],
                    ["Employee ID", profile.employee_id ?? "—"],
                    ["Job title", profile.job_title ?? "—"],
                    ["Phone", profile.phone ?? "—"],
                  ].map(([label, value]) => (
                    <div key={label}>
                      <dt className="text-xs font-semibold uppercase tracking-wide text-slate-400">{label}</dt>
                      <dd className="mt-1 truncate text-sm font-medium">{value}</dd>
                    </div>
                  ))}
                </dl>
              </>
            )}
          </section>

          <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm md:p-6">
            <h2 className="text-lg font-semibold">Appearance</h2>
            <p className="mt-1 text-sm text-slate-500">Choose the theme used across the workspace. The choice is saved on this device.</p>
            <div className="mt-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-100 bg-app p-4">
              <div>
                <p className="text-sm font-medium">Theme</p>
                <p className="text-xs text-slate-500">Light or dark, including every table and chart.</p>
              </div>
              <ThemeToggle />
            </div>
            {profile.last_login_at && (
              <p className="mt-4 text-xs text-slate-400">Last sign-in {formatDate(profile.last_login_at, true)}</p>
            )}
          </section>
        </div>
      )}

      {activeTab === "notifications" && (
        <div role="tabpanel" id="settings-panel-notifications" aria-labelledby="settings-tab-notifications">
          {prefError && <p className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{prefError}</p>}
          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
            <div className="border-b border-slate-100 p-5">
              <h2 className="font-semibold">Alerts</h2>
              <p className="mt-1 text-sm text-slate-500">Choose which alerts reach you in the bell and which can be emailed. Alerts stay scoped to your own records and team.</p>
              <p className="mt-2 text-xs text-slate-400">
                {mailAccount
                  ? mailAccount.is_verified
                    ? `Email alerts are sent from your verified mailbox, ${mailAccount.email_address}.`
                    : `Email alerts will use your saved mailbox, ${mailAccount.email_address}. Send a test email from the Email tab to verify it.`
                  : "Email alerts need your own mailbox on the Email tab, or a workspace mail server configured by your Superadmin."}
              </p>
            </div>
            <div className="divide-y divide-slate-100">
              {events.map((item) => (
                <div key={item.event} className="flex flex-wrap items-center justify-between gap-4 px-5 py-4">
                  <div>
                    <p className="font-medium capitalize">{item.label}</p>
                    <p className="text-xs text-slate-500">{item.event}</p>
                  </div>
                  <div className="flex flex-wrap gap-5">
                    {CHANNELS.map((channel) => (
                      <label key={channel.key} className="flex items-center gap-2 text-sm">
                        <input
                          type="checkbox"
                          checked={Boolean(item.channels[channel.key])}
                          onChange={() => toggle(item.event, channel.key)}
                          className="h-4 w-4 accent-emerald-600"
                        />
                        <span>
                          <span className="font-medium">{channel.label}</span>
                          <span className="block text-[11px] text-slate-400">{channel.hint}</span>
                        </span>
                      </label>
                    ))}
                  </div>
                </div>
              ))}
              {events.length === 0 && <p className="p-8 text-center text-sm text-slate-500">No notification events are available.</p>}
            </div>
            <div className="flex justify-end border-t border-slate-100 p-5">
              <button onClick={() => void savePreferences()} className="primary-button" disabled={savingPrefs}>
                {savingPrefs ? "Saving…" : "Save settings"}
              </button>
            </div>
          </section>
        </div>
      )}

      {activeTab === "email" && (
        <div role="tabpanel" id="settings-panel-email" aria-labelledby="settings-tab-email" className="grid gap-6 xl:grid-cols-[1.3fr_1fr]">
          <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm md:p-6">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold">Your mail account</h2>
                <p className="mt-1 text-sm text-slate-500">
                  Invitations and account emails try this mailbox first. If it is not set, the workspace email provider is used.
                </p>
              </div>
              <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${mailAccount?.is_verified ? "bg-emerald-50 text-emerald-700" : mailAccount ? "bg-amber-50 text-amber-700" : "bg-slate-100 text-slate-500"}`}>
                {mailAccount?.is_verified ? "Verified" : mailAccount ? "Not verified" : "Not configured"}
              </span>
            </div>

            {mailError && <p className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{mailError}</p>}

            <form key={mailAccount?.updated_at ?? "new"} onSubmit={saveMailAccount} className="mt-5 space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="field-label">From address
                  <input name="email_address" type="email" className="input" defaultValue={mailAccount?.email_address ?? profile.email} placeholder="you@company.com" required />
                </label>
                <label className="field-label">Display name
                  <input name="display_name" className="input" defaultValue={mailAccount?.display_name ?? profile.full_name} placeholder="Name shown to recipients" />
                </label>
              </div>
              <div className="grid gap-4 sm:grid-cols-[2fr_1fr]">
                <label className="field-label">SMTP host
                  <input name="smtp_host" className="input" defaultValue={mailAccount?.smtp_host ?? ""} placeholder="smtp.company.com" required />
                </label>
                <label className="field-label">Port
                  <input name="smtp_port" type="number" min={1} max={65535} className="input" defaultValue={mailAccount?.smtp_port ?? 587} required />
                </label>
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="field-label">Username
                  <input name="smtp_username" className="input" defaultValue={mailAccount?.smtp_username ?? ""} placeholder="Usually your email address" autoComplete="off" />
                </label>
                <label className="field-label">Password
                  <input name="smtp_password" type="password" className="input" placeholder={mailAccount?.has_password ? "Leave blank to keep the saved password" : "Mailbox or app password"} autoComplete="new-password" />
                </label>
              </div>
              <label className="field-label">Encryption
                <select name="security" className="input bg-surface" defaultValue={!mailAccount ? "tls" : mailAccount.use_ssl ? "ssl" : mailAccount.use_tls ? "tls" : "none"}>
                  <option value="tls">STARTTLS (recommended, usually port 587)</option>
                  <option value="ssl">SSL / implicit TLS (usually port 465)</option>
                  <option value="none">None (trusted internal relay only)</option>
                </select>
              </label>
              <div className="flex flex-wrap items-center gap-3">
                <button className="primary-button" disabled={mailBusy}>{mailBusy ? "Saving…" : "Save mail account"}</button>
                {mailAccount?.last_verified_at && (
                  <p className="text-xs text-slate-400">Last verified {formatDate(mailAccount.last_verified_at, true)}</p>
                )}
              </div>
            </form>
          </section>

          <div className="space-y-6">
            <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm md:p-6">
              <h2 className="font-semibold">Verify delivery</h2>
              <p className="mt-1 text-sm text-slate-500">Send a test message to your own address before inviting teammates.</p>
              <button onClick={() => void testMailAccount()} className="soft-button mt-4" disabled={!mailAccount || mailBusy}>
                {mailBusy ? "Working…" : "Send test email"}
              </button>
              {!mailAccount && <p className="mt-3 text-xs text-slate-400">Save the account first.</p>}
            </section>

            <section className="rounded-2xl border border-rose-200 bg-rose-50/40 p-5 shadow-sm md:p-6">
              <h2 className="font-semibold text-rose-800">Remove mail account</h2>
              <p className="mt-1 text-sm text-rose-700">
                Email falls back to the workspace SMTP relay. Your CRM account and password are not affected.
              </p>
              <button onClick={() => void removeMailAccount()} className="mt-4 rounded-xl border border-rose-300 bg-surface px-4 py-2 text-sm font-semibold text-rose-700 hover:bg-rose-50" disabled={!mailAccount || mailBusy}>
                Remove mail account
              </button>
            </section>
          </div>
        </div>
      )}

      {activeTab === "security" && (
        <div role="tabpanel" id="settings-panel-security" aria-labelledby="settings-tab-security" className="grid gap-6">
          <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm md:p-6">
            <h2 className="text-lg font-semibold">Change password</h2>
            <p className="mt-1 text-sm text-slate-500">Use 12+ characters with at least three of: uppercase, lowercase, numbers, symbols. Changing your password signs out every device, including this one.</p>
            <form onSubmit={changePassword} className="mt-5 space-y-4">
              <label className="field-label">Current password
                <input name="current_password" type="password" autoComplete="current-password" minLength={8} className="input" placeholder="Current password" required />
              </label>
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="field-label">New password
                  <input name="new_password" type="password" autoComplete="new-password" minLength={12} className="input" placeholder="New password (12+ characters)" required />
                </label>
                <label className="field-label">Confirm new password
                  <input name="confirm_password" type="password" autoComplete="new-password" minLength={8} className="input" placeholder="Repeat the new password" required />
                </label>
              </div>
              <button className="primary-button" disabled={working}>{working ? "Updating…" : "Change password"}</button>
            </form>
          </section>

          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 p-5">
              <div>
                <h2 className="font-semibold">Active sessions</h2>
                <p className="mt-1 text-sm text-slate-500">Devices currently signed in to your account.</p>
              </div>
              <button onClick={() => void revokeOthers()} className="soft-button">Sign out other devices</button>
            </div>
            <div className="divide-y divide-slate-100">
              {activeSessions.map((session) => (
                <div key={session.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
                  <div>
                    <p className="text-sm font-medium">{session.user_agent ?? "Unknown device"}</p>
                    <p className="text-xs text-slate-500">
                      {session.ip_address ?? "No IP"} · started {formatDate(session.created_at, true)} · last used {formatDate(session.last_used_at, true)}
                    </p>
                  </div>
                  <button onClick={() => void revoke(session)} className="text-xs font-semibold text-rose-600">Sign out</button>
                </div>
              ))}
              {activeSessions.length === 0 && (
                <p className="px-5 py-8 text-center text-sm text-slate-500">No active sessions.</p>
              )}
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
