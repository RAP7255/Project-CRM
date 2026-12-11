"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";

import BrandMark from "@/components/brand-mark";
import ThemeToggle from "@/components/theme-toggle";
import Icon from "@/components/ui/icons";
import { apiBase } from "@/lib/api";
import { passwordResetRequestSchema, validateOrReport } from "@/lib/validation";

export default function ForgotPasswordPage() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [sent, setSent] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    const form = new FormData(event.currentTarget);
    const check = validateOrReport(passwordResetRequestSchema, {
      email: String(form.get("email") ?? ""),
    });
    if (!check.ok) {
      setError(check.error);
      return;
    }
    setBusy(true);
    try {
      const response = await fetch(`${apiBase}/auth/forgot-password`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(check.data),
      });
      const result = (await response.json()) as { detail?: unknown };
      if (!response.ok) {
        throw new Error(
          typeof result.detail === "string" ? result.detail : "Could not start a password reset.",
        );
      }
      setSent(true);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not start a password reset.");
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
            <p className="text-xs text-slate-500">Password help</p>
          </div>
          <ThemeToggle className="ml-auto" />
        </div>

        {sent ? (
          <div>
            <span className="grid h-11 w-11 place-items-center rounded-2xl bg-emerald-50 text-emerald-600">
              <Icon name="key" className="h-5 w-5" />
            </span>
            <h1 className="mt-4 text-2xl font-bold">Check your inbox</h1>
            <p className="mt-2 text-sm leading-6 text-slate-500">
              If that email belongs to an active account, a reset link is on its way. The link
              expires in 60 minutes and can be used once.
            </p>
            <p className="mt-3 text-xs leading-5 text-slate-500">
              Nothing arrived? Check spam, confirm you used your work email, or ask your
              Superadmin to reset the password from the admin console.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link href="/login" className="primary-button">Back to sign in</Link>
              <button type="button" onClick={() => setSent(false)} className="soft-button">
                Use a different email
              </button>
            </div>
          </div>
        ) : (
          <div>
            <h1 className="text-2xl font-bold">Reset your password</h1>
            <p className="mt-2 text-sm text-slate-500">
              Enter your work email and we will send a single-use reset link. For your safety we
              show the same message whether or not the address is registered.
            </p>

            {error && (
              <p role="alert" className="mt-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
                {error}
              </p>
            )}

            <form onSubmit={submit} className="mt-6 space-y-4">
              <label className="field-label">
                Work email
                <input
                  name="email"
                  type="email"
                  autoComplete="username"
                  required
                  className="input"
                  placeholder="Work email, e.g. agent@company.com"
                />
              </label>
              <button className="primary-button w-full" disabled={busy}>
                {busy ? "Sending…" : "Send reset link"}
              </button>
            </form>

            <p className="mt-5 text-center text-sm text-slate-500">
              Remembered it?{" "}
              <Link href="/login" className="font-medium text-indigo-600">
                Back to sign in
              </Link>
            </p>
          </div>
        )}
      </div>
    </main>
  );
}
