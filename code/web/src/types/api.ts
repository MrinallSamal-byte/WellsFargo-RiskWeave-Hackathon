export type HypothesisState =
  | "NONE"
  | "WATCH"
  | "EMERGING"
  | "NEEDS_INVESTIGATION"
  | "RESOLVING"
  | "NOVEL_CANDIDATE"
  | "CLOSED";

export type ReviewStatus =
  | "UNREVIEWED"
  | "ACKNOWLEDGED"
  | "IN_INVESTIGATION"
  | "ESCALATED"
  | "DISMISSED"
  | "CONFIRMED";

export type ActorRole = "viewer" | "analyst" | "reviewer" | "admin";

export interface SimState {
  start: string;
  end: string;
  step: string;
  now: string;
  dataset: string;
  seed: number;
  status: string;
  warming_up: boolean;
  tick_count: number;
}

export interface FeatureContribution {
  feature: string;
  value?: number | null;
  beta?: number | null;
  contribution: number;
}

export interface UncertaintyReason {
  code: string;
  summary: string;
  details: Record<string, unknown>;
}

export interface AffectedEntity {
  id: string;
  type: string;
  name: string;
  role: string;
  weight: number;
}

export interface InsightEvidenceItem {
  signal_id: string;
  source_type: string;
  source_record_id: string;
  title: string;
  event_time: string;
  available_at: string;
  weight: number;
  share: number;
  loo_delta_p?: number | null;
  link: {
    confidence: number;
    explicit: number;
    semantic: number;
    graph: number;
    path: string[];
    matched_terms: string[];
  };
  flags: string[];
  disputed: boolean;
  severity: number;
}

export interface CounterEvidenceItem {
  signal_id?: string | null;
  reason: string;
  weight: number;
  counter_type: string;
}

export interface GraphPathSummary {
  from: string;
  to: string;
  nodes: string[];
  edges: Record<string, unknown>[];
  score: number;
}

export interface Insight {
  insight_id: string;
  version: number;
  hypothesis_id: string;
  kind: "KNOWN_FAILURE_MODE" | "NOVEL_PATTERN";
  state: HypothesisState;
  review_status: ReviewStatus;
  title: string;
  failure_mode?: {
    id: string;
    name: string;
    risk_theme?: { id: string; name: string } | null;
  } | null;
  related_failure_modes: { id: string; name: string; p: number; shared_evidence_ratio: number }[];
  affected_entities: AffectedEntity[];
  confidence: {
    p_mid: number;
    p_opt: number;
    p_pess: number;
    interval_80: [number, number];
    label: string;
  };
  timing: {
    first_signal_at: string;
    watch_since?: string | null;
    became_significant_at?: string | null;
    as_of: string;
  };
  temporal_patterns: { type: string; text: string; evidence: string[] }[];
  feature_contributions: FeatureContribution[];
  gates: Record<string, boolean>;
  evidence: InsightEvidenceItem[];
  counter_evidence: CounterEvidenceItem[];
  uncertainty_reasons: UncertaintyReason[];
  open_questions: string[];
  recommended_investigation_steps: string[];
  graph_paths: GraphPathSummary[];
  scenario_match?: { pattern: string; score: number } | null;
  narrative: {
    text: string;
    key_points: string[];
    uncertainties: string[];
    source: "template" | "llm";
    model?: string | null;
    prompt_version?: string | null;
    validated: boolean;
  };
  novel_meta?: {
    keywords: string[];
    closest_failure_mode?: string | null;
    closest_similarity: number;
    suggested_theme?: { id: string; name: string } | null;
    suggested_label: string;
  } | null;
  config_hash: string;
  engine_version: string;
  disclaimer: string;
  exposure?: {
    score: number;
    critical_processes: { id: string; name: string; type?: string; criticality?: number | string | null; score?: number; role?: string }[];
    impacted_apps: { id: string; name: string; type?: string; hop?: number; tier?: string; criticality?: number | string | null; score?: number; unresolved?: boolean }[];
    owners: { id: string; name: string; role?: string }[];
    controls_at_risk: { id: string; name: string; frequency_days?: number }[];
  } | null;
  trajectory?: {
    slope_per_day: number;
    eta_days: [number, number] | null;
    eta_label: string;
    basis_ticks: string[];
    method: string;
    note: string;
    projected_points?: { tick: string; p_mid: number }[];
  } | null;
  control_recommendations?: {
    control_id: string;
    control_name: string;
    priority: string;
    reasons: string[];
    reason: string;
  }[] | null;
}

export interface TimelinePayload {
  insight_id: string;
  thresholds: Record<string, number>;
  became_significant_at?: string | null;
  score_curve: {
    tick: string;
    p_mid: number;
    p_opt: number;
    p_pess: number;
    ci_low: number;
    ci_high: number;
    state: HypothesisState;
  }[];
  markers: {
    signal_id: string;
    source_type: string;
    source_record_id: string;
    title: string;
    event_time: string;
    available_at: string;
    weight: number;
    severity: number;
    flags: string[];
    disputed: boolean;
    retracted: boolean;
    late_delay_days: number;
  }[];
  transitions: {
    tick: string;
    from_state: HypothesisState;
    to_state: HypothesisState;
  }[];
  bands: {
    kind: "RECOVERY" | "DATA_GAP" | "BUSINESS_EVENT" | "EXPECTED_WINDOW";
    label: string;
    start: string;
    end: string;
  }[];
}

export interface SeriesView {
  metric_id: string;
  entity_id: string;
  unit: string;
  points: {
    ts: string;
    value: number | null;
    median: number | null;
    mad: number | null;
    upper: number | null;
    lower: number | null;
    z: number | null;
  }[];
  episodes: {
    episode_id: string;
    kind: string;
    start: string;
    end: string | null;
    peak_z: number;
    status: string;
  }[];
  gaps: {
    entity_id: string;
    metric_id: string;
    start: string;
    end: string;
    missing_points: number;
    reason?: string;
  }[];
}

/* ---- Advisory outlook and chart aggregates (ADR-008) ---- */

export interface Forecast {
  available: boolean;
  reason: string;
  horizon_days: number;
  p_now: number;
  p_expected?: number | null;
  p_low?: number | null;
  p_high?: number | null;
  chance_above_line?: number | null;
  line: number;
  direction?: "rising" | "falling" | "steady" | null;
  history: { date: string; p: number }[];
  path: { date: string; p: number; low: number; high: number }[];
}

export interface RiskOutlook {
  insight_id: string;
  hypothesis_id: string;
  state: HypothesisState;
  scored_on: string;
  likelihood: number;
  impact: number;
  impact_parts: Record<string, number>;
  control_weakness: number;
  control_known: boolean;
  inherent_score: number;
  score: number;
  rating: "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";
  priority: string;
  likelihood_level: number;
  impact_level: number;
  records_last_week: number;
  expected_records: { mean: number; low: number; high: number };
  drivers: string[];
  forecast: Forecast;
}

export interface OutlookResponse {
  enabled: boolean;
  items: RiskOutlook[];
  as_of?: string;
  horizon_days?: number;
  line?: number;
  method?: string;
  rating_floors?: { critical: number; high: number; medium: number };
}

export interface TrackRecord {
  enabled: boolean;
  forecasts_checked?: number;
  horizon_days?: number;
  model?: { average_miss: number | null; brier: number | null };
  no_change_baseline?: { average_miss: number | null; brier: number | null };
  note?: string;
}

export interface Counted {
  key: string;
  count: number;
}

export interface EntityProfile {
  as_of: string;
  entity: {
    entity_id: string;
    entity_type: string;
    name: string;
    attributes?: Record<string, unknown>;
  };
  owners: { id: string; name: string; type: string; rel: string }[];
  upstream: { id: string; name: string; type: string; rel: string }[];
  downstream: { id: string; name: string; type: string; rel: string }[];
  impact?: {
    found: boolean;
    score?: number;
    impacted_apps?: { id: string; name: string; tier?: string; hop?: number; score?: number }[];
    critical_processes?: { id: string; name: string; criticality?: number | string | null; score?: number }[];
    controls_at_risk?: { id: string; name: string; frequency_days?: number }[];
    owners?: { id: string; name: string; role?: string }[];
    note?: string;
  } | null;
  controls: Record<string, any>[];
  hypotheses: Record<string, any>[];
  insights: Insight[];
  risk_trend: { date: string; max_p_mid: number }[];
  telemetry_series: { entity_id: string; metric_id: string; episodes: number }[];
  signal_total: number;
  signal_by_source: Counted[];
  signals: Record<string, any>[];
}

export interface AnalyticsOverview {
  signals: {
    total: number;
    by_day: { date: string; total: number; by_source: Record<string, number> }[];
    by_source: Counted[];
    top_entities: Counted[];
    severity: { band: string; count: number }[];
    late: number;
    retracted: number;
    unresolved: number;
  };
  /** The current replay only (from its latest reset); `audit` covers everything the log keeps. */
  audit_run?: AnalyticsOverview["audit"];
  audit: {
    total: number;
    by_day: { date: string; count: number }[];
    by_type: Counted[];
    by_actor: Counted[];
  };
}

export interface SimilarInsightItem {
  insight_id: string;
  hypothesis_id: string;
  title: string;
  state: HypothesisState;
  review_status: ReviewStatus;
  dismiss_reason_code?: string | null;
  dismiss_reason_text?: string | null;
  failure_mode_id?: string | null;
  failure_mode_name?: string | null;
  risk_theme_id?: string | null;
  risk_theme_name?: string | null;
  p_mid: number;
  similarity: number;
  text_sim: number;
  entity_sim: number;
  source_sim: number;
  shared_entities: string[];
  reason: string;
}

export interface IntakeSimilarResponse {
  as_of: string;
  similar_insights: SimilarInsightItem[];
  matching_signals: {
    signal_id: string;
    source_type: string;
    source_record_id: string;
    title: string;
    event_time: string;
    severity: number;
    similarity: number;
    shared_entities: string[];
  }[];
  suggested_fms: {
    failure_mode_id: string;
    name: string;
    confidence: number;
    matched_terms: string[];
  }[];
}

export interface PortfolioCell {
  theme_id: string;
  org_id: string;
  count: number;
  emerging_count: number;
  investigate_count: number;
  novel_count?: number;
  watch_count: number;
  resolving_count?: number;
  max_p: number | null;
  delta_7d: number | null;
  top_item: {
    id: string;
    insight_id: string | null;
    hypothesis_id: string;
    title: string;
    state: HypothesisState;
    p_mid: number;
  } | null;
}

export interface PortfolioMatrix {
  as_of: string;
  themes: { id: string; name: string }[];
  orgs: { id: string; name: string; owned_entities: number }[];
  cells: PortfolioCell[];
  total_active_entries: number;
}

export interface WhatIfResponse {
  insight_id: string;
  baseline: {
    p_mid: number;
    state: HypothesisState;
    gates: Record<string, boolean>;
    evidence_count: number;
  };
  simulated: {
    p_mid: number;
    logit: number;
    delta_p: number;
    raw_state: HypothesisState;
    next_state: HypothesisState;
    gates: Record<string, boolean>;
    gate_reasons: string[];
    features: Record<string, number>;
    contributions: FeatureContribution[];
    retained_count: number;
    excluded_count: number;
    reasons: string[];
  };
}
