"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";

import { apiFetch, authToken } from "@/lib/api";

type Company = {
  id: number;
  name: string;
  website: string | null;
  industry: string | null;
  phone: string | null;
  address: string | null;
};
type Contact = {
  id: number;
  first_name: string;
  last_name: string;
  email: string | null;
  phone: string | null;
  title: string | null;
  company_id: number | null;
};

type ContactModal = { mode: "create" } | { mode: "edit"; contact: Contact } | null;
type CompanyModal = { mode: "create" } | { mode: "edit"; company: Company } | null;

export default function ContactsPage() {
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [companies, setCompanies] = useState<Company[]>([]);
  const [search, setSearch] = useState("");
  const [contactModal, setContactModal] = useState<ContactModal>(null);
  const [companyModal, setCompanyModal] = useState<CompanyModal>(null);
  const [message, setMessage] = useState("Loading contacts…");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    if (!authToken()) {
      setMessage("Sign in from the Leads workspace to access contacts.");
      return;
    }
    try {
      const [contactResult, companyResult] = await Promise.all([
        apiFetch<Contact[]>("/contacts"),
        apiFetch<Company[]>("/companies"),
      ]);
      setContacts(contactResult);
      setCompanies(companyResult);
      setMessage("");
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not load contacts.");
    }
  }, []);

  useEffect(() => { const timer = window.setTimeout(() => void load(), 0); return () => window.clearTimeout(timer); }, [load]);

  const visible = useMemo(() => {
    const term = search.trim().toLowerCase();
    return contacts.filter((contact) => `${contact.first_name} ${contact.last_name} ${contact.email ?? ""}`.toLowerCase().includes(term));
  }, [contacts, search]);
  const companyName = (id: number | null) => companies.find((company) => company.id === id)?.name ?? "—";

  async function saveContact(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!contactModal) return;
    const form = new FormData(event.currentTarget);
    const companyId = String(form.get("company_id") ?? "");
    const payload = {
      first_name: String(form.get("first_name") ?? "").trim(),
      last_name: String(form.get("last_name") ?? "").trim(),
      email: String(form.get("email") ?? "").trim() || null,
      phone: String(form.get("phone") ?? "").trim() || null,
      title: String(form.get("title") ?? "").trim() || null,
      company_id: companyId ? Number(companyId) : null,
    };
    setSaving(true);
    setError("");
    try {
      if (contactModal.mode === "edit") {
        const result = await apiFetch<Contact>(`/contacts/${contactModal.contact.id}`, { method: "PATCH", body: JSON.stringify(payload) });
        setContacts((items) => items.map((item) => item.id === result.id ? result : item));
      } else {
        const result = await apiFetch<Contact>("/contacts", { method: "POST", body: JSON.stringify(payload) });
        setContacts((items) => [result, ...items]);
      }
      setContactModal(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save the contact.");
    } finally {
      setSaving(false);
    }
  }

  async function saveCompany(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!companyModal) return;
    const form = new FormData(event.currentTarget);
    const payload = {
      name: String(form.get("name") ?? "").trim(),
      website: String(form.get("website") ?? "").trim() || null,
      industry: String(form.get("industry") ?? "").trim() || null,
      phone: String(form.get("phone") ?? "").trim() || null,
      address: String(form.get("address") ?? "").trim() || null,
    };
    setSaving(true);
    setError("");
    try {
      if (companyModal.mode === "edit") {
        const result = await apiFetch<Company>(`/companies/${companyModal.company.id}`, { method: "PATCH", body: JSON.stringify(payload) });
        setCompanies((items) => items.map((item) => item.id === result.id ? result : item).sort((a, b) => a.name.localeCompare(b.name)));
      } else {
        const result = await apiFetch<Company>("/companies", { method: "POST", body: JSON.stringify(payload) });
        setCompanies((items) => [...items, result].sort((a, b) => a.name.localeCompare(b.name)));
      }
      setCompanyModal(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save the company.");
    } finally {
      setSaving(false);
    }
  }

  const editingContact = contactModal?.mode === "edit" ? contactModal.contact : null;
  const editingCompany = companyModal?.mode === "edit" ? companyModal.company : null;

  return (
    <main className="min-h-screen bg-app p-5 text-slate-900 md:p-8">
      <header className="mx-auto mb-8 flex max-w-7xl flex-wrap items-center justify-between gap-4">
        <div><p className="text-sm font-medium text-indigo-600">Sales workspace</p><h1 className="mt-1 text-3xl font-bold">Contacts & companies</h1></div>
        <nav className="flex gap-2">
          <Link href="/dashboard" className="soft-button">Dashboard</Link>
          <Link href="/" className="soft-button">Leads</Link>
          <button onClick={() => setCompanyModal({ mode: "create" })} className="soft-button">+ Company</button>
          <button onClick={() => setContactModal({ mode: "create" })} className="primary-button">+ Contact</button>
        </nav>
      </header>

      <section className="mx-auto max-w-7xl">
        {error && <p className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}
        <div className="mb-6 grid gap-4 sm:grid-cols-3">
          <Card label="Contacts" value={contacts.length} />
          <Card label="Companies" value={companies.length} />
          <Card label="Unlinked" value={contacts.filter((contact) => !contact.company_id).length} />
        </div>

        <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
          <div className="flex flex-col justify-between gap-4 border-b border-slate-100 p-5 md:flex-row md:items-center">
            <div><h2 className="font-semibold">People</h2><p className="mt-1 text-sm text-slate-500">The individuals behind your customer relationships.</p></div>
            <input value={search} onChange={(event) => setSearch(event.target.value)} className="input max-w-xs" placeholder="Search contacts" aria-label="Search contacts" />
          </div>
          {message ? <p className="p-10 text-center text-slate-500">{message}</p> : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[820px] text-left text-sm">
                <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400">
                  <tr><th className="px-5 py-4">Contact</th><th className="px-5 py-4">Company</th><th className="px-5 py-4">Role</th><th className="px-5 py-4">Email</th><th className="px-5 py-4">Phone</th><th className="px-5 py-4">Action</th></tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {visible.map((contact) => (
                    <tr key={contact.id}>
                      <td className="px-5 py-4 font-medium">{contact.first_name} {contact.last_name}</td>
                      <td className="px-5 py-4 text-slate-600">{companyName(contact.company_id)}</td>
                      <td className="px-5 py-4 text-slate-600">{contact.title ?? "—"}</td>
                      <td className="px-5 py-4 text-slate-600">{contact.email ?? "—"}</td>
                      <td className="px-5 py-4 text-slate-600">{contact.phone ?? "—"}</td>
                      <td className="px-5 py-4"><button onClick={() => setContactModal({ mode: "edit", contact })} className="text-xs font-semibold text-indigo-600">Edit</button></td>
                    </tr>
                  ))}
                  {visible.length === 0 && <tr><td colSpan={6} className="px-5 py-10 text-center text-slate-500">No contacts match this search.</td></tr>}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="mt-6 overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
          <div className="border-b border-slate-100 p-5"><h2 className="font-semibold">Companies</h2><p className="mt-1 text-sm text-slate-500">Accounts you sell hardware, software, cloud, and services to.</p></div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px] text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-400">
                <tr><th className="px-5 py-4">Company</th><th className="px-5 py-4">Industry</th><th className="px-5 py-4">Website</th><th className="px-5 py-4">Phone</th><th className="px-5 py-4">Contacts</th><th className="px-5 py-4">Action</th></tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {companies.map((company) => (
                  <tr key={company.id}>
                    <td className="px-5 py-4 font-medium">{company.name}</td>
                    <td className="px-5 py-4 text-slate-600">{company.industry ?? "—"}</td>
                    <td className="px-5 py-4 text-slate-600">{company.website ?? "—"}</td>
                    <td className="px-5 py-4 text-slate-600">{company.phone ?? "—"}</td>
                    <td className="px-5 py-4 text-slate-600">{contacts.filter((contact) => contact.company_id === company.id).length}</td>
                    <td className="px-5 py-4"><button onClick={() => setCompanyModal({ mode: "edit", company })} className="text-xs font-semibold text-indigo-600">Edit</button></td>
                  </tr>
                ))}
                {companies.length === 0 && <tr><td colSpan={6} className="px-5 py-10 text-center text-slate-500">No companies yet.</td></tr>}
              </tbody>
            </table>
          </div>
        </section>
      </section>

      {contactModal && (
        <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/40 p-4">
          <form onSubmit={saveContact} className="mx-auto my-10 max-w-xl rounded-2xl bg-surface p-6 shadow-xl">
            <div className="mb-5 flex items-start justify-between gap-4">
              <div><p className="text-sm font-medium text-indigo-600">Customer contact</p><h2 className="text-xl font-bold">{editingContact ? "Edit contact" : "New contact"}</h2></div>
              <button type="button" onClick={() => setContactModal(null)} className="soft-button">Cancel</button>
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="field-label">First name<input name="first_name" required defaultValue={editingContact?.first_name ?? ""} className="input" placeholder="First name" /></label>
              <label className="field-label">Last name<input name="last_name" required defaultValue={editingContact?.last_name ?? ""} className="input" placeholder="Last name" /></label>
              <label className="field-label sm:col-span-2">Company
                <select name="company_id" defaultValue={editingContact?.company_id ?? ""} className="input bg-surface">
                  <option value="">No company</option>
                  {companies.map((company) => <option key={company.id} value={company.id}>{company.name}</option>)}
                </select>
              </label>
              <label className="field-label">Role / title<input name="title" defaultValue={editingContact?.title ?? ""} className="input" placeholder="IT Manager, CFO…" /></label>
              <label className="field-label">Email<input name="email" type="email" defaultValue={editingContact?.email ?? ""} className="input" placeholder="name@company.com" /></label>
              <label className="field-label">Phone<input name="phone" defaultValue={editingContact?.phone ?? ""} className="input" placeholder="+91 98765 43210" /></label>
            </div>
            <button className="primary-button mt-6" type="submit" disabled={saving}>{saving ? "Saving…" : editingContact ? "Save changes" : "Create contact"}</button>
          </form>
        </div>
      )}

      {companyModal && (
        <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/40 p-4">
          <form onSubmit={saveCompany} className="mx-auto my-10 max-w-xl rounded-2xl bg-surface p-6 shadow-xl">
            <div className="mb-5 flex items-start justify-between gap-4">
              <div><p className="text-sm font-medium text-indigo-600">Customer account</p><h2 className="text-xl font-bold">{editingCompany ? "Edit company" : "New company"}</h2></div>
              <button type="button" onClick={() => setCompanyModal(null)} className="soft-button">Cancel</button>
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="field-label sm:col-span-2">Company name<input name="name" required defaultValue={editingCompany?.name ?? ""} className="input" placeholder="Company name" /></label>
              <label className="field-label">Industry<input name="industry" defaultValue={editingCompany?.industry ?? ""} className="input" placeholder="Manufacturing, BFSI, IT…" /></label>
              <label className="field-label">Website<input name="website" defaultValue={editingCompany?.website ?? ""} className="input" placeholder="https://example.com" /></label>
              <label className="field-label">Phone<input name="phone" defaultValue={editingCompany?.phone ?? ""} className="input" placeholder="+91 22 1234 5678" /></label>
              <label className="field-label sm:col-span-2">Address<textarea name="address" defaultValue={editingCompany?.address ?? ""} className="input min-h-20 resize-none" placeholder="Registered or delivery address" /></label>
            </div>
            <button className="primary-button mt-6" type="submit" disabled={saving}>{saving ? "Saving…" : editingCompany ? "Save changes" : "Create company"}</button>
          </form>
        </div>
      )}
    </main>
  );
}

function Card({ label, value }: { label: string; value: number }) {
  return <article className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm"><p className="text-sm text-slate-500">{label}</p><p className="mt-1 text-3xl font-bold">{value}</p></article>;
}
