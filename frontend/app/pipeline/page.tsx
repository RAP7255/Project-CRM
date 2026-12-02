"use client";

import Link from "next/link";
import { DragEvent, FormEvent, useEffect, useState } from "react";

type Stage = "qualification" | "proposal" | "negotiation" | "won" | "lost";
type SolutionType = "hardware" | "software_licensing" | "cloud" | "cybersecurity" | "managed_services" | "amc_support" | "tender" | "professional_services";
type Opportunity = {
  id: number; name: string; amount: string | null; stage: Stage; probability: number; expected_close_date: string | null;
  solution_type: SolutionType | null; oem_vendor: string | null; sku_reference: string | null; license_seats: number | null;
  contract_term_months: number | null; renewal_date: string | null; tender_due_date: string | null; quote_reference: string | null; gross_margin_percent: string | null;
};
type DealRisk = { opportunity_id: number; risk_level: string; risk_score: number; reasons: string[]; recommended_action: string };

const api = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";
const stages: { key: Stage; label: string }[] = [
  { key: "qualification", label: "Qualified" }, { key: "proposal", label: "Proposal" },
  { key: "negotiation", label: "Negotiation" }, { key: "won", label: "Won" }, { key: "lost", label: "Lost" },
];
const solutions: { key: SolutionType; label: string }[] = [
  { key: "hardware", label: "Hardware & devices" }, { key: "software_licensing", label: "Software licensing" },
  { key: "cloud", label: "Cloud services" }, { key: "cybersecurity", label: "Cybersecurity" },
  { key: "managed_services", label: "Managed services" }, { key: "amc_support", label: "AMC & support" },
  { key: "tender", label: "Tender / RFP" }, { key: "professional_services", label: "Professional services" },
];

function toIsoDate(value: FormDataEntryValue | null) {
  const date = String(value ?? "");
  return date ? new Date(`${date}T00:00:00`).toISOString() : null;
}

function formatDate(value: string | null) {
  return value ? new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" }).format(new Date(value)) : null;
}

export default function PipelinePage() {
  const [deals, setDeals] = useState<Opportunity[]>([]);
  const [risks, setRisks] = useState<Record<number, DealRisk>>({});
  const [message, setMessage] = useState("Loading solution pipeline…");
  const [error, setError] = useState("");
  const [showForm, setShowForm] = useState(false);

  async function load(token: string) {
    const headers = { Authorization: `Bearer ${token}` };
    const [response, riskResponse] = await Promise.all([fetch(`${api}/opportunities`, { headers }), fetch(`${api}/ai/deal-risks?limit=100`, { headers })]);
    if (!response.ok) throw new Error("Could not load the solution pipeline");
    setDeals(await response.json() as Opportunity[]);
    if (riskResponse.ok) {
      const result = await riskResponse.json() as { items: DealRisk[] };
      setRisks(Object.fromEntries(result.items.map((risk) => [risk.opportunity_id, risk])));
    }
  }

  useEffect(() => {
    async function initialize() {
      const token = localStorage.getItem("ai-crm-token");
      if (!token) { setMessage("Sign in to view the solution pipeline."); return; }
      try {
        await load(token);
        setMessage("");
      } catch (reason) {
        setMessage(reason instanceof Error ? reason.message : "Could not load pipeline");
      }
    }
    void initialize();
  }, []);

  async function moveDeal(deal: Opportunity, stage: Stage) {
    const token = localStorage.getItem("ai-crm-token");
    if (!token || stage === deal.stage) return;
    const lostReason = stage === "lost" ? window.prompt("Why was this solution deal lost? (optional)") : null;
    const response = await fetch(`${api}/opportunities/${deal.id}`, {
      method: "PATCH", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({ stage, ...(lostReason ? { lost_reason: lostReason } : {}) }),
    });
    if (response.ok) setDeals((current) => current.map((item) => item.id === deal.id ? { ...item, stage } : item));
    else setError("Could not update deal stage.");
  }

  async function createDeal(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const token = localStorage.getItem("ai-crm-token");
    if (!token) return;
    setError("");
    const form = new FormData(event.currentTarget);
    const nullable = (key: string) => String(form.get(key) ?? "").trim() || null;
    const integer = (key: string) => { const value = nullable(key); return value ? Number(value) : null; };
    const payload = {
      name: String(form.get("name") ?? "").trim(), amount: nullable("amount"), stage: String(form.get("stage")) as Stage,
      probability: Number(form.get("probability")), expected_close_date: toIsoDate(form.get("expected_close_date")),
      solution_type: nullable("solution_type"), oem_vendor: nullable("oem_vendor"), sku_reference: nullable("sku_reference"),
      license_seats: integer("license_seats"), contract_term_months: integer("contract_term_months"),
      renewal_date: toIsoDate(form.get("renewal_date")), tender_due_date: toIsoDate(form.get("tender_due_date")),
      quote_reference: nullable("quote_reference"), gross_margin_percent: nullable("gross_margin_percent"),
    };
    try {
      const response = await fetch(`${api}/opportunities`, { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify(payload) });
      const result = await response.json() as Opportunity | { detail?: string };
      if (!response.ok) throw new Error("detail" in result ? result.detail : "Could not create opportunity");
      setDeals((current) => [result as Opportunity, ...current]);
      setShowForm(false);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not create opportunity"); }
  }

  const money = (amount: string | null) => amount ? new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(Number(amount)) : "Value not set";
  const value = (stage: Stage) => deals.filter((deal) => deal.stage === stage).reduce((sum, deal) => sum + Number(deal.amount ?? 0), 0);
  const solutionLabel = (type: SolutionType | null) => solutions.find((item) => item.key === type)?.label ?? "General solution";

  return (
    <main className="min-h-screen bg-[#f7f8fc] p-5 text-slate-900 md:p-8">
      <header className="mx-auto mb-8 flex max-w-[1500px] flex-wrap items-center justify-between gap-4">
        <div><p className="text-sm font-medium text-indigo-600">IT solutions & software distribution</p><h1 className="mt-1 text-3xl font-bold">Solution pipeline</h1></div>
        <nav className="flex gap-2"><Link href="/dashboard" className="soft-button">Dashboard</Link><Link href="/" className="soft-button">Leads</Link><button onClick={() => setShowForm(true)} className="primary-button">+ Solution deal</button></nav>
      </header>
      <section className="mx-auto max-w-[1500px]">
        {error && <p className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}
        <div className="mb-6 rounded-2xl border border-indigo-100 bg-indigo-50 px-5 py-4 text-sm text-indigo-900">
          Track hardware, software licences, cloud, security, AMC, managed-services and tender opportunities. Drag a deal between columns to update its stage.
        </div>
        {message ? <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center text-slate-500">{message}</div> : (
          <div className="grid gap-4 xl:grid-cols-5">{stages.map(({ key, label }) => (
            <section key={key} onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); const deal = deals.find((item) => item.id === Number(event.dataTransfer.getData("opportunity-id"))); if (deal) void moveDeal(deal, key); }} className="min-h-96 rounded-2xl border border-slate-200 bg-slate-100/70 p-3">
              <div className="mb-3 flex items-center justify-between px-1"><div><h2 className="font-semibold">{label}</h2><p className="mt-1 text-xs text-slate-500">{money(String(value(key)))}</p></div><span className="grid h-6 min-w-6 place-items-center rounded-full bg-white text-xs text-slate-500">{deals.filter((deal) => deal.stage === key).length}</span></div>
              <div className="space-y-3">{deals.filter((deal) => deal.stage === key).map((deal) => {
                const risk = risks[deal.id];
                return <article draggable onDragStart={(event: DragEvent<HTMLElement>) => event.dataTransfer.setData("opportunity-id", String(deal.id))} key={deal.id} className="cursor-grab rounded-xl bg-white p-4 shadow-sm active:cursor-grabbing">
                  <div className="flex items-start justify-between gap-2"><h3 className="font-semibold leading-snug">{deal.name}</h3>{risk && <span className={`rounded-full px-2 py-1 text-[10px] font-semibold uppercase ${risk.risk_level === "high" ? "bg-rose-100 text-rose-700" : "bg-amber-100 text-amber-700"}`}>{risk.risk_level} risk</span>}</div>
                  <p className="mt-2 text-sm font-medium text-slate-700">{money(deal.amount)}</p><p className="mt-1 text-xs text-indigo-700">{solutionLabel(deal.solution_type)}</p>
                  <div className="mt-3 space-y-1 text-xs text-slate-500">{deal.oem_vendor && <p>OEM: {deal.oem_vendor}</p>}{deal.sku_reference && <p>SKU: {deal.sku_reference}</p>}{deal.license_seats && <p>{deal.license_seats.toLocaleString("en-IN")} seats</p>}{deal.renewal_date && <p>Renewal: {formatDate(deal.renewal_date)}</p>}{deal.tender_due_date && <p>Tender due: {formatDate(deal.tender_due_date)}</p>}</div>
                  <select aria-label={`Move ${deal.name}`} value={deal.stage} onChange={(event) => void moveDeal(deal, event.target.value as Stage)} className="mt-4 w-full rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs">{stages.map((item) => <option key={item.key} value={item.key}>{item.label}</option>)}</select>
                </article>;
              })}</div>
            </section>
          ))}</div>
        )}
      </section>
      {showForm && <div className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/40 p-4"><form onSubmit={createDeal} className="mx-auto my-8 max-w-3xl rounded-2xl bg-white p-6 shadow-xl"><div className="mb-6 flex items-start justify-between gap-4"><div><p className="text-sm font-medium text-indigo-600">IT distribution opportunity</p><h2 className="text-xl font-bold">Create solution deal</h2></div><button type="button" onClick={() => setShowForm(false)} className="soft-button">Cancel</button></div><div className="grid gap-4 sm:grid-cols-2">
        <label className="field-label sm:col-span-2">Deal name<input name="name" required className="input" placeholder="e.g. Microsoft 365 E3 renewal — 800 seats" /></label>
        <label className="field-label">Solution type<select name="solution_type" defaultValue="software_licensing" className="input">{solutions.map((item) => <option key={item.key} value={item.key}>{item.label}</option>)}</select></label>
        <label className="field-label">OEM / vendor<input name="oem_vendor" className="input" placeholder="Microsoft, Dell, Cisco…" /></label>
        <label className="field-label">Deal value (INR)<input name="amount" type="number" min="0" step="0.01" className="input" /></label>
        <label className="field-label">Probability<input name="probability" type="number" min="0" max="100" defaultValue="30" className="input" /></label>
        <label className="field-label">Stage<select name="stage" defaultValue="qualification" className="input">{stages.map((item) => <option key={item.key} value={item.key}>{item.label}</option>)}</select></label>
        <label className="field-label">Expected close<input name="expected_close_date" type="date" className="input" /></label>
        <label className="field-label">SKU / quote reference<input name="sku_reference" className="input" placeholder="SKU or product bundle" /></label>
        <label className="field-label">Quote reference<input name="quote_reference" className="input" placeholder="QT-2026-…" /></label>
        <label className="field-label">Licence / device seats<input name="license_seats" type="number" min="1" className="input" /></label>
        <label className="field-label">Contract term (months)<input name="contract_term_months" type="number" min="1" max="120" className="input" /></label>
        <label className="field-label">Renewal date<input name="renewal_date" type="date" className="input" /></label>
        <label className="field-label">Tender deadline<input name="tender_due_date" type="date" className="input" /></label>
        <label className="field-label">Gross margin %<input name="gross_margin_percent" type="number" min="0" max="100" step="0.01" className="input" /></label>
      </div><button className="primary-button mt-6" type="submit">Create solution deal</button></form></div>}
    </main>
  );
}
