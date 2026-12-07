import { fmtDate } from "./ui";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Insight, TimelinePayload } from "../types/api";

/* ------------------------------------------------------------------ */
/* Config: thresholds, SLA and category action plans                   */
/* ------------------------------------------------------------------ */

export type ActionPlan = {
  owner: string;
  severity_bias?: string;
  objective?: string;
  immediate?: string[];
  investigate?: string[];
  contain?: string[];
  escalate_when?: string[];
};

export function useRwConfig() {
  return useQuery({ queryKey: ["config"], queryFn: api.config, staleTime: 5 * 60_000 });
}

/** YAML list items with an unquoted ": " parse as objects; render them as text instead of crashing. */
export const asText = (x: unknown): string =>
  typeof x === "string" ? x : x && typeof x === "object" ? Object.entries(x as Record<string, unknown>).map(([k, v]) => `${k}: ${v}`).join("; ") : String(x ?? "");

export function planFor(cfg: Record<string, any> | undefined, ins: Pick<Insight, "failure_mode" | "kind">): { themeId: string; themeName: string; plan?: ActionPlan } {
  const theme = ins.failure_mode?.risk_theme;
  const plans = cfg?.action_plans || {};
  if (theme && plans.themes?.[theme.id]) return { themeId: theme.id, themeName: theme.name, plan: plans.themes[theme.id] };
  return { themeId: theme?.id || "UNMAPPED", themeName: theme?.name || (ins.kind === "NOVEL_PATTERN" ? "Novel / unmapped" : "Unmapped"), plan: plans.default };
}

/** SLA (in days) for the first required human step, from rules.yaml `sla`. */
export function slaFor(cfg: Record<string, any> | undefined, state: string): { label: string; days: number } | null {
  const s = cfg?.rules?.sla?.[state];
  if (!s) return null;
  if (s.ack_days != null) return { label: "Acknowledge", days: Number(s.ack_days) };
  return null;
}

/* ------------------------------------------------------------------ */
/* Today's priorities                                                   */
/* ------------------------------------------------------------------ */

const ACTIONABLE = new Set(["EMERGING", "NEEDS_INVESTIGATION", "NOVEL_CANDIDATE"]);
const OPEN_REVIEW = new Set(["UNREVIEWED", "ACKNOWLEDGED", "IN_INVESTIGATION"]);
const RANK: Record<string, number> = { EMERGING: 0, NEEDS_INVESTIGATION: 1, NOVEL_CANDIDATE: 2, WATCH: 3 };

export type Priority = {
  ins: Insight;
  rank: number;
  isNew: boolean;
  daysOpen: number | null;
  reason: string;
};

const dayDiff = (a?: string | null, b?: string | null) => {
  if (!a || !b) return null;
  return Math.round((Date.parse(b.slice(0, 10)) - Date.parse(a.slice(0, 10))) / 86_400_000);
};

/** Hypotheses that need a human today, most urgent first. Pure function of the insight list + sim date. */
export function todaysPriorities(insights: Insight[], simNow?: string): Priority[] {
  return insights
    .filter((i) => ACTIONABLE.has(i.state) && OPEN_REVIEW.has(i.review_status))
    .map((ins) => {
      const since = ins.timing.became_significant_at || ins.timing.watch_since || ins.timing.first_signal_at;
      const daysOpen = dayDiff(since, simNow || ins.timing.as_of);
      const isNew = daysOpen != null && daysOpen <= 1;
      return { ins, rank: 0, isNew, daysOpen, reason: whyNowOneLiner(ins) };
    })
    .sort(
      (a, b) =>
        (RANK[a.ins.state] ?? 9) - (RANK[b.ins.state] ?? 9) ||
        Number(b.ins.review_status === "UNREVIEWED") - Number(a.ins.review_status === "UNREVIEWED") ||
        b.ins.confidence.p_mid - a.ins.confidence.p_mid
    )
    .map((p, i) => ({ ...p, rank: i + 1 }));
}

/** Watch items projected to cross the emergence threshold soon. */
export function comingUp(insights: Insight[]): Insight[] {
  return insights
    .filter((i) => i.state === "WATCH" && i.trajectory?.eta_days)
    .sort((a, b) => (a.trajectory!.eta_days![0] ?? 99) - (b.trajectory!.eta_days![0] ?? 99));
}

/* ------------------------------------------------------------------ */
/* Why now / why not                                                    */
/* ------------------------------------------------------------------ */

export function whyNowOneLiner(ins: Insight): string {
  const tp = ins.temporal_patterns.find((t) => /accel|burst|rate|trend/i.test(t.type)) || ins.temporal_patterns[0];
  if (tp) return tp.text;
  const sources = new Set(ins.evidence.map((e) => e.source_type)).size;
  return `${ins.evidence.length} signals from ${sources} independent sources have accumulated since ${fmtDate(ins.timing.first_signal_at)}.`;
}

export type WhyNow = {
  crossedOn: string | null;
  deltaWeek: number | null;
  recent: Insight["evidence"];
  firstSignal: string;
  daysBuilding: number | null;
  lastTransition: TimelinePayload["transitions"][number] | null;
};

/** Facts that explain the timing: when it crossed, how fast it moved this week, and what arrived recently. */
export function computeWhyNow(ins: Insight, tl?: TimelinePayload): WhyNow {
  const asOf = ins.timing.as_of;
  const curve = tl?.score_curve || [];
  let deltaWeek: number | null = null;
  if (curve.length >= 2) {
    const last = curve[curve.length - 1];
    const ref = curve[Math.max(0, curve.length - 8)];
    deltaWeek = last.p_mid - ref.p_mid;
  }
  const weekAgo = Date.parse(asOf) - 7 * 86_400_000;
  const recent = [...ins.evidence]
    .filter((e) => Date.parse(e.available_at) >= weekAgo)
    .sort((a, b) => b.weight - a.weight)
    .slice(0, 5);
  const transitions = tl?.transitions || [];
  return {
    crossedOn: ins.timing.became_significant_at || null,
    deltaWeek,
    recent,
    firstSignal: ins.timing.first_signal_at,
    daysBuilding: dayDiff(ins.timing.first_signal_at, asOf),
    lastTransition: transitions.length ? transitions[transitions.length - 1] : null,
  };
}

export type Alternative = {
  id: string;
  name: string;
  p: number;
  state?: string;
  sharedRatio?: number;
  source: "related" | "scope";
  hypothesisId?: string;
  why: string;
};

/** Competing explanations: related failure modes sharing evidence, plus other hypotheses on the same entities. */
/** Failure-mode id → display name, from the taxonomy served by /api/config. */
export function fmNamer(cfg?: Record<string, any>): (id: string) => string {
  const map = new Map<string, string>((cfg?.taxonomy?.failure_modes || []).map((f: any) => [String(f.id), String(f.name)]));
  return (id: string) => (id === "NOVEL" || id.startsWith("NOVEL") ? "Another novel pattern cluster" : map.get(id) || id);
}

export function computeAlternatives(ins: Insight, hypotheses: any[], nameOf: (id: string) => string = (x) => x): Alternative[] {
  const out: Alternative[] = [];
  const seen = new Set<string>([ins.failure_mode?.id || ""]);
  const pct = (v: number) => `${Math.round(v * 100)}%`;
  for (const r of ins.related_failure_modes || []) {
    if (seen.has(r.id)) continue;
    seen.add(r.id);
    const gap = ins.confidence.p_mid - r.p;
    out.push({
      id: r.id,
      name: r.name,
      p: r.p,
      sharedRatio: r.shared_evidence_ratio,
      source: "related",
      why:
        gap > 0
          ? `Shares ${pct(r.shared_evidence_ratio)} of the evidence but scores ${pct(r.p)}, ${Math.round(gap * 100)} pts lower: the remaining evidence fits ${ins.failure_mode?.name || "this hypothesis"} better.`
          : `Shares ${pct(r.shared_evidence_ratio)} of the evidence and scores ${pct(r.p)}. Treat it as a co-explanation and investigate both.`,
    });
  }
  const scope = new Set(ins.affected_entities.map((e) => e.id));
  for (const h of hypotheses) {
    if (!h?.failure_mode_id || seen.has(h.failure_mode_id) || h.hypothesis_id === ins.hypothesis_id) continue;
    const overlap = (h.scope_entities || []).filter((e: string) => scope.has(e));
    if (!overlap.length) continue;
    seen.add(h.failure_mode_id);
    const p = Number(h.p_mid) || 0;
    out.push({
      id: h.failure_mode_id,
      name: nameOf(h.failure_mode_id),
      p,
      state: h.state,
      source: "scope",
      hypothesisId: h.hypothesis_id,
      why:
        p < ins.confidence.p_mid
          ? `Also tracked on ${overlap.slice(0, 3).join(", ")}, but its evidence is weaker (${pct(p)} vs ${pct(ins.confidence.p_mid)})${h.state && h.state !== "NONE" ? `; currently ${String(h.state).toLowerCase().replace(/_/g, " ")}` : " and below the watch threshold"}.`
          : `Also tracked on ${overlap.slice(0, 3).join(", ")} with similar or higher confidence (${pct(p)}). Review it alongside this one.`,
    });
  }
  return out.sort((a, b) => b.p - a.p).slice(0, 6);
}

/* ------------------------------------------------------------------ */
/* The hypothesis behind a prediction                                   */
/* ------------------------------------------------------------------ */

export type HypothesisBasis = {
  hypothesisId: string;
  name: string;
  statement: string;
  scope: string[];
  expected: { type: string; seen: boolean }[];
};

/**
 * Plain-language statement of the hypothesis an insight (prediction) is based on, plus which of the
 * failure mode's typical evidence types have actually been observed. Uses the taxonomy from /api/config.
 */
export function hypothesisFor(ins: Insight, cfg?: Record<string, any>): HypothesisBasis {
  const scope = ins.affected_entities.slice(0, 4).map((e) => e.id);
  const seenTypes = new Set(ins.evidence.map((e) => e.source_type));
  if (ins.kind === "NOVEL_PATTERN" || !ins.failure_mode) {
    const kw = ins.novel_meta?.keywords?.slice(0, 4).join(", ");
    return {
      hypothesisId: ins.hypothesis_id,
      name: "Unmapped pattern",
      statement: `An unknown failure mode is forming on ${scope.join(", ") || "these entities"}${kw ? `, around: ${kw}` : ""}${
        ins.novel_meta?.closest_failure_mode ? `. Closest known mode: ${ins.novel_meta.closest_failure_mode} (similarity ${Math.round((ins.novel_meta.closest_similarity || 0) * 100)}%)` : ""
      }.`,
      scope,
      expected: [...seenTypes].sort().map((t) => ({ type: t, seen: true })),
    };
  }
  const fm = (cfg?.taxonomy?.failure_modes || []).find((f: any) => f.id === ins.failure_mode!.id);
  const desc = fm?.description ? String(fm.description).replace(/\.$/, "") : ins.failure_mode.name;
  const typical: string[] = fm?.typical_signals || [];
  const expected = (typical.length ? typical : [...seenTypes]).map((t) => ({ type: t, seen: seenTypes.has(t) }));
  return {
    hypothesisId: ins.hypothesis_id,
    name: ins.failure_mode.name,
    statement: `${ins.failure_mode.name} is developing on ${scope.join(", ")}: ${desc.charAt(0).toLowerCase()}${desc.slice(1)}.`,
    scope,
    expected,
  };
}
