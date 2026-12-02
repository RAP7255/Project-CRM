"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";

import {
  AUTH_EVENT,
  apiBase,
  apiFetch,
  authToken,
  clearToken,
  formatDate,
  initials,
  saveToken,
} from "@/lib/api";
import { authFormSchema, validateOrReport } from "@/lib/validation";

type ShellUser = {
  id: number;
  full_name: string;
  email: string;
  role: string;
  role_label?: string | null;
  onboarding_completed_at?: string | null;
};

type Notification = {
  id: number;
  title: string;
  body: string | null;
  event: string;
  severity: string;
  link: string | null;
  is_read: boolean;
  created_at: string;
};

type SearchHit = {
  entity_type: string;
  entity_id: number;
  title: string;
  subtitle: string | null;
  link: string;
};

type NavItem = { href: string; label: string; glyph: string; roles?: string[] };

const SALES_ROLES = ["admin", "sales_manager", "sales_admin", "sales_representative"];
const MANAGER_ROLES = ["admin", "sales_manager", "sales_admin"];

const NAV: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", glyph: "▦" },
  { href: "/cockpit", label: "Team cockpit", glyph: "▥", roles: MANAGER_ROLES },
  { href: "/today", label: "Today", glyph: "☀", roles: SALES_ROLES },
  { href: "/", label: "Leads", glyph: "◉", roles: SALES_ROLES },
  { href: "/contacts", label: "Contacts", glyph: "○", roles: SALES_ROLES },
  { href: "/pipeline", label: "Pipeline", glyph: "◇", roles: SALES_ROLES },
  { href: "/activities", label: "Activities", glyph: "✓", roles: SALES_ROLES },
  { href: "/chat", label: "Internal chat", glyph: "💬", roles: SALES_ROLES },
  { href: "/reports", label: "Reports", glyph: "▤", roles: SALES_ROLES },
  { href: "/info", label: "Info & FAQ", glyph: "?" },
  { href: "/ai-assist", label: "AI Assist", glyph: "✦", roles: SALES_ROLES },
  { href: "/call-notes", label: "Call notes", glyph: "✎", roles: SALES_ROLES },
  { href: "/admin", label: "Admin console", glyph: "⚙", roles: ["it_admin"] },
];

function greeting(name: string): string {
  const hour = new Date().getHours();
  const part = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  return `${part}, ${name.split(" ")[0] ?? name}`;
}

const TOUR_STEPS: Record<string, { title: string; body: string }[]> = {
  it_admin: [
    { title: "Your monitoring workspace", body: "The Dashboard shows account health, active sessions, and sign-in activity. You never see customer records." },
    { title: "Account administration", body: "Use the Admin console to create managers and agents, assign teams, issue employee IDs, and revoke sessions." },
    { title: "Audit trail", body: "Every action is logged with an actor, employee ID, and request ID. Filter audit logs to investigate any change." },
    { title: "Info & FAQ", body: "Product guidance and answers are available from the sidebar at any time." },
  ],
  sales: [
    { title: "Your dashboard", body: "Start here for today's priorities, your pipeline, and alerts specific to your role." },
    { title: "Leads and timeline", body: "Open a lead to see its full timeline, log interactions, add private notes, and attach files." },
    { title: "Activities and reminders", body: "Track follow-ups and due tasks. Completing them keeps your pipeline moving." },
    { title: "Reports and AI Assist", body: "Generate reports for your scope and use AI Assist for suggestions. Managers see team-wide insights." },
    { title: "Privacy", body: "Private notes are author-only. Managers can see team records but never those private notes." },
  ],
};

function tourFor(role: string) {
  return role === "it_admin" ? TOUR_STEPS.it_admin : TOUR_STEPS.sales;
}

const SEVERITY_TONE: Record<string, string> = {
  success: "bg-emerald-50 text-emerald-700",
  warning: "bg-amber-50 text-amber-700",
  error: "bg-rose-50 text-rose-700",
  info: "bg-sky-50 text-sky-700",
};

export default function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const isPublic = pathname.startsWith("/accept-invite");
  const [user, setUser] = useState<ShellUser | null>(null);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [unread, setUnread] = useState(0);
  const [panelOpen, setPanelOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const [authOpen, setAuthOpen] = useState(false);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [authError, setAuthError] = useState("");
  const [tourOpen, setTourOpen] = useState(false);
  const [tourStep, setTourStep] = useState(0);
  const socketRef = useRef<WebSocket | null>(null);

  const loadSession = useCallback(async () => {
    if (!authToken()) {
      setUser(null);
      setNotifications([]);
      setUnread(0);
      return;
    }
    try {
      const profile = await apiFetch<ShellUser>("/auth/me");
      setUser(profile);
      if (!profile.onboarding_completed_at) {
        setTourStep(0);
        setTourOpen(true);
      }
    } catch {
      clearToken();
      setUser(null);
    }
  }, []);

  const loadNotifications = useCallback(async () => {
    if (!authToken()) return;
    try {
      const [items, count] = await Promise.all([
        apiFetch<Notification[]>("/notifications?limit=8"),
        apiFetch<{ unread: number }>("/notifications/unread-count"),
      ]);
      setNotifications(items);
      setUnread(count.unread);
    } catch {
      // The shell stays usable if notifications are temporarily unavailable.
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadSession(), 0);
    const handler = () => void loadSession();
    window.addEventListener(AUTH_EVENT, handler);
    window.addEventListener("storage", handler);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener(AUTH_EVENT, handler);
      window.removeEventListener("storage", handler);
    };
  }, [loadSession]);

  useEffect(() => {
    if (!user) return;
    const initial = window.setTimeout(() => void loadNotifications(), 0);
    const timer = window.setInterval(() => void loadNotifications(), 60_000);

    const token = authToken();
    if (token && typeof WebSocket !== "undefined") {
      const url = `${apiBase.replace(/^http/, "ws")}/ws/notifications?token=${encodeURIComponent(token)}`;
      try {
        const socket = new WebSocket(url);
        socketRef.current = socket;
        socket.onmessage = (event) => {
          try {
            const payload = JSON.parse(event.data) as { type?: string } & Partial<Notification>;
            if (payload.type === "notification" && payload.id) {
              const id = payload.id;
              setUnread((current) => current + 1);
              setNotifications((current) => [
                {
                  id,
                  title: payload.title ?? "New notification",
                  body: payload.body ?? null,
                  event: payload.event ?? "system",
                  severity: payload.severity ?? "info",
                  link: payload.link ?? null,
                  is_read: false,
                  created_at: payload.created_at ?? new Date().toISOString(),
                },
                ...current,
              ].slice(0, 8));
            }
          } catch {
            // Ignore malformed socket frames.
          }
        };
      } catch {
        // WebSocket support is optional; polling still delivers updates.
      }
    }

    return () => {
      window.clearTimeout(initial);
      window.clearInterval(timer);
      socketRef.current?.close();
      socketRef.current = null;
    };
  }, [user, loadNotifications]);

  async function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (query.trim().length < 2) {
      setHits(null);
      return;
    }
    setSearching(true);
    try {
      const result = await apiFetch<{ hits: SearchHit[] }>(`/dashboard/search?q=${encodeURIComponent(query.trim())}`);
      setHits(result.hits);
    } catch {
      setHits([]);
    } finally {
      setSearching(false);
    }
  }

  async function markAllRead() {
    try {
      await apiFetch("/notifications/read-all", { method: "POST" });
      setNotifications((current) => current.map((item) => ({ ...item, is_read: true })));
      setUnread(0);
    } catch {
      // Leave the current state in place.
    }
  }

  async function openNotification(item: Notification) {
    if (!item.is_read) {
      try {
        await apiFetch(`/notifications/${item.id}/read`, { method: "POST" });
        setNotifications((current) => current.map((entry) => entry.id === item.id ? { ...entry, is_read: true } : entry));
        setUnread((current) => Math.max(0, current - 1));
      } catch {
        // Navigation still works when the read receipt fails.
      }
    }
    setPanelOpen(false);
    if (item.link) router.push(item.link);
  }

  function signOut() {
    clearToken();
    setUser(null);
    setNotifications([]);
    setUnread(0);
    setAccountOpen(false);
    router.push("/");
  }

  async function finishTour() {
    setTourOpen(false);
    try {
      await apiFetch("/auth/onboarding", { method: "PATCH" });
      setUser((current) => current ? { ...current, onboarding_completed_at: new Date().toISOString() } : current);
    } catch {
      // The tour can be dismissed even if the preference cannot be saved.
    }
  }

  async function submitAuth(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setAuthError("");
    const form = new FormData(event.currentTarget);
    const check = validateOrReport(authFormSchema, {
      email: String(form.get("email") ?? ""),
      password: String(form.get("password") ?? ""),
    });
    if (!check.ok) {
      setAuthError(check.error);
      return;
    }
    try {
      const response = await fetch(`${apiBase}/auth/${authMode === "login" ? "login" : "register"}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...check.data,
          ...(authMode === "register" ? { full_name: String(form.get("full_name") ?? "").trim() } : {}),
        }),
      });
      const result = (await response.json()) as { detail?: string; access_token?: string };
      if (!response.ok || !result.access_token) throw new Error(result.detail ?? "Sign-in failed");
      saveToken(result.access_token);
      window.dispatchEvent(new Event(AUTH_EVENT));
      setAuthOpen(false);
      await loadSession();
      router.push("/dashboard");
    } catch (reason) {
      setAuthError(reason instanceof Error ? reason.message : "Sign-in failed");
    }
  }

  if (isPublic) return <>{children}</>;

  const nav = NAV.filter((item) => !item.roles || (user && item.roles.includes(user.role)));
  const businessPaths = ["/", "/leads", "/contacts", "/pipeline", "/activities", "/reports", "/ai-assist", "/chat", "/today", "/cockpit", "/call-notes"];
  const superadminBlocked = user?.role === "it_admin" && businessPaths.some(
    (path) => pathname === path || pathname.startsWith(`${path}/`),
  );

  return (
    <div className="min-h-screen bg-[#f7f8fc] text-slate-900">
      <div className="mx-auto flex min-h-screen max-w-[1700px]">
        <aside className="hidden w-64 shrink-0 flex-col border-r border-slate-200 bg-white px-5 py-7 lg:flex">
          <Link href="/dashboard" className="mb-10 flex items-center gap-3">
            <span className="grid h-9 w-9 place-items-center rounded-xl bg-indigo-600 font-black text-white">C</span>
            <span>
              <span className="block font-semibold">Clarity</span>
              <span className="block text-xs text-slate-400">AI-powered CRM</span>
            </span>
          </Link>
          <nav aria-label="Primary" className="space-y-1.5 text-sm font-medium">
            {nav.map((item) => {
              const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`flex items-center gap-3 rounded-xl px-3 py-2.5 transition ${active ? "bg-indigo-50 text-indigo-700" : "text-slate-500 hover:bg-slate-50"}`}
                >
                  <span aria-hidden className="text-base">{item.glyph}</span>
                  {item.label}
                </Link>
              );
            })}
          </nav>
          <div className="mt-auto">
            <p className="px-1 text-[11px] text-slate-400">Private notes stay private. Access is audited.</p>
          </div>
        </aside>

        <div className="min-w-0 flex-1">
          <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
            <div className="flex flex-wrap items-center gap-3 px-4 py-3 md:px-6">
              <button onClick={() => setMobileOpen(true)} className="soft-button lg:hidden" aria-label="Open navigation">☰</button>
              <form onSubmit={submitSearch} className="relative min-w-0 flex-1" role="search">
                <input
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  className="input max-w-xl"
                  placeholder="Search leads, contacts, companies, deals…"
                  aria-label="Global search"
                />
                {hits !== null && (
                  <div className="absolute left-0 top-12 z-40 w-full max-w-xl overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xl">
                    {searching && <p className="p-4 text-sm text-slate-500">Searching…</p>}
                    {!searching && hits.length === 0 && <p className="p-4 text-sm text-slate-500">No matches found.</p>}
                    {!searching && hits.map((hit) => (
                      <Link
                        key={`${hit.entity_type}-${hit.entity_id}`}
                        href={hit.link}
                        onClick={() => { setHits(null); setQuery(""); }}
                        className="flex items-center justify-between gap-3 border-b border-slate-100 px-4 py-3 last:border-0 hover:bg-slate-50"
                      >
                        <span>
                          <span className="block text-sm font-medium">{hit.title}</span>
                          <span className="block text-xs text-slate-500">{hit.subtitle ?? "—"}</span>
                        </span>
                        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] uppercase tracking-wide text-slate-500">{hit.entity_type}</span>
                      </Link>
                    ))}
                  </div>
                )}
              </form>
              <div className="flex items-center gap-2">
                <div className="relative">
                  <button
                    onClick={() => setPanelOpen((open) => !open)}
                    className="soft-button relative"
                    aria-label={`Notifications${unread ? `, ${unread} unread` : ""}`}
                    aria-expanded={panelOpen}
                  >
                    🔔
                    {unread > 0 && (
                      <span className="absolute -right-1 -top-1 grid h-5 min-w-5 place-items-center rounded-full bg-rose-500 px-1 text-[10px] font-bold text-white">
                        {unread > 9 ? "9+" : unread}
                      </span>
                    )}
                  </button>
                  {panelOpen && (
                    <div className="absolute right-0 top-12 z-40 w-80 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl">
                      <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
                        <p className="text-sm font-semibold">Notifications</p>
                        <button onClick={() => void markAllRead()} className="text-xs font-medium text-indigo-600">Mark all read</button>
                      </div>
                      <div className="max-h-80 overflow-y-auto">
                        {notifications.length === 0 && <p className="p-6 text-center text-sm text-slate-500">You are all caught up.</p>}
                        {notifications.map((item) => (
                          <button
                            key={item.id}
                            onClick={() => void openNotification(item)}
                            className={`block w-full border-b border-slate-100 px-4 py-3 text-left last:border-0 hover:bg-slate-50 ${item.is_read ? "opacity-60" : ""}`}
                          >
                            <span className={`inline-block rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${SEVERITY_TONE[item.severity] ?? SEVERITY_TONE.info}`}>
                              {item.event.replaceAll(".", " ")}
                            </span>
                            <span className="mt-1 block text-sm font-medium">{item.title}</span>
                            {item.body && <span className="mt-0.5 block line-clamp-2 text-xs text-slate-500">{item.body}</span>}
                            <span className="mt-1 block text-[11px] text-slate-400">{formatDate(item.created_at, true)}</span>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
                <div className="relative flex items-center gap-2">
                  {user && (
                    <span className="hidden text-right xl:block">
                      <span className="block text-[11px] text-slate-500">{greeting(user.full_name)}</span>
                      <span className="block text-sm font-medium">{user.full_name}</span>
                    </span>
                  )}
                  {user ? (
                    <>
                      <button
                        onClick={() => setAccountOpen((open) => !open)}
                        className="grid h-9 w-9 place-items-center rounded-full bg-indigo-100 text-xs font-bold text-indigo-700"
                        aria-label="Account menu"
                        aria-expanded={accountOpen}
                      >
                        {initials(user.full_name)}
                      </button>
                      {accountOpen && (
                        <div className="absolute right-0 top-12 z-40 w-60 rounded-2xl border border-slate-200 bg-white p-4 shadow-2xl">
                          <p className="text-sm font-semibold">{greeting(user.full_name)}</p>
                          <p className="mt-1 truncate text-xs text-slate-500">{user.email}</p>
                          <p className="mt-1 text-xs text-indigo-600">{user.role_label ?? user.role}</p>
                          <button onClick={signOut} className="mt-4 w-full rounded-xl bg-slate-950 px-3 py-2 text-xs font-semibold text-white">Sign out</button>
                        </div>
                      )}
                    </>
                  ) : (
                    <button onClick={() => setAuthOpen(true)} className="primary-button">Sign in</button>
                  )}
                </div>
              </div>
            </div>
          </header>
          <main>
            {superadminBlocked ? (
              <div className="p-5 md:p-8">
                <div className="rounded-2xl border border-amber-200 bg-amber-50 p-8 text-center">
                  <h1 className="text-xl font-bold text-amber-900">Customer data is restricted</h1>
                  <p className="mt-2 text-sm text-amber-800">
                    Superadmin accounts manage accounts, logs, and monitoring only. They cannot open or create leads, deals, or other customer records.
                  </p>
                  <Link href="/dashboard" className="primary-button mt-5 inline-block">Back to monitoring dashboard</Link>
                </div>
              </div>
            ) : children}
          </main>
        </div>
      </div>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <button className="absolute inset-0 bg-slate-950/40" onClick={() => setMobileOpen(false)} aria-label="Close navigation" />
          <aside className="relative flex h-full w-72 flex-col bg-white px-5 py-6 shadow-2xl">
            <div className="mb-8 flex items-center justify-between">
              <Link href="/dashboard" onClick={() => setMobileOpen(false)} className="flex items-center gap-3">
                <span className="grid h-9 w-9 place-items-center rounded-xl bg-indigo-600 font-black text-white">C</span>
                <span className="font-semibold">Clarity</span>
              </Link>
              <button onClick={() => setMobileOpen(false)} className="text-xl text-slate-400" aria-label="Close navigation">×</button>
            </div>
            <nav aria-label="Mobile" className="space-y-1.5 text-sm font-medium">
              {nav.map((item) => (
                <Link key={item.href} href={item.href} onClick={() => setMobileOpen(false)} className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-slate-600 hover:bg-slate-50">
                  <span aria-hidden>{item.glyph}</span>{item.label}
                </Link>
              ))}
            </nav>
            <div className="mt-auto px-1 text-[11px] text-slate-400">Use the top-right account menu to sign in or out.</div>
          </aside>
        </div>
      )}

      {tourOpen && user && (
        <div className="fixed inset-0 z-[70] grid place-items-center bg-slate-950/50 p-4">
          <div className="w-full max-w-lg rounded-2xl bg-white p-7 shadow-2xl">
            <p className="text-sm font-semibold text-indigo-600">Welcome to Clarity CRM</p>
            <p className="mt-1 text-xs text-slate-500">{greeting(user.full_name)} · a quick tour of your workspace</p>
            <h2 className="mt-5 text-2xl font-bold">{tourFor(user.role)[tourStep]?.title}</h2>
            <p className="mt-2 text-sm leading-6 text-slate-600">{tourFor(user.role)[tourStep]?.body}</p>
            <div className="mt-6 flex items-center justify-between">
              <span className="text-xs text-slate-400">Step {tourStep + 1} of {tourFor(user.role).length}</span>
              <div className="flex gap-2">
                {tourStep > 0 && <button onClick={() => setTourStep((step) => step - 1)} className="soft-button">Back</button>}
                {tourStep < tourFor(user.role).length - 1 ? (
                  <button onClick={() => setTourStep((step) => step + 1)} className="primary-button">Next</button>
                ) : (
                  <button onClick={() => void finishTour()} className="primary-button">Finish tour</button>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {authOpen && (
        <div className="fixed inset-0 z-[60] grid place-items-center bg-slate-950/50 p-4">
          <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-2xl">
            <div className="mb-5 flex items-start justify-between">
              <div>
                <p className="text-sm font-medium text-indigo-600">Clarity CRM</p>
                <h2 className="text-xl font-bold">{authMode === "login" ? "Sign in" : "Create account"}</h2>
                <p className="mt-1 text-xs text-slate-500">Use your work email and password.</p>
              </div>
              <button onClick={() => { setAuthOpen(false); setAuthError(""); }} className="text-xl text-slate-400" aria-label="Close sign-in">×</button>
            </div>
            {authError && <p className="mb-4 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">{authError}</p>}
            <form onSubmit={submitAuth} className="space-y-3">
              {authMode === "register" && (
                <label className="field-label">Full name
                  <input name="full_name" className="input" placeholder="Full name, e.g. Ada Lovelace" required />
                </label>
              )}
              <label className="field-label">Work email
                <input name="email" type="email" className="input" placeholder="Work email, e.g. agent@company.com" required />
              </label>
              <label className="field-label">Password
                <input name="password" type="password" minLength={8} className="input" placeholder="Password (8+ characters)" required />
              </label>
              <button className="primary-button w-full">{authMode === "login" ? "Sign in" : "Create account"}</button>
            </form>
            <button
              type="button"
              onClick={() => { setAuthMode(authMode === "login" ? "register" : "login"); setAuthError(""); }}
              className="mt-4 w-full text-sm font-medium text-indigo-600"
            >
              {authMode === "login" ? "Need an account? Register" : "Already have an account? Sign in"}
            </button>
            <p className="mt-3 text-center text-xs text-slate-500">
              Have an invitation? <Link href="/accept-invite" onClick={() => setAuthOpen(false)} className="font-medium text-indigo-600">Accept it here</Link>
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
