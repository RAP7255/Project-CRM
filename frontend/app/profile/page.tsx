"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useState } from "react";

import { apiFetch, authToken, clearToken, formatDate, initials } from "@/lib/api";
import { useFeedback } from "@/components/ui/feedback";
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

export default function ProfilePage() {
  const router = useRouter();
  const { confirm, toast } = useFeedback();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [sessions, setSessions] = useState<Session[]>([]);
  const [message, setMessage] = useState("Loading your profile…");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const [working, setWorking] = useState(false);

  const load = useCallback(async (quiet = false) => {
    if (!authToken()) {
      setMessage("Sign in to manage your profile.");
      return;
    }
    try {
      const [me, sessionList] = await Promise.all([
        apiFetch<Profile>("/auth/me"),
        apiFetch<Session[]>("/auth/sessions"),
      ]);
      setProfile(me);
      setSessions(sessionList);
      if (!quiet) setMessage("");
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not load your profile.");
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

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

  if (message) {
    return (
      <div className="p-5 md:p-8">
        <div className="rounded-2xl border border-slate-200 bg-surface p-10 text-center text-slate-500">{message}</div>
      </div>
    );
  }

  if (!profile) return null;
  const isSuperadmin = profile.role === "it_admin";

  return (
    <div className="p-5 md:p-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div className="flex items-center gap-4">
          <span className="grid h-14 w-14 place-items-center rounded-2xl bg-indigo-100 text-lg font-bold text-indigo-700">
            {initials(profile.full_name)}
          </span>
          <div>
            <p className="text-sm font-medium text-indigo-600">My profile</p>
            <h1 className="text-3xl font-bold tracking-tight">{profile.full_name}</h1>
            <p className="mt-1 text-sm text-slate-500">
              {profile.role_label ?? profile.role}
              {profile.employee_id ? ` · ${profile.employee_id}` : ""}
              {profile.last_login_at ? ` · Last sign-in ${formatDate(profile.last_login_at, true)}` : ""}
            </p>
          </div>
        </div>
        <div className="flex gap-2">
          <Link href="/today" className="soft-button">Today</Link>
          <Link href="/" className="soft-button">Leads</Link>
        </div>
      </header>

      {error && <p className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}
      {saved && <p className="mb-5 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{saved}</p>}

      <div className="grid gap-6 xl:grid-cols-2">
        {isSuperadmin && <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm md:p-6">
          <h2 className="text-lg font-semibold">Your details</h2>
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
        </section>}

        <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm md:p-6">
          <h2 className="text-lg font-semibold">Change password</h2>
          <p className="mt-1 text-sm text-slate-500">Changing your password signs out every device, including this one.</p>
          <form onSubmit={changePassword} className="mt-5 space-y-4">
            <label className="field-label">Current password
              <input name="current_password" type="password" autoComplete="current-password" minLength={8} className="input" placeholder="Current password" required />
            </label>
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="field-label">New password
                <input name="new_password" type="password" autoComplete="new-password" minLength={8} className="input" placeholder="New password (8+ characters)" required />
              </label>
              <label className="field-label">Confirm new password
                <input name="confirm_password" type="password" autoComplete="new-password" minLength={8} className="input" placeholder="Repeat the new password" required />
              </label>
            </div>
            <button className="primary-button" disabled={working}>{working ? "Updating…" : "Change password"}</button>
          </form>
        </section>
      </div>

      <section className="mt-6 overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 p-5">
          <div>
            <h2 className="font-semibold">Active sessions</h2>
            <p className="mt-1 text-sm text-slate-500">Devices currently signed in to your account.</p>
          </div>
          <button onClick={() => void revokeOthers()} className="soft-button">Sign out other devices</button>
        </div>
        <div className="divide-y divide-slate-100">
          {sessions.filter((session) => !session.revoked_at).map((session) => (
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
          {sessions.filter((session) => !session.revoked_at).length === 0 && (
            <p className="px-5 py-8 text-center text-sm text-slate-500">No active sessions.</p>
          )}
        </div>
      </section>
    </div>
  );
}
