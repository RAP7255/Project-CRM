"use client";

import { useEffect, useState } from "react";

import { apiFetch, authToken } from "@/lib/api";

type Profile = { full_name: string; role: string; role_label?: string | null };

const COMMON = [
  {
    title: "What is Clarity CRM?",
    answer: "Clarity CRM is a shared sales workspace for leads, customer timelines, follow-ups, reports, and internal communication. Every action is audited.",
  },
  {
    title: "How do I sign in and sign out?",
    answer: "Use the account button in the top-right corner. Signing out there ends your session immediately.",
  },
  {
    title: "Are private notes really private?",
    answer: "Yes. Private notes are visible only to their author. Managers and Superadmins cannot read them.",
  },
];

const SALES = [
  { title: "How do I add a lead?", answer: "Open Leads and choose New lead. Fill in the contact details and save; the lead appears in your workspace immediately." },
  { title: "How do I log a customer interaction?", answer: "Open a lead, choose Log interaction, select the type, and decide whether the note is shared or private." },
  { title: "How do I work an IT solution deal?", answer: "Open Pipeline to create a solution deal with solution type, OEM, SKU, seats, renewal date, tender deadline, quote reference, and gross margin. Drag cards between stages or use Edit." },
  { title: "How do I turn a lead into a deal?", answer: "Open the qualified lead and choose Convert to solution deal. The lead is marked converted and a linked opportunity is created for the same owner." },
  { title: "How do renewals and tenders reach me?", answer: "Upcoming renewals and tender deadlines appear on the Pipeline calendar and dashboard. The background scan also notifies you and your manager when a deadline is close." },
  { title: "How do I generate my report?", answer: "Open Reports, choose weekly, monthly, or quarterly, then Generate. You only see data you own." },
  { title: "What happens if I reverse a lead status?", answer: "You must give a reason. Your manager is alerted and the change is recorded in the audit log." },
];

const MANAGER = [
  { title: "What can I see?", answer: "You see leads, deals, activities, and reports for your own team. Private notes written by agents remain private, and another manager's team is never visible." },
  { title: "How do I review team performance?", answer: "Use the Dashboard and Team cockpit for live metrics and Reports for weekly, monthly, and quarterly team reports with IT solution, renewal, and margin insights." },
  { title: "How do I track renewals and tenders?", answer: "The Dashboard shows renewals due in 90 days, tenders due in 30 days, solution mix, and average margin. Reports add solution-level performance and deadline rows." },
  { title: "Will I be alerted to risky changes?", answer: "Yes. Status reversals, stalled deals, renewals, and tender deadlines notify the owner and their own manager only." },
];

const DIRECTOR = [
  { title: "What can I see?", answer: "You have read and write access to customer records across every business team for analysis, coaching, and reporting. Private notes and encrypted chat remain author-only, and Superadmin account administration stays separate." },
  { title: "Where is centralized performance?", answer: "Open Company oversight for overall, team, manager, and individual performance with filters by team, manager, or person. Your Dashboard aggregates the same company-wide scope." },
  { title: "How do I filter reports?", answer: "Open Reports and choose a team, manager, or individual before generating. Reports stay archived and CSV exports are audited." },
  { title: "How do I review security?", answer: "Company oversight shows audit logs for reads and writes, security health, authorization scope, and active sessions with the ability to revoke a session." },
];

const ADMIN = [
  { title: "What can I access?", answer: "You manage accounts, teams, employee IDs, sessions, audit logs, and system monitoring. You cannot open customer records or reports." },
  { title: "How do I create a manager or agent?", answer: "Open the Admin console, choose New user, select the role, and assign the team and reporting manager." },
  { title: "What is an employee ID?", answer: "A unique role-prefixed identifier such as SUP-2026-00001 or AGT-2026-00001. It is generated automatically and cannot be changed." },
];

export default function InfoPage() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [message, setMessage] = useState("Loading guidance…");

  useEffect(() => {
    async function load() {
      if (!authToken()) {
        setMessage("Sign in from the top-right corner to see role-specific guidance.");
        return;
      }
      try {
        setProfile(await apiFetch<Profile>("/auth/me"));
        setMessage("");
      } catch {
        setMessage("Sign in from the top-right corner to see role-specific guidance.");
      }
    }
    void load();
  }, []);

  const isItAdmin = profile?.role === "it_admin";
  const isDirector = profile?.role === "sales_director";
  const isManager = profile ? ["admin", "sales_manager", "sales_admin"].includes(profile.role) : false;
  const roleSpecific = isItAdmin ? ADMIN : isDirector ? DIRECTOR : isManager ? MANAGER : SALES;

  return (
    <div className="p-5 md:p-8">
      <header className="mb-7">
        <p className="text-sm font-medium text-indigo-600">Help centre</p>
        <h1 className="mt-1 text-3xl font-bold tracking-tight">Information & FAQ</h1>
        <p className="mt-2 text-sm text-slate-500">
          {profile ? `Guidance for ${profile.role_label ?? profile.role}` : "Product overview, instructions, and answers."}
        </p>
      </header>

      {message && <p className="mb-6 rounded-xl border border-indigo-100 bg-indigo-50 px-4 py-3 text-sm text-indigo-900">{message}</p>}

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-2xl border border-slate-200 bg-surface p-6 shadow-sm">
          <h2 className="text-lg font-semibold">Using Clarity CRM</h2>
          <div className="mt-4 space-y-4">
            {COMMON.map((item) => (
              <article key={item.title}>
                <h3 className="font-medium">{item.title}</h3>
                <p className="mt-1 text-sm text-slate-600">{item.answer}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="rounded-2xl border border-slate-200 bg-surface p-6 shadow-sm">
          <h2 className="text-lg font-semibold">{isItAdmin ? "IT administration" : isDirector ? "Sales Director guide" : isManager ? "Manager guide" : "Sales agent guide"}</h2>
          <div className="mt-4 space-y-4">
            {roleSpecific.map((item) => (
              <article key={item.title}>
                <h3 className="font-medium">{item.title}</h3>
                <p className="mt-1 text-sm text-slate-600">{item.answer}</p>
              </article>
            ))}
          </div>
        </section>
      </div>

      <section className="mt-6 rounded-2xl border border-indigo-100 bg-indigo-50 p-6">
        <h2 className="font-semibold text-indigo-900">Need help from your team?</h2>
        <p className="mt-1 text-sm text-indigo-900">Use the notification bell for alerts and internal chat for secure conversations with colleagues. Renewal and tender alerts go to the owner and their own manager.</p>
      </section>
    </div>
  );
}
