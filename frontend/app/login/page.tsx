"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";

import { apiBase, apiFetch, authToken, clearToken, saveSession } from "@/lib/api";
import { authFormSchema, validateOrReport } from "@/lib/validation";
import ThemeToggle from "@/components/theme-toggle";
import BrandMark from "@/components/brand-mark";
import Icon from "@/components/ui/icons";

type Profile = {
  id: number;
  full_name: string;
  email: string;
  role: string;
  role_label?: string | null;
};

type LoginResult = { access_token?: string; refresh_token?: string; detail?: string; user?: Profile };

const HOME: Record<string, string> = {
  it_admin: "/dashboard",
  sales_director: "/dashboard",
  admin: "/today",
  sales_manager: "/today",
  sales_admin: "/today",
  sales_representative: "/today",
};

function homeFor(role: string | undefined): string {
  return (role && HOME[role]) || "/today";
}

export default function LoginPage() {
  const router = useRouter();
  const [checking, setChecking] = useState(true);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [showPassword, setShowPassword] = useState(false);

  useEffect(() => {
    let active = true;
    const timer = window.setTimeout(() => {
      if (!active) return;
      if (!authToken()) {
        setChecking(false);
        return;
      }
      apiFetch<Profile>("/auth/me")
        .then((profile) => {
          if (active) router.replace(homeFor(profile.role));
        })
        .catch(() => {
          clearToken();
          if (active) setChecking(false);
        });
    }, 0);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [router]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    const form = new FormData(event.currentTarget);
    const check = validateOrReport(authFormSchema, {
      email: String(form.get("email") ?? ""),
      password: String(form.get("password") ?? ""),
    });
    if (!check.ok) {
      setError(check.error);
      return;
    }
    setWorking(true);
    try {
      const response = await fetch(`${apiBase}/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(check.data),
      });
      const result = (await response.json()) as LoginResult;
      if (!response.ok || !result.access_token) {
        throw new Error(result.detail ?? "Sign-in failed. Check your email or full name and password.");
      }
      saveSession({ access_token: result.access_token, refresh_token: result.refresh_token });
      router.replace(homeFor(result.user?.role));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Sign-in failed.");
      setWorking(false);
    }
  }

  if (checking) {
    return (
      <div className="grid min-h-screen place-items-center bg-slate-950 text-white">
        <div className="text-center">
          <BrandMark className="mx-auto h-14 w-14" />
          <p className="mt-4 text-sm text-slate-400">Checking your session…</p>
        </div>
      </div>
    );
  }

  return (
    <div className="grid min-h-screen bg-slate-950 lg:grid-cols-[1.1fr_1fr]">
      <section className="relative hidden overflow-hidden p-12 lg:flex lg:flex-col lg:justify-between">
        <div className="absolute -left-24 top-10 h-72 w-72 rounded-full bg-indigo-600/30 blur-3xl" />
        <div className="absolute -right-16 bottom-0 h-80 w-80 rounded-full bg-sky-500/20 blur-3xl" />
        <div className="relative">
          <div className="flex items-center gap-3">
            <BrandMark className="h-11 w-11" />
            <div>
              <p className="text-lg font-semibold text-white">Clarity</p>
              <p className="text-xs text-slate-400">AI-powered CRM</p>
            </div>
          </div>
          <p className="mt-16 text-xs font-semibold uppercase tracking-[0.2em] text-indigo-300">Welcome back</p>
          <h1 className="mt-4 max-w-xl text-4xl font-bold leading-tight tracking-tight text-white">
            Start with what matters today, not a wall of numbers.
          </h1>
          <p className="mt-4 max-w-lg text-sm leading-6 text-slate-300">
            Clarity keeps your leads, follow-ups, and pipeline in one place, with a next action for every record. Your work is scoped to your role and every access is audited.
          </p>
          <ul className="mt-10 grid max-w-lg gap-4 text-sm text-slate-300 sm:grid-cols-2">
            <li className="rounded-2xl border border-white/10 bg-white/5 p-4">
              <Icon name="target" className="h-5 w-5 text-indigo-300" />
              <p className="mt-2 font-medium text-white">Your day, ranked</p>
              <p className="mt-1 text-xs text-slate-400">Overdue follow-ups and risky deals surface first.</p>
            </li>
            <li className="rounded-2xl border border-white/10 bg-white/5 p-4">
              <Icon name="ai" className="h-5 w-5 text-indigo-300" />
              <p className="mt-2 font-medium text-white">Helpful suggestions</p>
              <p className="mt-1 text-xs text-slate-400">Next actions, deal risks, and call summaries from simple rules.</p>
            </li>
            <li className="rounded-2xl border border-white/10 bg-white/5 p-4">
              <Icon name="reports" className="h-5 w-5 text-indigo-300" />
              <p className="mt-2 font-medium text-white">One customer timeline</p>
              <p className="mt-1 text-xs text-slate-400">Calls, notes, tasks, files, and deals stay together.</p>
            </li>
            <li className="rounded-2xl border border-white/10 bg-white/5 p-4">
              <Icon name="admin" className="h-5 w-5 text-indigo-300" />
              <p className="mt-2 font-medium text-white">Private by default</p>
              <p className="mt-1 text-xs text-slate-400">Private notes stay author-only. Access is logged.</p>
            </li>
          </ul>
        </div>
        <p className="relative text-xs text-slate-500">© {new Date().getFullYear()} Clarity CRM. Internal use only.</p>
      </section>

      <section className="flex items-center justify-center bg-surface px-5 py-12 sm:px-10">
        <div className="w-full max-w-md">
          <div className="mb-8 flex items-center justify-between gap-3">
            <div className="flex items-center gap-3 lg:hidden">
              <BrandMark className="h-10 w-10" />
              <div>
                <p className="font-semibold text-slate-900">Clarity</p>
                <p className="text-xs text-slate-500">AI-powered CRM</p>
              </div>
            </div>
            <ThemeToggle className="ml-auto" />
          </div>

          <p className="text-sm font-medium text-indigo-600">Sign in</p>
          <h2 className="mt-1 text-3xl font-bold tracking-tight text-slate-900">Access your workspace</h2>
          <p className="mt-2 text-sm text-slate-500">Use the work email or full name and password issued by your Superadmin.</p>

          {error && (
            <p role="alert" className="mt-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
              {error}
            </p>
          )}

          <form onSubmit={submit} className="mt-6 space-y-4">
            <label className="field-label">
              Work email or full name
              <input
                name="email"
                type="text"
                autoComplete="username"
                required
                className="input"
                placeholder="Work email or full name"
              />
            </label>
            <label className="field-label">
              Password
              <div className="relative">
                <input
                  name="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  minLength={8}
                  required
                  className="input pr-16"
                  placeholder="Password (8+ characters)"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((value) => !value)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-xs font-semibold text-indigo-600"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? "Hide" : "Show"}
                </button>
              </div>
            </label>
            <div className="flex justify-end">
              <Link href="/forgot-password" className="text-xs font-semibold text-indigo-600 hover:text-indigo-700">
                Forgot password?
              </Link>
            </div>
            <button className="primary-button w-full" disabled={working}>
              {working ? "Signing in…" : "Sign in"}
            </button>
          </form>

          <div className="mt-6 rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs leading-5 text-slate-600">
            <p className="font-semibold text-slate-800">Accounts are managed for you</p>
            <p className="mt-1">Access is granted exclusively through administrator-issued invitations. Please contact your administrator to request an invitation.</p>
          </div>

          <p className="mt-5 text-center text-sm text-slate-500">
            Have an invitation?{" "}
            <Link href="/accept-invite" className="font-medium text-indigo-600">
              Accept it here
            </Link>
          </p>
        </div>
      </section>
    </div>
  );
}
