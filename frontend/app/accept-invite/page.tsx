"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useRef, useState } from "react";

import BrandMark from "@/components/brand-mark";
import Icon from "@/components/ui/icons";
import { apiBase, saveSession } from "@/lib/api";
import { acceptInviteSchema, PASSWORD_HINT, validateOrReport } from "@/lib/validation";

type Invite = {
  email: string;
  full_name: string;
  role: string;
  role_label: string;
  expires_at: string;
};

type Status = "checking" | "ready" | "invalid";

export default function AcceptInvitePage() {
  const router = useRouter();
  const tokenRef = useRef("");
  const [invite, setInvite] = useState<Invite | null>(null);
  const [status, setStatus] = useState<Status>("checking");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    const value = new URLSearchParams(window.location.search).get("token")?.trim() ?? "";
    if (!value) {
      const timer = window.setTimeout(() => {
        if (!active) return;
        setStatus("invalid");
        setError("This link is missing its invitation token. Ask your administrator for a new invitation.");
      }, 0);
      return () => {
        active = false;
        window.clearTimeout(timer);
      };
    }
    tokenRef.current = value;
    fetch(`${apiBase}/auth/invite/validate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: value }),
    })
      .then(async (response) => {
        const result = (await response.json()) as Invite & { detail?: unknown };
        if (!response.ok) {
          throw new Error(typeof result.detail === "string" ? result.detail : "This invitation link is not valid.");
        }
        if (!active) return;
        setInvite(result);
        setStatus("ready");
      })
      .catch((reason: unknown) => {
        if (!active) return;
        setStatus("invalid");
        setError(reason instanceof Error ? reason.message : "This invitation link is not valid.");
      });
    return () => {
      active = false;
    };
  }, []);

  async function accept(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setBusy(true);
    const form = new FormData(event.currentTarget);
    const check = validateOrReport(acceptInviteSchema, {
      password: String(form.get("password") ?? ""),
      confirm_password: String(form.get("confirm_password") ?? ""),
      full_name: String(form.get("full_name") ?? "") || invite?.full_name || "",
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
          token: tokenRef.current,
          password: check.data.password,
          full_name: check.data.full_name,
        }),
      });
      const result = (await response.json()) as { detail?: unknown; access_token?: string; refresh_token?: string };
      if (!response.ok || !result.access_token) {
        throw new Error(typeof result.detail === "string" ? result.detail : "Could not accept the invitation.");
      }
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
          <BrandMark className="h-10 w-10" />
          <div>
            <p className="font-semibold">Clarity CRM</p>
            <p className="text-xs text-slate-500">Secure workspace invitation</p>
          </div>
        </div>

        {status === "checking" && (
          <div className="py-8 text-center">
            <h1 className="text-2xl font-bold">Checking your invitation…</h1>
            <p className="mt-2 text-sm text-slate-500">This only takes a moment.</p>
          </div>
        )}

        {status === "invalid" && (
          <div>
            <span className="grid h-11 w-11 place-items-center rounded-2xl bg-rose-50 text-rose-600">
              <Icon name="alert" className="h-5 w-5" />
            </span>
            <h1 className="mt-4 text-2xl font-bold">This invitation cannot be used</h1>
            <p className="mt-2 text-sm text-slate-500">
              {error || "This invitation link is invalid, expired, or has already been used."}
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link href="/login" className="primary-button">Go to sign in</Link>
              <Link href="/" className="soft-button">Back to home</Link>
            </div>
            <p className="mt-4 text-xs text-slate-400">
              Need access? Ask your Superadmin to send a fresh invitation.
            </p>
          </div>
        )}

        {status === "ready" && invite && (
          <div>
            <h1 className="text-2xl font-bold">Set up your account</h1>
            <p className="mt-2 text-sm text-slate-500">
              You were invited as <span className="font-medium text-slate-700">{invite.role_label}</span>. Choose a password to activate your account.
            </p>
            <div className="mt-4 rounded-xl border border-slate-200 bg-app px-4 py-3">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">Work email</p>
              <p className="mt-0.5 truncate text-sm font-medium">{invite.email}</p>
            </div>
            {error && <p className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}
            <form onSubmit={accept} className="mt-4 space-y-3">
              <label className="field-label">Full name
                <input name="full_name" className="input" defaultValue={invite.full_name} placeholder="Full name, e.g. Ada Lovelace" required />
              </label>
              <label className="field-label">Password
                <input name="password" type="password" minLength={12} className="input" placeholder="Password (12+ characters)" required />
              </label>
              <p className="-mt-1 text-xs text-slate-400">{PASSWORD_HINT}</p>
              <label className="field-label">Confirm password
                <input name="confirm_password" type="password" minLength={8} className="input" placeholder="Confirm password" required />
              </label>
              <button className="primary-button w-full" disabled={busy}>{busy ? "Activating…" : "Activate account"}</button>
            </form>
            <p className="mt-4 text-xs text-slate-400">
              This invitation expires on {new Date(invite.expires_at).toLocaleString("en-IN", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" })} and can only be used once.
            </p>
          </div>
        )}

        <p className="mt-4 text-center text-xs text-slate-500">
          Already activated? <Link href="/login" className="font-medium text-indigo-600">Sign in</Link>
        </p>
      </div>
    </main>
  );
}
