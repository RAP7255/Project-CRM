import Link from "next/link";

export default function NotFound() {
  return (
    <div className="grid min-h-[72vh] place-items-center p-5 md:p-8">
      <div className="w-full max-w-xl rounded-3xl border border-slate-200 bg-surface p-8 text-center shadow-sm md:p-12">
        <span className="mx-auto grid h-16 w-16 place-items-center rounded-2xl bg-indigo-50 text-2xl font-black text-indigo-600">
          404
        </span>
        <h1 className="mt-6 text-3xl font-bold tracking-tight">That page is not here</h1>
        <p className="mx-auto mt-3 max-w-sm text-sm leading-6 text-slate-500">
          The link may be outdated, or the record may have been archived. Nothing was deleted — you can head back to your workspace and keep going.
        </p>
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <Link href="/dashboard" className="primary-button">
            Go to dashboard
          </Link>
          <Link href="/" className="soft-button">
            Back to leads
          </Link>
        </div>
        <p className="mt-6 text-xs text-slate-400">Error code: 404 · Not found</p>
      </div>
    </div>
  );
}
