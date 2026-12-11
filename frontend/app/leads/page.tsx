import { redirect } from "next/navigation";

// The leads workspace lives at "/", but /leads is the canonical, bookmarkable
// path many people and integrations expect. Keep it working and forward any
// query string (filters, saved-view deep links) to the list page.
export default async function LeadsRedirect(props: PageProps<"/leads">) {
  const searchParams = await props.searchParams;
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(searchParams)) {
    if (Array.isArray(value)) {
      for (const item of value) query.append(key, item);
    } else if (value !== undefined) {
      query.set(key, value);
    }
  }
  const suffix = query.toString();
  redirect(suffix ? `/?${suffix}` : "/");
}
