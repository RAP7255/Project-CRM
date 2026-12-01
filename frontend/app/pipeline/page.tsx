"use client";

import Link from "next/link";
import { DragEvent, FormEvent, useEffect, useState } from "react";

type Stage = "qualification" | "proposal" | "negotiation" | "won" | "lost";
type Opportunity = { id: number; name: string; amount: string | null; stage: Stage; probability: number; expected_close_date: string | null };
type DealRisk = { opportunity_id: number; risk_level: string; risk_score: number; reasons: string[]; recommended_action: string };
const api = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";
const stages: { key: Stage; label: string }[] = [{ key: "qualification", label: "Qualified" }, { key: "proposal", label: "Proposal" }, { key: "negotiation", label: "Negotiation" }, { key: "won", label: "Won" }, { key: "lost", label: "Lost" }];

export default function PipelinePage() {
  const [deals, setDeals] = useState<Opportunity[]>([]);
  const [risks, setRisks] = useState<Record<number, DealRisk>>({});
  const [message, setMessage] = useState("Loading pipeline…");
  const [error, setError] = useState("");
  const [showForm, setShowForm] = useState(false);

  async function load(token: string) {
    const headers = { Authorization: `Bearer ${token}` };
    const [response, riskResponse] = await Promise.all([
      fetch(`${api}/opportunities`, { headers }),
      fetch(`${api}/ai/deal-risks?limit=100`, { headers }),
    ]);
    if (!response.ok) throw new Error("Could not load the pipeline");
    setDeals(await response.json() as Opportunity[]);
    if (riskResponse.ok) {
      const result = await riskResponse.json() as { items: DealRisk[] };
      setRisks(Object.fromEntries(result.items.map((risk) => [risk.opportunity_id, risk])));
    }
  }

  useEffect(() => { async function initialize() { const token = localStorage.getItem("ai-crm-token"); if (!token) { setMessage("Sign in from the Leads workspace to view your pipeline."); return; } try { await load(token); setMessage(""); } catch (reason) { setMessage(reason instanceof Error ? reason.message : "Could not load pipeline"); } } void initialize(); }, []);

  async function moveDeal(deal: Opportunity, stage: Stage) {
    const token = localStorage.getItem("ai-crm-token"); if (!token || stage === deal.stage) return;
    const lostReason = stage === "lost" ? window.prompt("Why was this deal lost? (optional)") : null;
    const response = await fetch(`${api}/opportunities/${deal.id}`, { method: "PATCH", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify({ stage, ...(lostReason ? { lost_reason: lostReason } : {}) }) });
    if (response.ok) setDeals((current) => current.map((item) => item.id === deal.id ? { ...item, stage } : item)); else setError("Could not update deal stage.");
  }

  async function createDeal(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const token = localStorage.getItem("ai-crm-token"); if (!token) return; setError("");
    const form = new FormData(event.currentTarget);
    const closeDate = String(form.get("expected_close_date") ?? "");
    const payload = { name: String(form.get("name")).trim(), amount: String(form.get("amount")).trim() || null, stage: String(form.get("stage")) as Stage, probability: Number(form.get("probability")), expected_close_date: closeDate ? new Date(closeDate).toISOString() : null };
    try { const response = await fetch(`${api}/opportunities`, { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify(payload) }); const result = await response.json() as Opportunity | { detail?: string }; if (!response.ok) throw new Error("detail" in result ? result.detail : "Could not create opportunity"); setDeals((current) => [result as Opportunity, ...current]); setShowForm(false); } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not create opportunity"); }
  }

  function drop(event: DragEvent<HTMLElement>, stage: Stage) { event.preventDefault(); const id = Number(event.dataTransfer.getData("opportunity-id")); const deal = deals.find((item) => item.id === id); if (deal) void moveDeal(deal, stage); }
  const money = (amount: string | null) => amount ? new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(Number(amount)) : "Value not set";
  const value = (stage: Stage) => deals.filter((deal) => deal.stage === stage).reduce((sum, deal) => sum + Number(deal.amount ?? 0), 0);

  return <main className="min-h-screen bg-[#f7f8fc] p-5 text-slate-900 md:p-8"><header className="mx-auto mb-8 flex max-w-[1500px] flex-wrap items-center justify-between gap-4"><div><p className="text-sm font-medium text-indigo-600">Sales workspace</p><h1 className="mt-1 text-3xl font-bold">Opportunity pipeline</h1></div><nav className="flex gap-2"><Link href="/dashboard" className="soft-button">Dashboard</Link><Link href="/" className="soft-button">Leads</Link><button onClick={() => setShowForm(true)} className="primary-button">+ Opportunity</button></nav></header><section className="mx-auto max-w-[1500px]">{error && <p className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}<div className="mb-6 rounded-2xl border border-indigo-100 bg-indigo-50 px-5 py-4 text-sm text-indigo-900">Drag a deal between columns or use its stage selector. Changes are saved immediately.</div>{message ? <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center text-slate-500">{message}</div> : <div className="grid gap-4 xl:grid-cols-5">{stages.map(({ key, label }) => <section key={key} onDragOver={(event) => event.preventDefault()} onDrop={(event) => drop(event, key)} className="min-h-96 rounded-2xl border border-slate-200 bg-slate-100/70 p-3"><div className="mb-3 flex items-center justify-between px-1"><div><h2 className="font-semibold">{label}</h2><p className="mt-1 text-xs text-slate-500">{money(String(value(key)))}</p></div><span className="grid h-6 min-w-6 place-items-center rounded-full bg-white text-xs text-slate-500">{deals.filter((deal) => deal.stage === key).length}</span></div><div className="space-y-3">{deals.filter((deal) => deal.stage === key).map((deal) => <article draggable onDragStart={(event) => event.dataTransfer.setData("opportunity-id", String(deal.id))} key={deal.id} className="cursor-grab rounded-xl bg-white p-4 shadow-sm active:cursor-grabbing"><div className="flex items-start justify-between gap-2"><p className="font-semibold">{deal.name}</p>{risks[deal.id] && <span title={`${risks[deal.id].recommended_action}. ${risks[deal.id].reasons.join(" ")}`} className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold ${risks[deal.id].risk_level === "high" ? "bg-rose-50 text-rose-700" : "bg-amber-50 text-amber-700"}`}>{risks[deal.id].risk_level === "high" ? "At risk" : "Watch"}</span>}</div><p className="mt-2 text-sm text-slate-500">{money(deal.amount)}</p>{deal.expected_close_date && <p className="mt-2 text-xs text-slate-400">Close {new Date(deal.expected_close_date).toLocaleDateString()}</p>}<div className="mt-4 flex items-center justify-between"><span className="text-xs font-medium text-indigo-600">{deal.probability}% likely</span><select aria-label={`Move ${deal.name}`} value={deal.stage} onChange={(event) => void moveDeal(deal, event.target.value as Stage)} className="rounded-lg border border-slate-200 bg-white p-1 text-xs">{stages.map((item) => <option key={item.key} value={item.key}>{item.label}</option>)}</select></div></article>)}</div></section>)}</div>}</section>{showForm && <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/40 p-4"><div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-2xl"><div className="mb-5 flex justify-between"><div><p className="text-sm font-medium text-indigo-600">Build your pipeline</p><h2 className="text-xl font-bold">New opportunity</h2></div><button onClick={() => setShowForm(false)} className="text-xl text-slate-400">×</button></div><form onSubmit={createDeal} className="space-y-3"><input className="input" name="name" placeholder="Opportunity name" aria-label="Opportunity name" required/><input className="input" name="amount" aria-label="Deal value" type="number" min="0" step="0.01" placeholder="Deal value (₹)"/><div className="grid grid-cols-2 gap-3"><select className="input bg-white" name="stage" defaultValue="qualification" aria-label="Stage">{stages.map((stage) => <option key={stage.key} value={stage.key}>{stage.label}</option>)}</select><input className="input" name="probability" type="number" min="0" max="100" defaultValue="25" aria-label="Probability"/></div><label className="field-label">Expected close date<input className="input" name="expected_close_date" type="date"/></label><button className="primary-button w-full">Create opportunity</button></form></div></div>}</main>;
}
