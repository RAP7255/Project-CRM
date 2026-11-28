"use client";

import Link from "next/link";
import { FormEvent, useEffect, useMemo, useState } from "react";

type Company = { id: number; name: string; industry: string | null };
type Contact = { id: number; first_name: string; last_name: string; email: string | null; phone: string | null; title: string | null; company_id: number | null };
type Modal = "contact" | "company" | null;
const api = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

export default function ContactsPage() {
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [companies, setCompanies] = useState<Company[]>([]);
  const [search, setSearch] = useState("");
  const [modal, setModal] = useState<Modal>(null);
  const [message, setMessage] = useState("Loading contacts…");
  const [error, setError] = useState("");

  async function workspace(token: string) {
    const headers = { Authorization: `Bearer ${token}` };
    const [contactResponse, companyResponse] = await Promise.all([fetch(`${api}/contacts`, { headers }), fetch(`${api}/companies`, { headers })]);
    if (!contactResponse.ok || !companyResponse.ok) throw new Error("Could not load contacts");
    setContacts(await contactResponse.json() as Contact[]);
    setCompanies(await companyResponse.json() as Company[]);
  }

  useEffect(() => {
    async function load() {
      const token = localStorage.getItem("ai-crm-token");
      if (!token) { setMessage("Sign in from the Leads workspace to access contacts."); return; }
      try { await workspace(token); setMessage(""); }
      catch (reason) { setMessage(reason instanceof Error ? reason.message : "Could not load contacts"); }
    }
    void load();
  }, []);

  const visible = useMemo(() => contacts.filter((contact) => `${contact.first_name} ${contact.last_name} ${contact.email ?? ""}`.toLowerCase().includes(search.toLowerCase())), [contacts, search]);
  const companyName = (id: number | null) => companies.find((company) => company.id === id)?.name ?? "—";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setError("");
    const token = localStorage.getItem("ai-crm-token"); if (!token || !modal) return;
    const form = new FormData(event.currentTarget);
    const companyId = String(form.get("company_id") ?? "");
    const payload = modal === "company" ? { name: String(form.get("name")).trim(), industry: String(form.get("industry")).trim() || null } : { first_name: String(form.get("first_name")).trim(), last_name: String(form.get("last_name")).trim(), email: String(form.get("email")).trim() || null, phone: String(form.get("phone")).trim() || null, title: String(form.get("title")).trim() || null, company_id: companyId ? Number(companyId) : null };
    try {
      const response = await fetch(`${api}/${modal === "company" ? "companies" : "contacts"}`, { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify(payload) });
      const result = await response.json() as Company | Contact | { detail?: string };
      if (!response.ok) throw new Error("detail" in result ? result.detail : "Could not save record");
      if (modal === "company") setCompanies((items) => [...items, result as Company].sort((a, b) => a.name.localeCompare(b.name)));
      else setContacts((items) => [result as Contact, ...items]);
      setModal(null);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save record"); }
  }

  return <main className="min-h-screen bg-[#f7f8fc] p-5 text-slate-900 md:p-8"><header className="mx-auto mb-8 flex max-w-7xl flex-wrap items-center justify-between gap-4"><div><p className="text-sm font-medium text-indigo-600">Sales workspace</p><h1 className="mt-1 text-3xl font-bold">Contacts & companies</h1></div><nav className="flex gap-2"><Link href="/dashboard" className="soft-button">Dashboard</Link><Link href="/" className="soft-button">Leads</Link><button onClick={() => setModal("company")} className="soft-button">+ Company</button><button onClick={() => setModal("contact")} className="primary-button">+ Contact</button></nav></header><section className="mx-auto max-w-7xl">{error && <p className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}<div className="mb-6 grid gap-4 sm:grid-cols-3"><Card label="Contacts" value={contacts.length}/><Card label="Companies" value={companies.length}/><Card label="Unlinked" value={contacts.filter((contact) => !contact.company_id).length}/></div><section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm"><div className="flex flex-col justify-between gap-4 border-b border-slate-100 p-5 md:flex-row md:items-center"><div><h2 className="font-semibold">People</h2><p className="mt-1 text-sm text-slate-500">The individuals behind your customer relationships.</p></div><input value={search} onChange={(event) => setSearch(event.target.value)} className="input max-w-xs" placeholder="Search contacts" aria-label="Search contacts"/></div>{message ? <p className="p-10 text-center text-slate-500">{message}</p> : <div className="overflow-x-auto"><table className="w-full min-w-[720px] text-left text-sm"><thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400"><tr><th className="px-5 py-4">Contact</th><th className="px-5 py-4">Company</th><th className="px-5 py-4">Role</th><th className="px-5 py-4">Email</th><th className="px-5 py-4">Phone</th></tr></thead><tbody className="divide-y divide-slate-100">{visible.map((contact) => <tr key={contact.id}><td className="px-5 py-4 font-medium">{contact.first_name} {contact.last_name}</td><td className="px-5 py-4 text-slate-600">{companyName(contact.company_id)}</td><td className="px-5 py-4 text-slate-600">{contact.title ?? "—"}</td><td className="px-5 py-4 text-slate-600">{contact.email ?? "—"}</td><td className="px-5 py-4 text-slate-600">{contact.phone ?? "—"}</td></tr>)}{visible.length === 0 && <tr><td colSpan={5} className="px-5 py-16 text-center text-slate-500">No contacts found.</td></tr>}</tbody></table></div>}</section></section>{modal && <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/40 p-4"><div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-2xl"><div className="mb-5 flex justify-between"><div><p className="text-sm font-medium text-indigo-600">{modal === "company" ? "Organisation record" : "Build your relationship map"}</p><h2 className="text-xl font-bold">New {modal}</h2></div><button onClick={() => setModal(null)} className="text-xl text-slate-400">×</button></div><form onSubmit={submit} className="space-y-3">{modal === "company" ? <><input className="input" name="name" required placeholder="Company name" aria-label="Company name"/><input className="input" name="industry" placeholder="Industry" aria-label="Industry"/></> : <><div className="grid grid-cols-2 gap-3"><input className="input" name="first_name" required placeholder="First name" aria-label="First name"/><input className="input" name="last_name" required placeholder="Last name" aria-label="Last name"/></div><input className="input" name="email" type="email" placeholder="Email address" aria-label="Email address"/><input className="input" name="phone" placeholder="Phone" aria-label="Phone"/><input className="input" name="title" placeholder="Job title" aria-label="Job title"/><select className="input bg-white" name="company_id" aria-label="Company"><option value="">No company yet</option>{companies.map((company) => <option key={company.id} value={company.id}>{company.name}</option>)}</select></>}<button className="primary-button w-full">Create {modal}</button></form></div></div>}</main>;
}

function Card({ label, value }: { label: string; value: number }) { return <article className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"><p className="text-sm text-slate-500">{label}</p><p className="mt-1 text-3xl font-bold">{value}</p></article>; }
