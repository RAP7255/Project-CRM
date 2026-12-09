"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

import { apiFetch, authToken } from "@/lib/api";

type Preference = { event: string; channel: "in_app" | "email"; enabled: boolean; label: string | null };

const CHANNELS: { key: Preference["channel"]; label: string; hint: string }[] = [
  { key: "in_app", label: "In-app", hint: "Bell and notification centre" },
  { key: "email", label: "Email", hint: "Only when email delivery is configured" },
];

export default function NotificationSettingsPage() {
  const [preferences, setPreferences] = useState<Preference[]>([]);
  const [message, setMessage] = useState("Loading notification settings…");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  const load = useCallback(async () => {
    if (!authToken()) {
      setMessage("Sign in to manage your notification settings.");
      return;
    }
    try {
      setPreferences(await apiFetch<Preference[]>("/notifications/preferences"));
      setMessage("");
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not load notification settings.");
    }
  }, []);

  useEffect(() => { const timer = window.setTimeout(() => void load(), 0); return () => window.clearTimeout(timer); }, [load]);

  const events = useMemo(() => {
    const map = new Map<string, { label: string; channels: Record<string, boolean> }>();
    for (const item of preferences) {
      const current = map.get(item.event) ?? { label: item.label ?? item.event.replaceAll(".", " "), channels: {} };
      current.channels[item.channel] = item.enabled;
      map.set(item.event, current);
    }
    return [...map.entries()].map(([event, value]) => ({ event, ...value }));
  }, [preferences]);

  function toggle(event: string, channel: Preference["channel"]) {
    setSaved(false);
    setPreferences((current) => current.map((item) => (
      item.event === event && item.channel === channel ? { ...item, enabled: !item.enabled } : item
    )));
  }

  async function save() {
    setSaving(true);
    setError("");
    setSaved(false);
    try {
      const result = await apiFetch<Preference[]>("/notifications/preferences", {
        method: "PUT",
        body: JSON.stringify(preferences.map(({ event, channel, enabled }) => ({ event, channel, enabled }))),
      });
      setPreferences(result);
      setSaved(true);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save notification settings.");
    } finally {
      setSaving(false);
    }
  }

  if (message) {
    return <div className="p-5 md:p-8"><div className="rounded-2xl border border-slate-200 bg-surface p-10 text-center text-slate-500">{message}</div></div>;
  }

  return (
    <div className="p-5 md:p-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-indigo-600">Account</p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight">Notification settings</h1>
          <p className="mt-2 text-sm text-slate-500">Choose which alerts reach you in the bell and which can be emailed. Alerts stay scoped to your own records and team.</p>
        </div>
        <nav className="flex gap-2"><Link href="/dashboard" className="soft-button">Dashboard</Link><Link href="/profile" className="soft-button">Profile</Link></nav>
      </header>

      {error && <p className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}
      {saved && <p className="mb-5 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">Notification settings saved.</p>}

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
        <div className="border-b border-slate-100 p-5">
          <h2 className="font-semibold">Alerts</h2>
          <p className="mt-1 text-sm text-slate-500">Renewal and tender alerts are sent to the deal owner and their own manager only.</p>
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
                      className="h-4 w-4 accent-indigo-600"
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
          <button onClick={() => void save()} className="primary-button" disabled={saving}>{saving ? "Saving…" : "Save settings"}</button>
        </div>
      </section>
    </div>
  );
}
