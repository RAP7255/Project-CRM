"use client";

import Link from "next/link";
import { FormEvent, useEffect, useRef, useState } from "react";

import BrandMark from "@/components/brand-mark";
import ThemeToggle from "@/components/theme-toggle";
import Icon from "@/components/ui/icons";
import { apiBase } from "@/lib/api";
import { passwordResetSchema, PASSWORD_HINT, validateOrReport } from "@/lib/validation";

type Status = "checking" | "ready" | "invalid" | "done";

export default function ResetPasswordPage() {
  const tokenRef = useRef("");
  const [status, setStatus] = useState<Status>("checking");
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    const value = new URLSearchParams(window.location.search).get("token")?.trim() ?? "";
    if (!value) {
      const timer = window.setTimeout(() => {
        if (!active) return;
        setStatus("invalid");
        setError("This link is missing its reset token. Request a new reset email.");
      }, 0);
      return () => {
        active = false;
        window.clearTimeout(timer);
      };
    }
    tokenRef.current = value;
    // Drop the one-time token from the address bar and browser history as soon
    // as it has been read, so it cannot leak through screenshots or later links.
    window.history.replaceState({}, "", window.location.pathname);
    fetch(`${apiBase}/auth/reset-password/validate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: value }),
    })
      .then(async (response) => {
        const result = (await response.json()) as { email?: string; detail?: unknown };
        if (!response.ok) {
          throw new Error(
            typeof result.detail === "string"
              ? result.detail
              : "This password reset link is invalid or has expired.",
          );
        }
        if (!active) return;
        setEmail(result.email ?? "");
        setStatus("ready");
      })
      .catch((reason: unknown) => {
        if (!active) return;
        setStatus("invalid");
        setError(
          reason instanceof Error ? reason.message : "This password reset link is invalid or has expired.",
        );
      });
    return () => {
      active = false;
    };
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    const form = new FormData(event.currentTarget);
    const check = validateOrReport(passwordResetSchema, {
      new_password: String(form.get("new_password") ?? ""),
      confirm_password: String(form.get("confirm_password") ?? ""),
    });
    if (!check.ok) {
      setError(check.error);
      return;
    }
    setBusy(true);
    try {
      const response = await fetch(`${apiBase}/auth/reset-password`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: tokenRef.current, ...check.data }),
      });
      if (!response.ok) {
        let detail = "Could not reset your password. Request a new reset email.";
        try {
          const result = (await response.json()) as { detail?: unknown };
          if (typeof result.detail === "string") detail = result.detail;
        } catch {
          // Non-JSON error: keep the friendly fallback.
        }
        throw new Error(detail);
      }
      setStatus("done");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not reset your password.");
    } finally {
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
            <p className="text-xs text-slate-500">Choose a new password</p>
          </div>
          <ThemeToggle className="ml-auto" />
        </div>

        {status === "checking" && (
          <div className="py-8 text-center">
            <h1 className="text-2xl font-bold">Checking your link…</h1>
            <p className="mt-2 text-sm text-slate-500">This only takes a moment.</p>
          </div>
        )}

        {status === "invalid" && (
          <div>
            <span className="grid h-11 w-11 place-items-center rounded-2xl bg-rose-50 text-rose-600">
              <Icon name="alert" className="h-5 w-5" />
            </span>
            <h1 className="mt-4 text-2xl font-bold">This reset link cannot be used</h1>
            <p className="mt-2 text-sm text-slate-500">
              {error || "This password reset link is invalid, expired, or has already been used."}
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link href="/forgot-password" className="primary-button">Request a new link</Link>
              <Link href="/login" className="soft-button">Back to sign in</Link>
            </div>
          </div>
        )}

        {status === "done" && (
          <div>
            <span className="grid h-11 w-11 place-items-center rounded-2xl bg-emerald-50 text-emerald-600">
              <Icon name="key" className="h-5 w-5" />
            </span>
            <h1 className="mt-4 text-2xl font-bold">Password updated</h1>
            <p className="mt-2 text-sm leading-6 text-slate-500">
              Your password has been changed and any other signed-in sessions were ended. Sign in
              with your new password.
            </p>
            <Link href="/login" className="primary-button mt-6 inline-flex">Go to sign in</Link>
          </div>
        )}

        {status === "ready" && (
          <div>
            <h1 className="text-2xl font-bold">Choose a new password</h1>
            <p className="mt-2 text-sm text-slate-500">
              Resetting the password for <span className="font-medium text-slate-700">{email}</span>.
              The link works once and ends your other sessions.
            </p>

            {error && (
              <p role="alert" className="mt-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
                {error}
              </p>
            )}

            <form onSubmit={submit} className="mt-6 space-y-4">
              <label className="field-label">
                New password
                <input
                  name="new_password"
                  type="password"
                  autoComplete="new-password"
                  minLength={12}
                  required
                  className="input"
                  placeholder="At least 12 characters"
                />
              </label>
              <p className="-mt-2 text-xs text-slate-400">{PASSWORD_HINT}</p>
              <label className="field-label">
                Confirm new password
                <input
                  name="confirm_password"
                  type="password"
                  autoComplete="new-password"
                  minLength={8}
                  required
                  className="input"
                  placeholder="Repeat the new password"
                />
              </label>
              <button className="primary-button w-full" disabled={busy}>
                {busy ? "Updating…" : "Update password"}
              </button>
            </form>
          </div>
        )}
      </div>
    </main>
  );
}
