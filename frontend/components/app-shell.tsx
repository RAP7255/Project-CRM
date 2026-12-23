"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";

import ThemeToggle from "@/components/theme-toggle";
import BrandMark from "@/components/brand-mark";
import Icon, { type IconName } from "@/components/ui/icons";
import { useFeedback } from "@/components/ui/feedback";
import {
  AUTH_EVENT,
  apiBase,
  apiFetch,
  authToken,
  clearToken,
  formatDate,
  initials,
} from "@/lib/api";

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

type NavItem = { href: string; label: string; icon: IconName; roles?: string[] };

const DIRECTOR_ROLES = ["sales_director"];
const SALES_ROLES = ["sales_director", "admin", "sales_manager", "sales_admin", "sales_representative"];
const MANAGER_ROLES = ["admin", "sales_manager", "sales_admin"];

const NAV: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: "dashboard" },
  { href: "/oversight", label: "Company oversight", icon: "reports", roles: DIRECTOR_ROLES },
  { href: "/cockpit", label: "Team cockpit", icon: "team", roles: [...MANAGER_ROLES, ...DIRECTOR_ROLES] },
  { href: "/today", label: "Today", icon: "today", roles: SALES_ROLES },
  { href: "/my-performance", label: "My performance", icon: "performance", roles: SALES_ROLES },
  { href: "/", label: "Leads", icon: "leads", roles: SALES_ROLES },
  { href: "/contacts", label: "Contacts", icon: "contacts", roles: SALES_ROLES },
  { href: "/pipeline", label: "Pipeline", icon: "pipeline", roles: SALES_ROLES },
  { href: "/activities", label: "Activities", icon: "activities", roles: SALES_ROLES },
  { href: "/chat", label: "Internal chat", icon: "chat", roles: SALES_ROLES },
  { href: "/reports", label: "Reports", icon: "reports", roles: SALES_ROLES },
  { href: "/info", label: "Info & FAQ", icon: "info" },
  { href: "/ai-assist", label: "AI Assist", icon: "ai", roles: SALES_ROLES },
  { href: "/call-notes", label: "Call notes", icon: "call-notes", roles: SALES_ROLES },
  { href: "/settings", label: "Settings", icon: "settings" },
  { href: "/admin", label: "Admin console", icon: "admin", roles: ["it_admin"] },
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
  director: [
    { title: "Company-wide workspace", body: "Your dashboard aggregates every business team, manager, and agent while private notes and encrypted chat stay author-only." },
    { title: "Centralized performance", body: "Open Company oversight to compare overall, team, manager, and individual performance, and filter reports by team or person." },
    { title: "Oversight and security", body: "Review the audit trail for reads and writes, inspect account authorization, and revoke active sessions without changing account administration." },
    { title: "Reports and AI Assist", body: "Generate company-wide or filtered reports, export CSV, and use AI Assist for scoped recommendations." },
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
  if (role === "it_admin") return TOUR_STEPS.it_admin;
  if (role === "sales_director") return TOUR_STEPS.director;
  return TOUR_STEPS.sales;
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
  const { toast } = useFeedback();
  const isPublic =
    pathname === "/login" ||
    pathname === "/forgot-password" ||
    pathname === "/reset-password" ||
    pathname.startsWith("/accept-invite");
  const [user, setUser] = useState<ShellUser | null>(null);
  const [sessionReady, setSessionReady] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [unread, setUnread] = useState(0);
  const [panelOpen, setPanelOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const [tourOpen, setTourOpen] = useState(false);
  const [tourStep, setTourStep] = useState(0);
  const socketRef = useRef<WebSocket | null>(null);

  const loadSession = useCallback(async () => {
    if (!authToken()) {
      setUser(null);
      setNotifications([]);
      setUnread(0);
      setSessionReady(true);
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
    } finally {
      setSessionReady(true);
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
    if (!sessionReady || isPublic) return;
    if (!user) {
      router.replace("/login");
    }
  }, [sessionReady, isPublic, user, router]);

  useEffect(() => {
    if (!user || user.role === "it_admin") return;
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

  async function signOut() {
    const token = authToken();
    if (token) {
      try {
        await fetch(`${apiBase}/auth/logout`, {
          method: "POST",
          headers: { Authorization: `Bearer ${token}` },
        });
      } catch {
        // Signing out locally still works if the API is unreachable.
      }
    }
    clearToken();
    setUser(null);
    setNotifications([]);
    setUnread(0);
    setAccountOpen(false);
    toast({ title: "Signed out", description: "This device session was revoked.", tone: "success" });
    router.replace("/login");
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

  if (isPublic) return <>{children}</>;

  if (!sessionReady || !user) {
    return (
      <div className="grid min-h-screen place-items-center bg-app">
        <div className="text-center">
          <BrandMark className="mx-auto h-12 w-12" />
          <p className="mt-3 text-sm text-slate-500">Taking you to sign in…</p>
        </div>
      </div>
    );
  }
  const nav = NAV.filter((item) => !item.roles || (user && item.roles.includes(user.role)));
  const businessPaths = ["/", "/leads", "/contacts", "/pipeline", "/activities", "/reports", "/ai-assist", "/chat", "/today", "/cockpit", "/call-notes", "/my-performance", "/oversight"];
  const superadminBlocked = user?.role === "it_admin" && businessPaths.some(
    (path) => pathname === path || pathname.startsWith(`${path}/`),
  );
  const adminOnlyBlocked = user.role !== "it_admin" && (pathname === "/admin" || pathname.startsWith("/admin/"));
  const managerOnlyBlocked = !MANAGER_ROLES.includes(user.role) && !DIRECTOR_ROLES.includes(user.role) && (pathname === "/cockpit" || pathname.startsWith("/cockpit/"));
  const oversightOnlyBlocked = !DIRECTOR_ROLES.includes(user.role) && (pathname === "/oversight" || pathname.startsWith("/oversight/"));

  return (
    <div className="min-h-screen bg-app text-slate-900">
      <div className="mx-auto flex min-h-screen max-w-[1700px]">
        <aside className="hidden w-64 shrink-0 flex-col border-r border-slate-200 bg-surface px-5 py-7 lg:flex">
          <Link href="/dashboard" className="mb-10 flex items-center gap-3">
            <BrandMark className="h-9 w-9" />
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
                  <Icon name={item.icon} className="h-4 w-4 shrink-0" />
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
          <header className="sticky top-0 z-30 border-b border-slate-200 bg-surface/95 backdrop-blur">
            <div className="flex flex-wrap items-center gap-3 px-4 py-3 md:px-6">
              <button onClick={() => setMobileOpen(true)} className="soft-button lg:hidden" aria-label="Open navigation"><Icon name="menu" /></button>
              <form onSubmit={submitSearch} className="relative min-w-0 flex-1" role="search">
                <input
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  className="input max-w-xl"
                  placeholder="Search leads, contacts, companies, deals…"
                  aria-label="Global search"
                />
                {hits !== null && (
                  <div className="absolute left-0 top-12 z-40 w-full max-w-xl overflow-hidden rounded-xl border border-slate-200 bg-surface shadow-xl">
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
                {user.role !== "it_admin" && (
                <div className="relative">
                  <button
                    onClick={() => setPanelOpen((open) => !open)}
                    className="soft-button relative"
                    aria-label={`Notifications${unread ? `, ${unread} unread` : ""}`}
                    aria-expanded={panelOpen}
                  >
                    <Icon name="bell" className="h-4 w-4" />
                    {unread > 0 && (
                      <span className="absolute -right-1 -top-1 grid h-5 min-w-5 place-items-center rounded-full bg-rose-500 px-1 text-[10px] font-bold text-white">
                        {unread > 9 ? "9+" : unread}
                      </span>
                    )}
                  </button>
                  {panelOpen && (
                    <div className="absolute right-0 top-12 z-40 w-80 overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-2xl">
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
                      <Link href="/settings?tab=notifications" onClick={() => setPanelOpen(false)} className="block border-t border-slate-100 px-4 py-3 text-center text-xs font-medium text-indigo-600 hover:bg-slate-50">
                        Notification settings
                      </Link>
                    </div>
                  )}
                </div>
                )}
                <ThemeToggle />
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
                        <div className="absolute right-0 top-12 z-40 w-64 rounded-2xl border border-slate-200 bg-surface p-4 shadow-2xl">
                          <p className="text-sm font-semibold">{greeting(user.full_name)}</p>
                          <p className="mt-1 truncate text-xs text-slate-500">{user.email}</p>
                          <p className="mt-1 text-xs text-indigo-600">{user.role_label ?? user.role}</p>
                          <div className="mt-4 space-y-1 border-t border-slate-100 pt-3">
                            <Link href="/settings" onClick={() => setAccountOpen(false)} className="block rounded-lg px-2 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50">
                              Settings & security
                            </Link>
                            {user.role !== "it_admin" && (
                              <Link href="/my-performance" onClick={() => setAccountOpen(false)} className="block rounded-lg px-2 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50">
                                My performance
                              </Link>
                            )}
                          </div>
                          <button onClick={() => void signOut()} className="mt-2 w-full rounded-xl bg-slate-950 px-3 py-2 text-xs font-semibold text-white">Sign out</button>
                        </div>
                      )}
                    </>
                  ) : null}
                </div>
              </div>
            </div>
          </header>
          <main>
            {superadminBlocked ? (
              <AccessNotice
                title="Customer data is restricted"
                body="Superadmin accounts manage accounts, logs, and monitoring only. They cannot open or create leads, deals, or other customer records."
              />
            ) : adminOnlyBlocked ? (
              <AccessNotice
                title="Administration is limited to Superadmins"
                body="Your role can work with customer records, but account administration, audit logs, and system monitoring are managed by a Superadmin."
              />
            ) : managerOnlyBlocked ? (
              <AccessNotice
                title="This workspace is for managers"
                body="The team cockpit is scoped to managers and their direct team. Use Today, My performance, and your pipeline for your own work."
              />
            ) : oversightOnlyBlocked ? (
              <AccessNotice
                title="Company oversight is reserved for the Sales Director"
                body="Company-wide analytics, audit review, and security oversight are available only to the Sales Director role."
              />
            ) : children}
          </main>
        </div>
      </div>

      {mobileOpen && (
        <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 lg:hidden">
          <button className="absolute inset-0 bg-slate-950/40" onClick={() => setMobileOpen(false)} aria-label="Close navigation" />
          <aside className="relative flex h-full w-72 flex-col bg-surface px-5 py-6 shadow-2xl">
            <div className="mb-8 flex items-center justify-between">
              <Link href="/dashboard" onClick={() => setMobileOpen(false)} className="flex items-center gap-3">
                <BrandMark className="h-9 w-9" />
                <span className="font-semibold">Clarity</span>
              </Link>
              <button onClick={() => setMobileOpen(false)} className="text-slate-400" aria-label="Close navigation"><Icon name="close" /></button>
            </div>
            <nav aria-label="Mobile" className="space-y-1.5 text-sm font-medium">
              {nav.map((item) => (
                <Link key={item.href} href={item.href} onClick={() => setMobileOpen(false)} className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-slate-600 hover:bg-slate-50">
                  <Icon name={item.icon} className="h-4 w-4 shrink-0" />{item.label}
                </Link>
              ))}
            </nav>
            <div className="mt-auto px-1 text-[11px] text-slate-400">Private notes stay private. Access is audited.</div>
          </aside>
        </div>
      )}

      {tourOpen && user && (
        <div className="fixed inset-0 z-[70] grid place-items-center bg-slate-950/50 p-4">
          <div className="w-full max-w-lg rounded-2xl bg-surface p-7 shadow-2xl">
            <p className="text-sm font-semibold text-indigo-600">Clarity CRM for IT Solutions</p>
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
    </div>
  );
}

function AccessNotice({ title, body }: { title: string; body: string }) {
  return (
    <div className="p-5 md:p-8">
      <div className="rounded-2xl border border-amber-200 bg-amber-50 p-8 text-center">
        <h1 className="text-xl font-bold text-amber-900">{title}</h1>
        <p className="mt-2 text-sm text-amber-800">{body}</p>
        <Link href="/dashboard" className="primary-button mt-5 inline-block">Back to dashboard</Link>
      </div>
    </div>
  );
}
