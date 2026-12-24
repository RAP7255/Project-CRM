"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useFeedback } from "@/components/ui/feedback";
import { apiFetch, formatDate } from "@/lib/api";

type TemplateVariable = {
  name: string;
  description: string;
  sample: string;
};

type EmailTemplate = {
  key: string;
  name: string;
  description: string;
  subject: string;
  html_body: string;
  is_customized: boolean;
  variables: TemplateVariable[];
  updated_at: string | null;
  updated_by_name: string | null;
};

type Preview = {
  subject: string;
  html_body: string;
  text_body: string;
};

type TestResult = {
  delivered: boolean;
  detail: string;
  to: string;
};

type DraftField = "subject" | "body";

const KEY_BADGES: Record<string, string> = {
  invite: "IN",
  welcome: "WL",
  password_reset: "PR",
  notification: "NT",
  mail_test: "MT",
};

function badgeFor(key: string, name: string): string {
  if (KEY_BADGES[key]) return KEY_BADGES[key];
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return parts
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");
}

export default function EmailTemplatesPanel() {
  const { confirm, toast } = useFeedback();
  const [templates, setTemplates] = useState<EmailTemplate[]>([]);
  const [activeKey, setActiveKey] = useState("");
  const [subject, setSubject] = useState("");
  const [htmlBody, setHtmlBody] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  const [testing, setTesting] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewSnapshot, setPreviewSnapshot] = useState<{ subject: string; htmlBody: string } | null>(null);
  const [testEmail, setTestEmail] = useState("");
  const [testResult, setTestResult] = useState<TestResult | null>(null);
  const [draftField, setDraftField] = useState<DraftField>("body");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const subjectRef = useRef<HTMLInputElement>(null);
  const bodyRef = useRef<HTMLTextAreaElement>(null);

  const applyTemplate = useCallback((template: EmailTemplate) => {
    setActiveKey(template.key);
    setSubject(template.subject);
    setHtmlBody(template.html_body);
    setPreview(null);
    setPreviewSnapshot(null);
    setTestResult(null);
    setError("");
    setNotice("");
  }, []);

  const load = useCallback(
    async (preferredKey?: string) => {
      setLoading(true);
      setError("");
      try {
        const list = await apiFetch<EmailTemplate[]>("/admin/email-templates");
        setTemplates(list);
        const next =
          list.find((template) => template.key === preferredKey) ?? list[0] ?? null;
        if (next) applyTemplate(next);
      } catch (reason) {
        setError(reason instanceof Error ? reason.message : "Could not load email templates.");
      } finally {
        setLoading(false);
      }
    },
    [applyTemplate],
  );

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const active = useMemo(
    () => templates.find((template) => template.key === activeKey) ?? null,
    [templates, activeKey],
  );

  const dirty = Boolean(
    active && (subject !== active.subject || htmlBody !== active.html_body),
  );
  const previewStale = Boolean(
    preview &&
      previewSnapshot &&
      (previewSnapshot.subject !== subject || previewSnapshot.htmlBody !== htmlBody),
  );
  const logoUrl = active?.variables.find((variable) => variable.name === "logo_url")?.sample ?? "";

  async function chooseTemplate(template: EmailTemplate) {
    if (template.key === activeKey) return;
    if (dirty) {
      const approved = await confirm({
        title: "Discard unsaved changes?",
        description: `Your edits to ${active?.name ?? "this template"} have not been saved yet.`,
        confirmLabel: "Discard changes",
        tone: "danger",
      });
      if (!approved) return;
    }
    applyTemplate(template);
  }

  async function saveTemplate() {
    if (!active) return;
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const updated = await apiFetch<EmailTemplate>(
        `/admin/email-templates/${active.key}`,
        {
          method: "PUT",
          body: JSON.stringify({ subject, html_body: htmlBody }),
        },
      );
      setTemplates((current) =>
        current.map((template) => (template.key === updated.key ? updated : template)),
      );
      setSubject(updated.subject);
      setHtmlBody(updated.html_body);
      setNotice("Template saved. New outgoing emails will use this version.");
      toast({
        title: "Email template saved",
        description: updated.name,
        tone: "success",
      });
    } catch (reason) {
      const message = reason instanceof Error ? reason.message : "Could not save the template.";
      setError(message);
      toast({ title: "Could not save template", description: message, tone: "danger" });
    } finally {
      setSaving(false);
    }
  }

  async function resetTemplate() {
    if (!active || !active.is_customized) return;
    const approved = await confirm({
      title: `Reset ${active.name} to the Clarity default?`,
      description:
        "Your custom subject and HTML will be replaced by the default branded template. This cannot be undone.",
      confirmLabel: "Reset to default",
      tone: "danger",
    });
    if (!approved) return;
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const updated = await apiFetch<EmailTemplate>(
        `/admin/email-templates/${active.key}`,
        { method: "DELETE" },
      );
      setTemplates((current) =>
        current.map((template) => (template.key === updated.key ? updated : template)),
      );
      setSubject(updated.subject);
      setHtmlBody(updated.html_body);
      setPreview(null);
      setPreviewSnapshot(null);
      setTestResult(null);
      setNotice("Template reset to the Clarity default.");
      toast({
        title: "Template reset",
        description: `${updated.name} is using the default again.`,
        tone: "success",
      });
    } catch (reason) {
      const message = reason instanceof Error ? reason.message : "Could not reset the template.";
      setError(message);
      toast({ title: "Could not reset template", description: message, tone: "danger" });
    } finally {
      setSaving(false);
    }
  }

  async function runPreview() {
    if (!active) return;
    setPreviewing(true);
    setError("");
    try {
      const rendered = await apiFetch<Preview>(
        `/admin/email-templates/${active.key}/preview`,
        {
          method: "POST",
          body: JSON.stringify({ subject, html_body: htmlBody }),
        },
      );
      setPreview(rendered);
      setPreviewSnapshot({ subject, htmlBody });
    } catch (reason) {
      setPreview(null);
      setPreviewSnapshot(null);
      setError(reason instanceof Error ? reason.message : "Could not render the preview.");
    } finally {
      setPreviewing(false);
    }
  }

  async function sendTest() {
    if (!active) return;
    setTesting(true);
    setError("");
    setTestResult(null);
    try {
      const result = await apiFetch<TestResult>(
        `/admin/email-templates/${active.key}/test`,
        {
          method: "POST",
          body: JSON.stringify({
            to: testEmail.trim() || null,
            subject,
            html_body: htmlBody,
          }),
        },
      );
      setTestResult(result);
      if (result.delivered) {
        setNotice(`Test email sent to ${result.to}.`);
        toast({ title: "Test email sent", description: result.to, tone: "success" });
      } else {
        toast({
          title: "Test email was not delivered",
          description: result.detail,
          tone: "warning",
        });
      }
    } catch (reason) {
      const message = reason instanceof Error ? reason.message : "Could not send the test email.";
      setError(message);
      toast({ title: "Could not send test email", description: message, tone: "danger" });
    } finally {
      setTesting(false);
    }
  }

  function insertVariable(name: string) {
    const token = `{{${name}}}`;
    if (draftField === "subject" && subjectRef.current) {
      const element = subjectRef.current;
      const start = element.selectionStart ?? subject.length;
      const end = element.selectionEnd ?? subject.length;
      const next = `${subject.slice(0, start)}${token}${subject.slice(end)}`.slice(0, 255);
      setSubject(next);
      window.requestAnimationFrame(() => {
        element.focus();
        const cursor = Math.min(start + token.length, next.length);
        element.setSelectionRange(cursor, cursor);
      });
      return;
    }
    const element = bodyRef.current;
    if (!element) return;
    const start = element.selectionStart ?? htmlBody.length;
    const end = element.selectionEnd ?? htmlBody.length;
    const next = `${htmlBody.slice(0, start)}${token}${htmlBody.slice(end)}`;
    setHtmlBody(next);
    window.requestAnimationFrame(() => {
      element.focus();
      const cursor = start + token.length;
      element.setSelectionRange(cursor, cursor);
    });
  }

  if (loading) {
    return (
      <div className="grid gap-6 xl:grid-cols-[280px_minmax(0,1fr)]">
        <div className="h-72 animate-pulse rounded-2xl bg-surface" />
        <div className="h-[560px] animate-pulse rounded-2xl bg-surface" />
      </div>
    );
  }

  if (!active) {
    return (
      <section className="rounded-2xl border border-slate-200 bg-surface p-8 text-center shadow-sm">
        <h2 className="font-semibold">Email templates are unavailable</h2>
        <p className="mt-2 text-sm text-slate-500">
          {error || "No email templates were returned by the API."}
        </p>
        <button type="button" onClick={() => void load()} className="primary-button mt-5">
          Try again
        </button>
      </section>
    );
  }

  return (
    <div className="space-y-5">
      {error && (
        <p className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          {error}
        </p>
      )}
      {notice && (
        <p className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {notice}
        </p>
      )}

      <div className="grid gap-6 xl:grid-cols-[300px_minmax(0,1fr)]">
        <aside className="space-y-4">
          <section className="rounded-2xl border border-slate-200 bg-surface shadow-sm">
            <div className="border-b border-slate-100 p-5">
              <h2 className="font-semibold">Email templates</h2>
              <p className="mt-1 text-sm text-slate-500">
                Customize every message Clarity sends. Changes apply to new emails immediately.
              </p>
            </div>
            <div className="space-y-1 p-3">
              {templates.map((template) => {
                const selected = template.key === active.key;
                return (
                  <button
                    key={template.key}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => void chooseTemplate(template)}
                    className={`flex w-full items-start gap-3 rounded-xl border px-3 py-3 text-left transition ${
                      selected
                        ? "border-indigo-200 bg-indigo-50"
                        : "border-transparent hover:border-slate-200 hover:bg-slate-50"
                    }`}
                  >
                    <span
                      className={`mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-lg text-[11px] font-bold tracking-wide ${
                        selected
                          ? "bg-indigo-600 text-white"
                          : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {badgeFor(template.key, template.name)}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-semibold text-slate-900">{template.name}</span>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${
                            template.is_customized
                              ? "bg-emerald-50 text-emerald-700"
                              : "bg-slate-100 text-slate-500"
                          }`}
                        >
                          {template.is_customized ? "Customized" : "Default"}
                        </span>
                      </span>
                      <span className="mt-1 block text-xs leading-5 text-slate-500">
                        {template.description}
                      </span>
                    </span>
                  </button>
                );
              })}
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
            <div className="flex items-center gap-3">
              <span className="grid h-9 w-9 place-items-center rounded-xl bg-indigo-600 text-xs font-bold text-white">
                C
              </span>
              <div>
                <h2 className="text-sm font-semibold">Clarity branding</h2>
                <p className="text-xs text-slate-500">Applied across every template</p>
              </div>
            </div>
            <dl className="mt-4 space-y-2.5 text-xs">
              <div>
                <dt className="font-semibold text-slate-600">Sender display name</dt>
                <dd className="mt-0.5 text-slate-500">Administrator - Clarity</dd>
              </div>
              <div>
                <dt className="font-semibold text-slate-600">Brand</dt>
                <dd className="mt-0.5 text-slate-500">
                  Clarity &middot; emerald #047857 &middot; dark ink #0f172a
                </dd>
              </div>
              <div>
                <dt className="font-semibold text-slate-600">Support footer</dt>
                <dd className="mt-0.5 break-words text-slate-500">
                  support:- pilankarrajvardhan@gmail.com , 9146405670 copyright reserved
                  Rajvardhan Pilankar
                </dd>
              </div>
              <div>
                <dt className="font-semibold text-slate-600">Email logo</dt>
                <dd className="mt-0.5 break-all text-slate-500">{logoUrl}</dd>
              </div>
            </dl>
            <p className="mt-4 border-t border-slate-100 pt-3 text-[11px] leading-5 text-slate-500">
              Every email is sent as HTML plus an automatically generated plain-text version for
              accessibility and deliverability.
            </p>
          </section>
        </aside>

        <div className="min-w-0 space-y-6">
          <section className="rounded-2xl border border-slate-200 bg-surface shadow-sm">
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 p-5">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-lg font-semibold">{active.name}</h2>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                      active.is_customized
                        ? "bg-emerald-50 text-emerald-700"
                        : "bg-slate-100 text-slate-600"
                    }`}
                  >
                    {active.is_customized ? "Customized" : "Default template"}
                  </span>
                  {dirty && (
                    <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-700">
                      Unsaved changes
                    </span>
                  )}
                </div>
                <p className="mt-1 text-sm text-slate-500">{active.description}</p>
                {active.is_customized && active.updated_at && (
                  <p className="mt-1 text-xs text-slate-400">
                    Last updated {formatDate(active.updated_at, true)}
                    {active.updated_by_name ? ` by ${active.updated_by_name}` : ""}
                  </p>
                )}
              </div>
              <button
                type="button"
                onClick={() => void runPreview()}
                disabled={previewing}
                className="soft-button"
              >
                {previewing ? "Rendering…" : "Preview"}
              </button>
            </div>

            <div className="space-y-5 p-5">
              <div>
                <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
                  <h3 className="text-sm font-semibold">Variables</h3>
                  <p className="text-xs text-slate-500">
                    Click a variable to insert it into the focused field.
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  {active.variables.map((variable) => (
                    <button
                      key={variable.name}
                      type="button"
                      onClick={() => insertVariable(variable.name)}
                      title={`${variable.description} Sample: ${variable.sample}`}
                      className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 font-mono text-xs font-medium text-slate-700 transition hover:border-indigo-200 hover:bg-indigo-50 hover:text-indigo-700"
                    >
                      {`{{${variable.name}}}`}
                    </button>
                  ))}
                </div>
                <details className="mt-3 text-xs text-slate-500">
                  <summary className="cursor-pointer font-medium text-slate-600">
                    Variable reference and sample values
                  </summary>
                  <dl className="mt-3 grid gap-2 sm:grid-cols-2">
                    {active.variables.map((variable) => (
                      <div
                        key={variable.name}
                        className="rounded-xl border border-slate-200 bg-slate-50 p-3"
                      >
                        <dt className="font-mono font-semibold text-slate-700">
                          {`{{${variable.name}}}`}
                        </dt>
                        <dd className="mt-1 leading-5">{variable.description}</dd>
                        <dd className="mt-1 break-all font-mono text-[11px] text-slate-500">
                          {variable.sample}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </details>
              </div>

              <label className="field-label">
                Subject
                <input
                  ref={subjectRef}
                  value={subject}
                  maxLength={255}
                  onFocus={() => setDraftField("subject")}
                  onChange={(event) => setSubject(event.target.value)}
                  className="input"
                  placeholder="Email subject line"
                />
              </label>

              <label className="field-label">
                HTML body
                <textarea
                  ref={bodyRef}
                  value={htmlBody}
                  rows={18}
                  spellCheck={false}
                  onFocus={() => setDraftField("body")}
                  onChange={(event) => setHtmlBody(event.target.value)}
                  className="input min-h-[420px] resize-y bg-slate-50 font-mono text-xs leading-5"
                  placeholder="Email HTML"
                />
              </label>

              <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-4">
                <button
                  type="button"
                  onClick={() => void saveTemplate()}
                  disabled={saving || !dirty}
                  className="primary-button"
                >
                  {saving ? "Saving…" : "Save changes"}
                </button>
                <button
                  type="button"
                  onClick={() => void runPreview()}
                  disabled={previewing}
                  className="soft-button"
                >
                  {previewing ? "Rendering…" : "Preview email"}
                </button>
                <button
                  type="button"
                  onClick={() => void resetTemplate()}
                  disabled={saving || !active.is_customized}
                  className="soft-button text-rose-600 disabled:text-slate-400"
                  title={
                    active.is_customized
                      ? "Remove custom edits and restore the Clarity default"
                      : "This template is already using the Clarity default"
                  }
                >
                  Reset to default
                </button>
                {dirty && (
                  <button
                    type="button"
                    onClick={() => applyTemplate(active)}
                    disabled={saving}
                    className="ml-auto text-xs font-medium text-slate-500 hover:text-slate-700"
                  >
                    Discard unsaved edits
                  </button>
                )}
              </div>
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200 bg-surface p-5 shadow-sm">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="font-semibold">Send a test email</h2>
                <p className="mt-1 text-sm text-slate-500">
                  Sends the current draft with realistic sample values. Leave the recipient blank
                  to send it to your own admin account email.
                </p>
              </div>
            </div>
            <form
              className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-end"
              onSubmit={(event) => {
                event.preventDefault();
                void sendTest();
              }}
            >
              <label className="field-label min-w-0 flex-1">
                Recipient email (optional)
                <input
                  type="email"
                  value={testEmail}
                  onChange={(event) => setTestEmail(event.target.value)}
                  className="input"
                  placeholder="you@company.com"
                  autoComplete="email"
                />
              </label>
              <button type="submit" disabled={testing} className="soft-button whitespace-nowrap">
                {testing ? "Sending…" : "Send test email"}
              </button>
            </form>
            {testResult && (
              <div
                className={`mt-4 rounded-xl border px-4 py-3 text-sm ${
                  testResult.delivered
                    ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                    : "border-amber-200 bg-amber-50 text-amber-900"
                }`}
              >
                <p className="font-semibold">
                  {testResult.delivered ? "Test email delivered" : "Test email was not delivered"}
                </p>
                <p className="mt-1 break-words">{testResult.detail}</p>
                <p className="mt-1 text-xs opacity-80">Recipient: {testResult.to}</p>
              </div>
            )}
          </section>

          {preview && (
            <section className="overflow-hidden rounded-2xl border border-slate-200 bg-surface shadow-sm">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 p-5">
                <div className="min-w-0">
                  <h2 className="font-semibold">Preview</h2>
                  <p className="mt-1 break-words text-sm text-slate-500">
                    <span className="font-medium text-slate-700">Subject:</span> {preview.subject}
                  </p>
                  {previewStale && (
                    <p className="mt-1 text-xs font-medium text-amber-700">
                      The draft has changed since this preview was rendered. Click Preview again
                      to refresh it.
                    </p>
                  )}
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => void runPreview()}
                    disabled={previewing}
                    className="soft-button"
                  >
                    {previewing ? "Rendering…" : "Refresh preview"}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setPreview(null);
                      setPreviewSnapshot(null);
                    }}
                    className="soft-button"
                  >
                    Close
                  </button>
                </div>
              </div>
              <div className="bg-slate-100 p-4 sm:p-6">
                <iframe
                  title={`${active.name} email preview`}
                  srcDoc={preview.html_body}
                  sandbox=""
                  className="h-[640px] w-full rounded-xl border border-slate-200 bg-white shadow-inner"
                />
              </div>
              <details className="border-t border-slate-100 p-5">
                <summary className="cursor-pointer text-sm font-semibold text-slate-700">
                  Plain-text version (auto-generated)
                </summary>
                <pre className="mt-3 max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs leading-5 text-slate-600">
                  {preview.text_body}
                </pre>
              </details>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
