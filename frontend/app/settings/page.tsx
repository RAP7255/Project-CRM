import SettingsClient, { type SettingsTab } from "./settings-client";

function normalizeTab(value: string | string[] | undefined): SettingsTab {
  const tab = Array.isArray(value) ? value[0] : value;
  return tab === "notifications" || tab === "email" || tab === "security" ? tab : "profile";
}

export default async function SettingsPage({
  searchParams,
}: {
  searchParams: Promise<{ [key: string]: string | string[] | undefined }>;
}) {
  const params = await searchParams;
  const tab = normalizeTab(params.tab);
  return <SettingsClient key={tab} initialTab={tab} />;
}
