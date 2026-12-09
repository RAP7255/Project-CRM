"use client";

import Link from "next/link";
import { DragEvent, FormEvent, useEffect, useMemo, useState } from "react";

import { apiFetch, authToken } from "@/lib/api";
import { useFeedback } from "@/components/ui/feedback";

type Stage = "qualification" | "proposal" | "negotiation" | "won" | "lost";
type SolutionType = "hardware" | "software_licensing" | "cloud" | "cybersecurity" | "managed_services" | "amc_support" | "tender" | "professional_services";
type Opportunity = {
  id: number; name: string; amount: string | null; stage: Stage; probability: number; expected_close_date: string | null;
  solution_type: SolutionType | null; oem_vendor: string | null; sku_reference: string | null; license_seats: number | null;
  contract_term_months: number | null; renewal_date: string | null; tender_due_date: string | null; quote_reference: string | null; gross_margin_percent: string | null;
};
type DealRisk = { opportunity_id: number; risk_level: string; risk_score: number; reasons: string[]; recommended_action: string };
type CalendarItem = {
  kind: "renewal" | "tender"; opportunity_id: number; name: string; date: string; days_until: number; status: string;
  amount: number; owner: string; stage: string; solution_type: SolutionType | null; solution_label: string; oem_vendor: string | null; link: string;
};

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
const openStages: Stage[] = ["qualification", "proposal", "negotiation"];

function toIsoDate(value: FormDataEntryValue | null) {
  const date = String(value ?? "");
  return date ? new Date(`${date}T00:00:00`).toISOString() : null;
}

function toDateInput(value: string | null | undefined) {
  return value ? value.slice(0, 10) : "";
}

function formatDate(value: string | null) {
  return value ? new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" }).format(new Date(value)) : null;
}

function money(amount: string | number | null) {
  return amount === null || amount === "" ? "Value not set" : new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(Number(amount));
}

function payloadFromForm(form: FormData) {
  const nullable = (key: string) => String(form.get(key) ?? "").trim() || null;
  const integer = (key: string) => { const value = nullable(key); return value ? Number(value) : null; };
  return {
    name: String(form.get("name") ?? "").trim(), amount: nullable("amount"), stage: String(form.get("stage")) as Stage,
    probability: Number(form.get("probability")), expected_close_date: toIsoDate(form.get("expected_close_date")),
    solution_type: nullable("solution_type"), oem_vendor: nullable("oem_vendor"), sku_reference: nullable("sku_reference"),
    license_seats: integer("license_seats"), contract_term_months: integer("contract_term_months"),
    renewal_date: toIsoDate(form.get("renewal_date")), tender_due_date: toIsoDate(form.get("tender_due_date")),
    quote_reference: nullable("quote_reference"), gross_margin_percent: nullable("gross_margin_percent"),
  };
}

function DealFields({ deal }: { deal?: Opportunity }) {
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <label className="field-label sm:col-span-2">Deal name<input name="name" required defaultValue={deal?.name ?? ""} className="input" placeholder="e.g. Microsoft 365 E3 renewal — 800 seats" /></label>
      <label className="field-label">Solution type<select name="solution_type" defaultValue={deal?.solution_type ?? "software_licensing"} className="input">{solutions.map((item) => <option key={item.key} value={item.key}>{item.label}</option>)}</select></label>
      <label className="field-label">OEM / vendor<input name="oem_vendor" defaultValue={deal?.oem_vendor ?? ""} className="input" placeholder="Microsoft, Dell, Cisco…" /></label>
      <label className="field-label">Deal value (INR)<input name="amount" type="number" min="0" step="0.01" defaultValue={deal?.amount ?? ""} className="input" /></label>
      <label className="field-label">Probability<input name="probability" type="number" min="0" max="100" defaultValue={deal?.probability ?? 30} className="input" /></label>
      <label className="field-label">Stage<select name="stage" defaultValue={deal?.stage ?? "qualification"} className="input">{stages.map((item) => <option key={item.key} value={item.key}>{item.label}</option>)}</select></label>
      <label className="field-label">Expected close<input name="expected_close_date" type="date" defaultValue={toDateInput(deal?.expected_close_date)} className="input" /></label>
      <label className="field-label">SKU / product bundle<input name="sku_reference" defaultValue={deal?.sku_reference ?? ""} className="input" placeholder="SKU or product bundle" /></label>
      <label className="field-label">Quote reference<input name="quote_reference" defaultValue={deal?.quote_reference ?? ""} className="input" placeholder="QT-2026-…" /></label>
      <label className="field-label">Licence / device seats<input name="license_seats" type="number" min="1" defaultValue={deal?.license_seats ?? ""} className="input" /></label>
      <label className="field-label">Contract term (months)<input name="contract_term_months" type="number" min="1" max="120" defaultValue={deal?.contract_term_months ?? ""} className="input" /></label>
      <label className="field-label">Renewal date<input name="renewal_date" type="date" defaultValue={toDateInput(deal?.renewal_date)} className="input" /></label>
      <label className="field-label">Tender deadline<input name="tender_due_date" type="date" defaultValue={toDateInput(deal?.tender_due_date)} className="input" /></label>
      <label className="field-label">Gross margin %<input name="gross_margin_percent" type="number" min="0" max="100" step="0.01" defaultValue={deal?.gross_margin_percent ?? ""} className="input" /></label>
    </div>
  );
}

export default function PipelinePage() {
  const { prompt, toast } = useFeedback();
  const [deals, setDeals] = useState<Opportunity[]>([]);
  const [risks, setRisks] = useState<Record<number, DealRisk>>({});
  const [calendar, setCalendar] = useState<CalendarItem[]>([]);
  const [message, setMessage] = useState("Loading solution pipeline…");
  const [error, setError] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [editing, setEditing] = useState<Opportunity | null>(null);
  const [search, setSearch] = useState("");
  const [solutionFilter, setSolutionFilter] = useState("");
  const [oemFilter, setOemFilter] = useState("");
  const [highlightId, setHighlightId] = useState<number | null>(null);

  async function load() {
    const [dealResult, riskResult, calendarResult] = await Promise.all([
      apiFetch<Opportunity[]>("/opportunities?limit=100"),
      apiFetch<{ items: DealRisk[] }>("/ai/deal-risks?limit=100").catch(() => ({ items: [] as DealRisk[] })),
      apiFetch<CalendarItem[]>("/opportunities/renewals?days=180").catch(() => [] as CalendarItem[]),
    ]);
    setDeals(dealResult);
    setRisks(Object.fromEntries(riskResult.items.map((risk) => [risk.opportunity_id, risk])));
    setCalendar(calendarResult);
  }

  useEffect(() => {
    async function initialize() {
      if (!authToken()) { setMessage("Sign in to view the solution pipeline."); return; }
      try {
        await load();
        const requested = Number(new URLSearchParams(window.location.search).get("deal"));
        if (Number.isFinite(requested) && requested > 0) setHighlightId(requested);
        setMessage("");
      } catch (reason) {
        setMessage(reason instanceof Error ? reason.message : "Could not load pipeline");
      }
    }
    void initialize();
  }, []);

  useEffect(() => {
    if (highlightId === null) return;
    const card = document.getElementById(`deal-${highlightId}`);
    if (card) card.scrollIntoView({ behavior: "smooth", block: "center" });
  }, [deals, highlightId]);

  const filteredDeals = useMemo(() => {
    const term = search.trim().toLowerCase();
    const oem = oemFilter.trim().toLowerCase();
    return deals.filter((deal) => {
      if (solutionFilter && deal.solution_type !== solutionFilter) return false;
      if (oem && !(deal.oem_vendor ?? "").toLowerCase().includes(oem)) return false;
      if (term && !`${deal.name} ${deal.sku_reference ?? ""} ${deal.quote_reference ?? ""}`.toLowerCase().includes(term)) return false;
      return true;
    });
  }, [deals, oemFilter, search, solutionFilter]);

  const openDeals = filteredDeals.filter((deal) => openStages.includes(deal.stage));
  const solutionDeals = openDeals.filter((deal) => deal.solution_type);
  const margins = solutionDeals.map((deal) => Number(deal.gross_margin_percent)).filter((value) => Number.isFinite(value) && value > 0);
  const avgMargin = margins.length ? (margins.reduce((sum, value) => sum + value, 0) / margins.length).toFixed(1) : "—";
  const renewals90 = calendar.filter((item) => item.kind === "renewal" && item.days_until >= 0 && item.days_until <= 90).length;
  const tenders30 = calendar.filter((item) => item.kind === "tender" && item.days_until >= 0 && item.days_until <= 30).length;
  const solutionLabel = (type: SolutionType | null) => solutions.find((item) => item.key === type)?.label ?? "General solution";
  const value = (stage: Stage) => filteredDeals.filter((deal) => deal.stage === stage).reduce((sum, deal) => sum + Number(deal.amount ?? 0), 0);

  async function moveDeal(deal: Opportunity, stage: Stage) {
    if (!authToken() || stage === deal.stage) return;
    let lostReason: string | null = null;
    if (stage === "lost") {
      lostReason = await prompt({
        title: "Mark this deal as lost?",
        description: "A short reason helps reporting and manager reviews. You can leave it blank if the reason is not known yet.",
        label: "Lost reason (optional)",
        placeholder: "e.g. Budget deferred to next quarter",
        required: false,
        confirmLabel: "Mark lost",
      });
      if (lostReason === null) return;
    }
    try {
      await apiFetch(`/opportunities/${deal.id}`, {
        method: "PATCH",
        body: JSON.stringify({ stage, ...(lostReason ? { lost_reason: lostReason } : {}) }),
      });
      setDeals((current) => current.map((item) => item.id === deal.id ? { ...item, stage } : item));
      setError("");
      toast({ title: "Deal moved", description: `${deal.name} is now ${stage}.`, tone: "success" });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update deal stage.");
    }
  }

  async function createDeal(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!authToken()) return;
    setError("");
    const form = new FormData(event.currentTarget);
    try {
      const result = await apiFetch<Opportunity>("/opportunities", { method: "POST", body: JSON.stringify(payloadFromForm(form)) });
      setDeals((current) => [result, ...current]);
      setShowForm(false);
      await load();
      toast({ title: "Deal created", description: result.name, tone: "success" });
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not create opportunity"); }
  }

  async function updateDeal(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editing || !authToken()) return;
    setError("");
    const form = new FormData(event.currentTarget);
    try {
      const result = await apiFetch<Opportunity>(`/opportunities/${editing.id}`, { method: "PATCH", body: JSON.stringify(payloadFromForm(form)) });
      setDeals((current) => current.map((item) => item.id === editing.id ? result : item));
      setEditing(null);
      await load();
      toast({ title: "Deal updated", description: result.name, tone: "success" });
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not update opportunity"); }
  }

  return (
    <main className="min-h-screen bg-app p-5 text-slate-900 md:p-8">
      <header className="mx-auto mb-8 flex max-w-[1500px] flex-wrap items-center justify-between gap-4">
        <div><p className="text-sm font-medium text-indigo-600">IT solutions & software distribution</p><h1 className="mt-1 text-3xl font-bold">Solution pipeline</h1></div>
        <nav className="flex gap-2"><Link href="/dashboard" className="soft-button">Dashboard</Link><Link href="/" className="soft-button">Leads</Link><button onClick={() => setShowForm(true)} className="primary-button">+ Solution deal</button></nav>
      </header>

      <section className="mx-auto max-w-[1500px]">
        {error && <p className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}

        <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
          <Metric label="Open pipeline" value={money(openDeals.reduce((sum, deal) => sum + Number(deal.amount ?? 0), 0))} hint={`${openDeals.length} open deal(s)`} />
          <Metric label="Solution deals" value={String(solutionDeals.length)} hint={money(solutionDeals.reduce((sum, deal) => sum + Number(deal.amount ?? 0), 0))} />
          <Metric label="Renewals due (90d)" value={String(renewals90)} hint={`${calendar.filter((item) => item.kind === "renewal" && item.days_until < 0).length} overdue`} />
          <Metric label="Tenders due (30d)" value={String(tenders30)} hint={`${calendar.filter((item) => item.kind === "tender" && item.days_until < 0).length} overdue`} />
          <Metric label="Average gross margin" value={avgMargin === "—" ? avgMargin : `${avgMargin}%`} hint={`${margins.filter((value) => value < 10).length} below 10%`} />
        </div>

        <div className="mb-6 rounded-2xl border border-slate-200 bg-surface p-4 shadow-sm">
          <div className="grid gap-3 md:grid-cols-[1fr_220px_220px_auto]">
            <input value={search} onChange={(event) => setSearch(event.target.value)} className="input" placeholder="Search deal, SKU, or quote reference" aria-label="Search solution deals" />
            <select value={solutionFilter} onChange={(event) => setSolutionFilter(event.target.value)} className="input bg-surface" aria-label="Filter by solution type">
              <option value="">All solution types</option>
              {solutions.map((item) => <option key={item.key} value={item.key}>{item.label}</option>)}
            </select>
            <input value={oemFilter} onChange={(event) => setOemFilter(event.target.value)} className="input" placeholder="Filter by OEM" aria-label="Filter by OEM" />
            <button onClick={() => { setSearch(""); setSolutionFilter(""); setOemFilter(""); }} className="soft-button">Clear</button>
          </div>
          <p className="mt-2 text-xs text-slate-500">Showing {filteredDeals.length} of {deals.length} deal(s). Drag a card between columns to update its stage.</p>
        </div>

        <section className="mb-6 rounded-2xl border border-slate-200 bg-surface shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 p-4">
            <div><h2 className="font-semibold">Renewals & tender deadlines</h2><p className="mt-1 text-xs text-slate-500">Next 180 days, scoped to the records you can see.</p></div>
            <span className="rounded-full bg-amber-50 px-2.5 py-1 text-xs font-semibold text-amber-700">{calendar.length} item(s)</span>
          </div>
          {calendar.length === 0 ? (
            <p className="p-6 text-sm text-slate-500">No renewals or tender deadlines in the next 180 days.</p>
          ) : (
            <div className="divide-y divide-slate-100">
              {calendar.slice(0, 8).map((item) => (
                <div key={`${item.kind}-${item.opportunity_id}-${item.date}`} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm">
                  <div className="min-w-0">
                    <p className="font-medium text-slate-900">{item.kind === "renewal" ? "Renewal" : "Tender"} · {item.name}</p>
                    <p className="text-xs text-slate-500">{item.solution_label}{item.oem_vendor ? ` · ${item.oem_vendor}` : ""} · {item.owner}</p>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="text-xs text-slate-500">{formatDate(item.date)} · {money(item.amount)}</span>
                    <span className={`rounded-full px-2 py-1 text-[10px] font-semibold uppercase ${item.days_until < 0 ? "bg-rose-100 text-rose-700" : item.days_until <= 30 ? "bg-amber-100 text-amber-700" : "bg-sky-100 text-sky-700"}`}>
                      {item.days_until < 0 ? `${Math.abs(item.days_until)}d overdue` : `${item.days_until}d left`}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        {message ? <div className="rounded-2xl border border-slate-200 bg-surface p-10 text-center text-slate-500">{message}</div> : (
          <div className="grid gap-4 xl:grid-cols-5">{stages.map(({ key, label }) => (
            <section key={key} onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); const deal = deals.find((item) => item.id === Number(event.dataTransfer.getData("opportunity-id"))); if (deal) void moveDeal(deal, key); }} className="min-h-96 rounded-2xl border border-slate-200 bg-slate-100/70 p-3">
              <div className="mb-3 flex items-center justify-between px-1"><div><h2 className="font-semibold">{label}</h2><p className="mt-1 text-xs text-slate-500">{money(value(key))}</p></div><span className="grid h-6 min-w-6 place-items-center rounded-full bg-surface text-xs text-slate-500">{filteredDeals.filter((deal) => deal.stage === key).length}</span></div>
              <div className="space-y-3">{filteredDeals.filter((deal) => deal.stage === key).map((deal) => {
                const risk = risks[deal.id];
                return <article id={`deal-${deal.id}`} draggable onDragStart={(event: DragEvent<HTMLElement>) => event.dataTransfer.setData("opportunity-id", String(deal.id))} key={deal.id} className={`cursor-grab rounded-xl bg-surface p-4 shadow-sm active:cursor-grabbing ${highlightId === deal.id ? "ring-2 ring-indigo-500 ring-offset-2" : ""}`}>
                  <div className="flex items-start justify-between gap-2">
                    <h3 className="font-semibold leading-snug">{deal.name}</h3>
                    {risk && <span title={risk.reasons.join(" ")} className={`rounded-full px-2 py-1 text-[10px] font-semibold uppercase ${risk.risk_level === "high" ? "bg-rose-100 text-rose-700" : "bg-amber-100 text-amber-700"}`}>{risk.risk_level} risk</span>}
                  </div>
                  <p className="mt-2 text-sm font-medium text-slate-700">{money(deal.amount)}</p>
                  <p className="mt-1 text-xs text-indigo-700">{solutionLabel(deal.solution_type)}</p>
                  <div className="mt-3 space-y-1 text-xs text-slate-500">
                    {deal.oem_vendor && <p>OEM: {deal.oem_vendor}</p>}
                    {deal.sku_reference && <p>SKU: {deal.sku_reference}</p>}
                    {deal.license_seats && <p>{deal.license_seats.toLocaleString("en-IN")} seats</p>}
                    {deal.renewal_date && <p>Renewal: {formatDate(deal.renewal_date)}</p>}
                    {deal.tender_due_date && <p>Tender due: {formatDate(deal.tender_due_date)}</p>}
                    {deal.gross_margin_percent && <p>Margin: {deal.gross_margin_percent}%</p>}
                  </div>
                  {risk && <p className="mt-3 rounded-lg bg-slate-50 px-2 py-1.5 text-[11px] text-slate-600">{risk.recommended_action}</p>}
                  <div className="mt-3 flex items-center gap-2">
                    <select aria-label={`Move ${deal.name}`} value={deal.stage} onChange={(event) => void moveDeal(deal, event.target.value as Stage)} className="min-w-0 flex-1 rounded-lg border border-slate-200 bg-surface px-2 py-1.5 text-xs">{stages.map((item) => <option key={item.key} value={item.key}>{item.label}</option>)}</select>
                    <button onClick={() => setEditing(deal)} className="rounded-lg border border-slate-200 px-2 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50">Edit</button>
                  </div>
                </article>;
              })}</div>
            </section>
          ))}</div>
        )}
      </section>

      {showForm && <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/40 p-4"><form onSubmit={createDeal} className="mx-auto my-8 max-w-3xl rounded-2xl bg-surface p-6 shadow-xl"><div className="mb-6 flex items-start justify-between gap-4"><div><p className="text-sm font-medium text-indigo-600">IT distribution opportunity</p><h2 className="text-xl font-bold">Create solution deal</h2></div><button type="button" onClick={() => setShowForm(false)} className="soft-button">Cancel</button></div><DealFields /><button className="primary-button mt-6" type="submit">Create solution deal</button></form></div>}

      {editing && <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/40 p-4"><form onSubmit={updateDeal} className="mx-auto my-8 max-w-3xl rounded-2xl bg-surface p-6 shadow-xl"><div className="mb-6 flex items-start justify-between gap-4"><div><p className="text-sm font-medium text-indigo-600">Update solution metadata</p><h2 className="text-xl font-bold">Edit solution deal</h2></div><button type="button" onClick={() => setEditing(null)} className="soft-button">Cancel</button></div><DealFields deal={editing} /><button className="primary-button mt-6" type="submit">Save changes</button></form></div>}
    </main>
  );
}

function Metric({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <article className="rounded-2xl border border-slate-200 bg-surface p-4 shadow-sm">
      <p className="text-xs text-slate-500">{label}</p>
      <p className="mt-1 text-xl font-bold tracking-tight">{value}</p>
      <p className="mt-1 text-[11px] text-slate-400">{hint}</p>
    </article>
  );
}
