"use client";

import { useEffect } from "react";

export default function GlobalError({
  error,
  retry,
}: {
  error: Error & { digest?: string };
  retry: () => void;
}) {
  useEffect(() => {
    console.error("Clarity CRM fatal error", error);
  }, [error]);

  return (
    <html lang="en">
      <head>
        <title>Clarity CRM · Unexpected error</title>
        <style>{`
          :root { color-scheme: light dark; --bg:#f2f7f4; --surface:#ffffff; --line:#d7e5df; --text:#10221e; --muted:#638079; --brand:#059669; --brand-strong:#047857; }
          @media (prefers-color-scheme: dark) { :root { --bg:#07120f; --surface:#0d1f1a; --line:#1c3d35; --text:#e8f3f0; --muted:#93aea7; --brand:#10b981; --brand-strong:#34d399; } }
          * { box-sizing: border-box; }
          body { margin:0; min-height:100vh; display:grid; place-items:center; padding:24px; background:var(--bg); color:var(--text); font-family:"Segoe UI",system-ui,-apple-system,Arial,sans-serif; }
          .card { width:100%; max-width:520px; background:var(--surface); border:1px solid var(--line); border-radius:24px; padding:40px; text-align:center; box-shadow:0 20px 45px rgba(2,8,6,.18); }
          .mark { width:64px; height:64px; margin:0 auto; display:grid; place-items:center; border-radius:18px; background:rgba(5,150,105,.14); color:var(--brand-strong); font-size:26px; font-weight:800; }
          h1 { margin:22px 0 0; font-size:28px; letter-spacing:-.02em; }
          p { margin:12px auto 0; max-width:360px; color:var(--muted); font-size:14px; line-height:1.6; }
          .actions { display:flex; gap:10px; justify-content:center; flex-wrap:wrap; margin-top:28px; }
          button { border:0; border-radius:12px; padding:11px 18px; font-size:14px; font-weight:600; cursor:pointer; background:var(--brand); color:#fff; }
          button:hover { background:var(--brand-strong); }
          a { border:1px solid var(--line); border-radius:12px; padding:11px 18px; font-size:14px; font-weight:600; color:var(--text); text-decoration:none; }
          small { display:block; margin-top:22px; color:var(--muted); font-size:12px; }
        `}</style>
      </head>
      <body>
        <main className="card">
          <div className="mark" aria-hidden>!</div>
          <h1>Clarity CRM needs a refresh</h1>
          <p>The application could not start. Your records are safe. Reload the page, and contact your Superadmin if this keeps happening.</p>
          <div className="actions">
            <button type="button" onClick={() => retry()}>Reload application</button>
            <a href="/login">Return to sign in</a>
          </div>
          {error.digest && <small>Reference: {error.digest}</small>}
        </main>
      </body>
    </html>
  );
}
