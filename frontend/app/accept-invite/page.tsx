"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";

import { apiBase, saveSession } from "@/lib/api";
import { acceptInviteSchema, validateOrReport } from "@/lib/validation";

export default function AcceptInvitePage() {
  const router = useRouter();
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const value = new URLSearchParams(window.location.search).get("token") ?? "";
      setToken(value);
      if (!value) setError("This invitation link is missing its token. Ask your administrator for a new invitation.");
    }, 0);
    return () => window.clearTimeout(timer);
  }, []);

  async function accept(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setBusy(true);
    const form = new FormData(event.currentTarget);
    const check = validateOrReport(acceptInviteSchema, {
      password: String(form.get("password") ?? ""),
      confirm_password: String(form.get("confirm_password") ?? ""),
      full_name: String(form.get("full_name") ?? ""),
    });
    if (!check.ok) {
      setError(check.error);
      setBusy(false);
      return;
    }
    if (check.data.password !== check.data.confirm_password) {
      setError("Passwords do not match.");
      setBusy(false);
      return;
    }
    try {
      const response = await fetch(`${apiBase}/auth/accept-invite`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          token,
          password: check.data.password,
          full_name: check.data.full_name,
        }),
      });
      const result = (await response.json()) as { detail?: string; access_token?: string; refresh_token?: string };
      if (!response.ok || !result.access_token) throw new Error(result.detail ?? "Could not accept the invitation.");
      saveSession({ access_token: result.access_token, refresh_token: result.refresh_token });
      router.push("/dashboard");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not accept the invitation.");
      setBusy(false);
    }
  }

  return (
    <main className="grid min-h-screen place-items-center bg-slate-950 p-5 text-slate-900">
      <div className="w-full max-w-md rounded-3xl bg-surface p-7 shadow-2xl">
        <div className="mb-6 flex items-center gap-3">
          <span className="grid h-10 w-10 place-items-center rounded-xl bg-indigo-600 font-black text-white">C</span>
          <div>
            <p className="font-semibold">Clarity CRM</p>
            <p className="text-xs text-slate-500">Secure workspace invitation</p>
          </div>
        </div>
        <h1 className="text-2xl font-bold">Set up your account</h1>
        <p className="mt-2 text-sm text-slate-500">Choose a password to activate your invitation. The link expires automatically and can only be used once.</p>
        {error && <p className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}
        <form onSubmit={accept} className="mt-5 space-y-3">
          <label className="field-label">Full name (optional)
            <input name="full_name" className="input" placeholder="Full name, e.g. Ada Lovelace" />
          </label>
          <label className="field-label">Password
            <input name="password" type="password" minLength={8} className="input" placeholder="Password (8+ characters)" required />
          </label>
          <label className="field-label">Confirm password
            <input name="confirm_password" type="password" minLength={8} className="input" placeholder="Confirm password" required />
          </label>
          <button className="primary-button w-full" disabled={busy || !token}>{busy ? "Activating…" : "Activate account"}</button>
        </form>
        <p className="mt-4 text-center text-xs text-slate-500">
          Already activated? <Link href="/" className="font-medium text-indigo-600">Sign in</Link>
        </p>
      </div>
    </main>
  );
}
