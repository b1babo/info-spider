// 轻量 fetch 客户端：统一 /api 前缀、错误语义（非 2xx 的 detail 抛 ApiError）
import type {
  ActionRun, ActorInfo, ActorStatsItem, BrowserExeInfo, CompositionStats, CreateProfileRequest,
  GrowthStats, KeywordStat, LineageItem, Paged, ProfileDetail, ProfileInfo,
  ResourceDetail, ResourceSummary, RefetchInfo, RunRequest, SessionHistoryItem, SessionInfo, Stats, DailySeries,
  UpdateProfileRequest,
} from "./types";

export class ApiError extends Error {
  status: number;
  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(path, {
      headers: init?.body ? { "Content-Type": "application/json" } : undefined,
      ...init,
    });
  } catch (e) {
    throw new ApiError(0, `无法连接服务器：${(e as Error).message}`);
  }
  if (!resp.ok) {
    let detail = resp.statusText;
    try {
      const body = await resp.json();
      detail = typeof body?.detail === "string" ? body.detail : JSON.stringify(body);
    } catch { /* 非 JSON 响应体，用 statusText */ }
    throw new ApiError(resp.status, detail);
  }
  return (await resp.json()) as T;
}

function qs(params: Record<string, string | number | boolean | undefined>): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== "") u.set(k, String(v));
  }
  const s = u.toString();
  return s ? `?${s}` : "";
}

export const api = {
  health: () => request<{ status: string }>("/health"),

  // ---- actors ----
  actors: () => request<{ actors: ActorInfo[] }>("/api/actors"),
  actor: (name: string) => request<ActorInfo>(`/api/actors/${name}`),
  run: (actor: string, body: RunRequest) =>
    request<SessionInfo>(`/api/actors/${actor}/run`, { method: "POST", body: JSON.stringify(body) }),

  // ---- sessions ----
  sessions: () => request<{ sessions: SessionInfo[] }>("/api/sessions"),
  session: (sid: string) => request<SessionInfo>(`/api/sessions/${sid}`),
  invoke: (sid: string, action: string, params: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/api/sessions/${sid}/actions/${action}`, {
      method: "POST", body: JSON.stringify({ params }),
    }),
  closeSession: (sid: string) =>
    request<Record<string, unknown>>(`/api/sessions/${sid}/close`, { method: "POST" }),

  // ---- profiles ----
  profiles: () => request<{ profiles: ProfileInfo[] }>("/api/profiles"),
  profile: (name: string) => request<ProfileDetail>(`/api/profiles/${name}`),
  browserExe: () => request<BrowserExeInfo>("/api/browser-exe"),
  createProfile: (body: CreateProfileRequest) =>
    request<ProfileDetail>("/api/profiles", { method: "POST", body: JSON.stringify(body) }),
  updateProfile: (name: string, body: UpdateProfileRequest) =>
    request<ProfileDetail>(`/api/profiles/${name}`, { method: "PUT", body: JSON.stringify(body) }),
  checkProfile: (name: string) =>
    request<Record<string, unknown>>(`/api/profiles/${name}/check`, { method: "POST" }),

  // ---- data ----
  resources: (params: {
    platform?: string; actor?: string; resource_type?: string;
    q?: string; author?: string;
    first_seen_after?: string; first_seen_before?: string;
    created_after?: string; created_before?: string;
    min_likes?: number; min_views?: number; min_captures?: number;
    has_comments?: boolean; has_outputs?: boolean;
    session?: string;
    sort?: string; limit?: number; offset?: number;
  }) => request<Paged<ResourceSummary>>(`/api/resources${qs(params)}`),
  resource: (pk: number | string) => request<ResourceDetail>(`/api/resources/${pk}`),
  refetchPlan: (pk: number | string) => request<RefetchInfo>(`/api/resources/${pk}/refetch`),
  updateResource: (pk: number, body: { hashtags: string[] }) =>
    request<{ pk: number; hashtags: string[] }>(`/api/resources/${pk}`, {
      method: "PUT", body: JSON.stringify(body),
    }),
  deleteResource: (pk: number, cascade = false) =>
    request<{ deleted: number[]; count: number }>(`/api/resources/${pk}${qs({ cascade: cascade ? 1 : undefined })}`, {
      method: "DELETE",
    }),
  stats: () => request<Stats>("/api/stats"),
  statsDaily: (days = 30) => request<DailySeries>(`/api/stats/daily${qs({ days })}`),
  statsComposition: () => request<CompositionStats>("/api/stats/composition"),
  statsActors: () => request<{ items: ActorStatsItem[] }>("/api/stats/actors"),
  statsGrowth: (movers = 10) => request<GrowthStats>(`/api/stats/growth${qs({ movers })}`),
  statsLineage: (limit = 15) => request<{ items: LineageItem[] }>(`/api/stats/lineage${qs({ limit })}`),
  statsKeywords: (limit = 60) => request<{ items: KeywordStat[] }>(`/api/stats/keywords${qs({ limit })}`),
  actionsLog: (params: {
    session_id?: string; actor?: string; action?: string;
    limit?: number; offset?: number;
  }) => request<Paged<ActionRun>>(`/api/actions-log${qs(params)}`),
  sessionsHistory: (limit = 100) =>
    request<Paged<SessionHistoryItem>>(`/api/sessions-history${qs({ limit })}`),
};
