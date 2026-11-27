"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

type Stage = "qualification" | "proposal" | "negotiation" | "won" | "lost";
type Opportunity = { id: number; name: string; amount: string | null; stage: Stage; probability: number; expected_close_date: string | null };
const api = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";
const stages: { key: Stage; label: string }[] = [{ key: "qualification", label: "Qualified" }, { key: "proposal", label: "Proposal" }, { key: "negotiation", label: "Negotiation" }, { key: "won", label: "Won" }, { key: "lost", label: "Lost" }];

export default function PipelinePage() {
  const [deals, setDeals] = useState<Opportunity[]>([]);
  const [message, setMessage] = useState("Loading pipeline…");

  useEffect(() => {
    async function load() {
      const token = localStorage.getItem("ai-crm-token");
      if (!token) { setMessage("Sign in from the Leads workspace to view your pipeline."); return; }
      try {
        const response = await fetch(`${api}/opportunities`, { headers: { Authorization: `Bearer ${token}` } });
        if (!response.ok) throw new Error();
        setDeals(await response.json() as Opportunity[]); setMessage("");
      } catch { setMessage("Could not load the pipeline. Check that the API is running."); }
    }
    void load();
  }, []);

  async function moveDeal(deal: Opportunity, stage: Stage) {
    const token = localStorage.getItem("ai-crm-token");
    if (!token || stage === deal.stage) return;
    const response = await fetch(`${api}/opportunities/${deal.id}`, { method: "PATCH", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify({ stage }) });
    if (response.ok) setDeals((current) => current.map((item) => item.id === deal.id ? { ...item, stage } : item));
  }

  const money = (amount: string | null) => amount ? new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(Number(amount)) : "Value not set";
  return <main className="min-h-screen bg-[#f7f8fc] p-5 text-slate-900 md:p-8"><header className="mx-auto mb-8 flex max-w-[1500px] items-center justify-between"><div><p className="text-sm font-medium text-indigo-600">Sales workspace</p><h1 className="mt-1 text-3xl font-bold">Opportunity pipeline</h1></div><Link href="/" className="soft-button">← Back to leads</Link></header><section className="mx-auto max-w-[1500px]"><div className="mb-6 rounded-2xl border border-indigo-100 bg-indigo-50 px-5 py-4 text-sm text-indigo-900">Move a deal between columns to update its stage. Drag-and-drop comes next; stage controls are live today.</div>{message ? <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center text-slate-500">{message}</div> : <div className="grid gap-4 xl:grid-cols-5">{stages.map(({ key, label }) => <section key={key} className="min-h-96 rounded-2xl border border-slate-200 bg-slate-100/70 p-3"><div className="mb-3 flex items-center justify-between px-1"><h2 className="font-semibold">{label}</h2><span className="grid h-6 min-w-6 place-items-center rounded-full bg-white text-xs text-slate-500">{deals.filter((deal) => deal.stage === key).length}</span></div><div className="space-y-3">{deals.filter((deal) => deal.stage === key).map((deal) => <article key={deal.id} className="rounded-xl bg-white p-4 shadow-sm"><p className="font-semibold">{deal.name}</p><p className="mt-2 text-sm text-slate-500">{money(deal.amount)}</p><div className="mt-4 flex items-center justify-between"><span className="text-xs font-medium text-indigo-600">{deal.probability}% likely</span><select aria-label={`Move ${deal.name}`} value={deal.stage} onChange={(event) => void moveDeal(deal, event.target.value as Stage)} className="rounded-lg border border-slate-200 bg-white p-1 text-xs">{stages.map((item) => <option key={item.key} value={item.key}>{item.label}</option>)}</select></div></article>)}</div></section>)}</div>}</section></main>;
}
