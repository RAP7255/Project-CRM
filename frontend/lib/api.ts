export const apiBase = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

export const AUTH_EVENT = "crm-auth-changed";
export const TOKEN_KEY = "ai-crm-token";
export const REFRESH_TOKEN_KEY = "ai-crm-refresh-token";

export type TokenBundle = {
  access_token: string;
  refresh_token?: string;
  token_type?: string;
  expires_in?: number;
  refresh_expires_in?: number;
};

export function authToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function refreshToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(REFRESH_TOKEN_KEY);
}

function announceAuth() {
  if (typeof window !== "undefined") window.dispatchEvent(new Event(AUTH_EVENT));
}

export function saveToken(token: string) {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(TOKEN_KEY, token);
  announceAuth();
}

export function saveSession(bundle: TokenBundle) {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(TOKEN_KEY, bundle.access_token);
  if (bundle.refresh_token) {
    window.localStorage.setItem(REFRESH_TOKEN_KEY, bundle.refresh_token);
  }
  announceAuth();
}

export function clearToken() {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(TOKEN_KEY);
  window.localStorage.removeItem(REFRESH_TOKEN_KEY);
  announceAuth();
}

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

// A single refresh request is shared by every caller that hits a 401 at the
// same time, so parallel widgets never race to rotate the same refresh token.
let refreshInFlight: Promise<boolean> | null = null;

async function refreshAccessToken(): Promise<boolean> {
  if (typeof window === "undefined") return false;
  const token = refreshToken();
  if (!token) return false;

  const response = await fetch(`${apiBase}/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: token }),
  });
  if (!response.ok) {
    clearToken();
    return false;
  }
  const bundle = (await response.json()) as TokenBundle;
  saveSession(bundle);
  return true;
}

function refreshOnce(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = refreshAccessToken().finally(() => {
      refreshInFlight = null;
    });
  }
  return refreshInFlight;
}

function formatApiDetail(detail: unknown, status: number): string {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const parts = detail.flatMap((item) => {
      if (!item || typeof item !== "object") return [];
      const entry = item as { loc?: unknown; msg?: unknown };
      const field = Array.isArray(entry.loc)
        ? entry.loc.filter((part) => part !== "body" && part !== "query" && part !== "path" && part !== "header").join(".")
        : "";
      const message = (typeof entry.msg === "string" ? entry.msg : "").replace(/^Value error,\s*/i, "").trim();
      if (!message) return [];
      return [field ? `${field}: ${message}` : message];
    });
    if (parts.length) return parts.join(" · ");
  }
  return `Request failed (${status})`;
}

export async function apiFetch<T>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const send = async (bearer: string | null): Promise<Response> => {
    const headers = new Headers(init.headers);
    const isFormData = typeof FormData !== "undefined" && init.body instanceof FormData;
    if (init.body && !isFormData && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    if (bearer) headers.set("Authorization", `Bearer ${bearer}`);
    return fetch(`${apiBase}${path}`, { ...init, headers });
  };

  const response = await send(authToken());

  if (response.status === 401 && retry && refreshToken()) {
    const refreshed = await refreshOnce();
    if (refreshed) return apiFetch<T>(path, init, false);
  }

  if (!response.ok) {
    let detail: unknown;
    try {
      detail = ((await response.json()) as { detail?: unknown }).detail;
    } catch {
      // Non-JSON error body: fall back to the status-based message.
    }
    throw new ApiError(formatApiDetail(detail, response.status), response.status);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export type DownloadResult = {
  blob: Blob;
  filename: string | null;
  rows: number | null;
  truncated: boolean;
};

// Downloads a streamed file (CSV export) with the same single-flight refresh
// behaviour as apiFetch. Metadata travels in response headers.
export async function apiDownload(path: string, init: RequestInit = {}, retry = true): Promise<DownloadResult> {
  const headers = new Headers(init.headers);
  const bearer = authToken();
  if (bearer) headers.set("Authorization", `Bearer ${bearer}`);

  const response = await fetch(`${apiBase}${path}`, { ...init, headers });

  if (response.status === 401 && retry && refreshToken()) {
    const refreshed = await refreshOnce();
    if (refreshed) return apiDownload(path, init, false);
  }

  if (!response.ok) {
    let detail: unknown;
    try {
      detail = ((await response.json()) as { detail?: unknown }).detail;
    } catch {
      // Non-JSON error body: fall back to the status-based message.
    }
    throw new ApiError(formatApiDetail(detail, response.status), response.status);
  }

  const disposition = response.headers.get("Content-Disposition") ?? "";
  const filename = /filename="?([^";]+)"?/i.exec(disposition)?.[1] ?? null;
  const rowsHeader = response.headers.get("X-Export-Rows");
  const rows = rowsHeader !== null && rowsHeader.trim() !== "" ? Number(rowsHeader) : null;
  return {
    blob: await response.blob(),
    filename,
    rows: rows === null || Number.isNaN(rows) ? null : rows,
    truncated: response.headers.get("X-Export-Truncated") === "true",
  };
}

export function formatCurrency(value: number | string | null | undefined): string {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(Number(value ?? 0));
}

export function formatDate(value: string | null | undefined, withTime = false): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    ...(withTime ? { hour: "2-digit", minute: "2-digit" } : {}),
  });
}

export function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");
}
