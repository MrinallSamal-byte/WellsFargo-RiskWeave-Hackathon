import type { ActorRole, AnalyticsOverview, EntityProfile, Insight, OutlookResponse, SeriesView, SimState, TimelinePayload, TrackRecord } from "../types/api";

const STORAGE_ACTOR = "rw_actor";
const STORAGE_ROLE = "rw_role";

const DEFAULT_ACTOR_FOR_ROLE: Record<ActorRole, string> = {
  viewer: "viewer.pat",
  analyst: "analyst.alex",
  reviewer: "reviewer.jordan",
  admin: "admin.sys",
};

export function getActor(): string {
  return localStorage.getItem(STORAGE_ACTOR) || DEFAULT_ACTOR_FOR_ROLE[getRole()];
}

export function getRole(): ActorRole {
  const v = localStorage.getItem(STORAGE_ROLE) as ActorRole | null;
  if (v === "viewer" || v === "analyst" || v === "reviewer" || v === "admin") {
    return v;
  }
  return "reviewer";
}

export function setActorRole(actor: string, role: ActorRole): void {
  localStorage.setItem(STORAGE_ACTOR, actor);
  localStorage.setItem(STORAGE_ROLE, role);
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers || {});
  headers.set("X-Actor", getActor());
  headers.set("X-Role", getRole());
  if (init?.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const resp = await fetch(path, { ...init, headers });
  if (!resp.ok) {
    let msg = `HTTP ${resp.status}`;
    try {
      const data = await resp.json();
      msg = data?.error?.message || data?.message || data?.detail || msg;
    } catch {
      // ignore non-JSON body
    }
    throw new Error(msg);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  health: () => apiFetch<{ status: string; version: string; sim_now: string; db: string; warming_up: boolean }>("/health"),
  meta: () => apiFetch<Record<string, any>>("/api/meta"),
  config: () => apiFetch<Record<string, any>>("/api/config"),
  simState: () => apiFetch<SimState>("/api/sim/state"),
  simStep: (ticks: number) => apiFetch<{ state: SimState; summaries: any[] }>("/api/sim/step", { method: "POST", body: JSON.stringify({ ticks }) }),
  simRunUntil: (until: string) => apiFetch<{ state: SimState; summaries: any[] }>("/api/sim/run", { method: "POST", body: JSON.stringify({ until }) }),
  simPlay: (seconds_per_tick = 1.0) => apiFetch<SimState>("/api/sim/play", { method: "POST", body: JSON.stringify({ seconds_per_tick }) }),
  simPause: () => apiFetch<SimState>("/api/sim/pause", { method: "POST" }),
  simReset: (seed = 42) => apiFetch<SimState>("/api/sim/reset", { method: "POST", body: JSON.stringify({ dataset: "synthetic", seed }) }),

  listInsights: (params?: { state?: string; review_status?: string; kind?: string }) => {
    const q = new URLSearchParams();
    if (params?.state) q.set("state", params.state);
    if (params?.review_status) q.set("review_status", params.review_status);
    if (params?.kind) q.set("kind", params.kind);
    const qs = q.toString();
    return apiFetch<{ items: Insight[] }>(`/api/insights${qs ? `?${qs}` : ""}`);
  },
  getInsight: (id: string, version?: number) =>
    apiFetch<Insight>(`/api/insights/${encodeURIComponent(id)}${version ? `?version=${version}` : ""}`),
  getInsightVersions: (id: string) => apiFetch<{ items: Insight[] }>(`/api/insights/${encodeURIComponent(id)}/versions`),
  getInsightTimeline: (id: string) => apiFetch<TimelinePayload>(`/api/insights/${encodeURIComponent(id)}/timeline`),
  getInsightGraph: (id: string) => apiFetch<{ nodes: any[]; edges: any[] }>(`/api/insights/${encodeURIComponent(id)}/graph`),
  getInsightSensitivity: (id: string) => apiFetch<Record<string, any>>(`/api/insights/${encodeURIComponent(id)}/sensitivity`),
  getInsightActions: (id: string) => apiFetch<{ items: any[] }>(`/api/insights/${encodeURIComponent(id)}/actions`),
  getInsightLlmCalls: (id: string) => apiFetch<{ items: any[] }>(`/api/insights/${encodeURIComponent(id)}/llm-calls`),
  regenerateNarrative: (id: string) => apiFetch<{ insight_id: string; narrative: Insight["narrative"] }>(`/api/insights/${encodeURIComponent(id)}/narrative/regenerate`, { method: "POST" }),
  applyAction: (id: string, payload: Record<string, unknown>, expectedVersion: number) =>
    apiFetch<Insight>(`/api/insights/${encodeURIComponent(id)}/actions`, {
      method: "POST",
      headers: { "If-Match": String(expectedVersion) },
      body: JSON.stringify({ ...payload, expected_version: expectedVersion }),
    }),

  listHypotheses: () => apiFetch<{ items: any[] }>("/api/hypotheses"),
  getGraph: (params?: { as_of?: string; types?: string; focus?: string; depth?: number; limit?: number }) => {
    const q = new URLSearchParams();
    if (params?.as_of) q.set("as_of", params.as_of);
    if (params?.types) q.set("types", params.types);
    if (params?.focus) q.set("focus", params.focus);
    if (params?.depth) q.set("depth", String(params.depth));
    if (params?.limit) q.set("limit", String(params.limit));
    const qs = q.toString();
    return apiFetch<{ nodes: any[]; edges: any[]; truncated?: boolean }>(`/api/graph${qs ? `?${qs}` : ""}`);
  },
  getGraphStats: (as_of?: string) => apiFetch<Record<string, any>>(`/api/graph/stats${as_of ? `?as_of=${encodeURIComponent(as_of)}` : ""}`),
  getGraphPath: (from: string, to: string) => apiFetch<{ paths: any[] }>(`/api/graph/path?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`),

  listSignals: (params?: { type?: string; entity?: string; q?: string; flags?: string; limit?: number; cursor?: number }) => {
    const qs = new URLSearchParams();
    if (params?.type) qs.set("type", params.type);
    if (params?.entity) qs.set("entity", params.entity);
    if (params?.q) qs.set("q", params.q);
    if (params?.flags) qs.set("flags", params.flags);
    if (params?.limit) qs.set("limit", String(params.limit));
    if (params?.cursor) qs.set("cursor", String(params.cursor));
    return apiFetch<{ total: number; next_cursor: number | null; items: any[] }>(`/api/signals?${qs.toString()}`);
  },
  getSignal: (id: string) => apiFetch<Record<string, any>>(`/api/signals/${encodeURIComponent(id)}`),
  listTimeseriesSeries: () => apiFetch<{ items: { entity_id: string; metric_id: string; episodes: number }[] }>("/api/timeseries/series"),
  getTimeseries: (metric: string, entity: string) =>
    apiFetch<SeriesView>(`/api/timeseries?metric=${encodeURIComponent(metric)}&entity=${encodeURIComponent(entity)}`),
  getQuarantine: () => apiFetch<{ items: any[] }>("/api/ingest/quarantine"),
  ingestRecords: (source_type: string, records: Record<string, unknown>[], process_now = true) =>
    apiFetch<Record<string, any>>("/api/ingest/records", {
      method: "POST",
      body: JSON.stringify({ source_type, records, process_now }),
    }),
  ingestUploadCsv: (source_type: string, file: File) => {
    const fd = new FormData();
    fd.append("source_type", source_type);
    fd.append("file", file);
    return apiFetch<Record<string, any>>("/api/ingest/upload", { method: "POST", body: fd });
  },
  listEntities: (type?: string) => apiFetch<{ items: any[] }>(`/api/entities${type ? `?type=${encodeURIComponent(type)}` : ""}`),
  getEntity: (id: string) => apiFetch<Record<string, any>>(`/api/entities/${encodeURIComponent(id)}`),
  getEntityImpact: (id: string, depth = 4) => apiFetch<Record<string, any>>(`/api/entities/${encodeURIComponent(id)}/impact?depth=${depth}`),
  getEntityProfile: (id: string, as_of?: string) =>
    apiFetch<EntityProfile>(`/api/entities/${encodeURIComponent(id)}/profile${as_of ? `?as_of=${encodeURIComponent(as_of)}` : ""}`),

  getRiskOutlook: () => apiFetch<OutlookResponse>("/api/risk/outlook"),
  getTrackRecord: () => apiFetch<TrackRecord>("/api/risk/track-record"),
  getAnalytics: () => apiFetch<AnalyticsOverview>("/api/analytics/overview"),

  listAudit: (params?: { object_id?: string; event_type?: string; limit?: number; latest?: boolean; run?: "all" | "current" }) => {
    const qs = new URLSearchParams();
    if (params?.latest) qs.set("latest", "true");
    if (params?.run) qs.set("run", params.run);
    if (params?.object_id) qs.set("object_id", params.object_id);
    if (params?.event_type) qs.set("event_type", params.event_type);
    if (params?.limit) qs.set("limit", String(params.limit));
    return apiFetch<{ items: any[] }>(`/api/audit?${qs.toString()}`);
  },
  verifyAudit: () => apiFetch<{ valid: boolean; checked: number; first_broken_seq?: number | null }>("/api/audit/verify"),

  getEvalReport: () => apiFetch<{ run_id: string | null; started?: string; finished?: string; results: any; markdown: string }>("/api/eval/report"),
  runEval: () => apiFetch<Record<string, any>>("/api/eval/run", { method: "POST" }),

  getDataHealth: () => apiFetch<Record<string, any>>("/api/data-health"),
  getControlsHealth: () => apiFetch<Record<string, any>>("/api/controls/health"),
  getControlsAssurance: () => apiFetch<Record<string, any>>("/api/controls/assurance"),

  listSimilarInsights: (id: string, as_of?: string, limit = 5) => {
    const qs = new URLSearchParams({ limit: String(limit) });
    if (as_of) qs.set("as_of", as_of);
    return apiFetch<{ insight_id: string; as_of: string; items: import("../types/api").SimilarInsightItem[] }>(
      `/api/insights/${encodeURIComponent(id)}/similar?${qs.toString()}`
    );
  },
  checkIntakeSimilar: (body: { title: string; description?: string; entity_ids?: string[]; limit?: number }) =>
    apiFetch<import("../types/api").IntakeSimilarResponse>("/api/intake/similar", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getPortfolio: (as_of?: string) =>
    apiFetch<import("../types/api").PortfolioMatrix>(
      `/api/portfolio${as_of ? `?as_of=${encodeURIComponent(as_of)}` : ""}`
    ),
  runWhatIf: (
    id: string,
    body: {
      exclude_signal_ids?: string[];
      ignore_counter_evidence?: boolean;
      extra_counter_weight?: number;
      simulate_ctrl_red?: boolean;
    }
  ) =>
    apiFetch<import("../types/api").WhatIfResponse>(`/api/insights/${encodeURIComponent(id)}/whatif`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
};
