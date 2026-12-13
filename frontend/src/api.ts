import type {
  AdminEventResponse,
  ApiErrorDetail,
  EventInput,
  EventResponse,
  EventsResponse,
  EventStatus,
  Health,
  LeaderboardResponse,
  Picks,
  PredictionResponse,
  PreviewResponse,
  RecapResponse,
} from "./types";

const BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/+$/, "");

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: ApiErrorDetail[];

  constructor(status: number, code: string, message: string, details: ApiErrorDetail[] = []) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      ...init,
      headers: { Accept: "application/json", ...(init.body ? { "Content-Type": "application/json" } : {}), ...init.headers },
    });
  } catch {
    throw new ApiError(0, "network_error", "Couldn't reach the server. Check your connection and try again.");
  }

  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    /* non-JSON body */
  }

  if (!res.ok) {
    const err = (body as { error?: { code?: string; message?: string; details?: unknown } } | null)?.error;
    const details = Array.isArray(err?.details) ? (err.details as ApiErrorDetail[]) : [];
    throw new ApiError(res.status, err?.code ?? "http_error", err?.message ?? `Request failed (${res.status}).`, details);
  }
  return body as T;
}

const qs = (params: Record<string, string | number | undefined>) => {
  const s = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== "") s.set(k, String(v));
  const out = s.toString();
  return out ? `?${out}` : "";
};

export const api = {
  health: () => request<Health>("/api/health"),

  listEvents: (statuses?: EventStatus[], limit?: number) =>
    request<EventsResponse>(`/api/events${qs({ status: statuses?.join(","), limit })}`),

  getEvent: (slug: string) => request<EventResponse>(`/api/events/${encodeURIComponent(slug)}`),

  submitPrediction: (body: { event_slug: string; discord_username: string; picks: Picks }) =>
    request<PredictionResponse>("/api/predictions", {
      method: "POST",
      body: JSON.stringify(body),
      headers: { "X-Client": "web" },
    }),

  leaderboard: (limit = 100) => request<LeaderboardResponse>(`/api/leaderboard${qs({ limit })}`),

  preview: (slug: string) => request<PreviewResponse>(`/api/events/${encodeURIComponent(slug)}/preview`),

  recap: (slug: string) => request<RecapResponse>(`/api/events/${encodeURIComponent(slug)}/recap`),

  adminUpsertEvent: (adminKey: string, body: EventInput) =>
    request<AdminEventResponse>("/api/admin/events", {
      method: "POST",
      body: JSON.stringify(body),
      headers: { "X-Admin-Key": adminKey },
    }),
};
