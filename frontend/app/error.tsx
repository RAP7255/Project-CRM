"use client";

import Link from "next/link";
import { useEffect } from "react";

export default function ErrorPage({
  error,
  retry,
}: {
  error: Error & { digest?: string };
  retry: () => void;
}) {
  useEffect(() => {
    console.error("Clarity CRM route error", error);
  }, [error]);

  return (
    <div className="grid min-h-[72vh] place-items-center p-5 md:p-8">
      <div className="w-full max-w-xl rounded-3xl border border-slate-200 bg-surface p-8 text-center shadow-sm md:p-12">
        <span className="mx-auto grid h-16 w-16 place-items-center rounded-2xl bg-rose-50 text-2xl font-black text-rose-600">
          !
        </span>
        <h1 className="mt-6 text-3xl font-bold tracking-tight">Something went wrong</h1>
        <p className="mx-auto mt-3 max-w-sm text-sm leading-6 text-slate-500">
          This screen could not finish loading. Your data is safe. Retry the request, or return to the dashboard if the problem continues.
        </p>
        {error.digest && (
          <p className="mt-4 rounded-xl bg-slate-50 px-3 py-2 text-xs text-slate-500">
            Reference: <span className="font-mono">{error.digest}</span>
          </p>
        )}
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <button type="button" onClick={() => retry()} className="primary-button">
            Try again
          </button>
          <Link href="/dashboard" className="soft-button">
            Go to dashboard
          </Link>
        </div>
        <p className="mt-6 text-xs text-slate-400">Error code: 500 · Unexpected error</p>
      </div>
    </div>
  );
}
